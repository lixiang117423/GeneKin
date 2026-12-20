"""异步 DAG 调度器、缓存键断点续跑、7 道质控护栏与 M1/M3 真实基础分析。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median
from typing import Any

from Bio import SeqIO
from Bio.SeqUtils.ProtParam import ProteinAnalysis

from genekin.contracts.pipeline import (
    DAGRunStatus,
    GuardrailLevel,
    GuardrailReport,
    PipelineEvent,
    StepId,
    StepRunRecord,
    StepSpec,
    StepStatus,
)
from genekin.contracts.workspace import ProjectMetadata
from genekin.modules.m2_identify import run_m2_identify
from genekin.modules.m4_phylogeny import run_m4_phylogeny
from genekin.modules.m5_structure import run_m5_structure
from genekin.modules.m6_synteny import run_m6_synteny
from genekin.modules.m7_selection import run_m7_selection
from genekin.modules.m8_promoter import run_m8_promoter
from genekin.modules.m9_expression import run_m9_expression
from genekin.storage.sqlite_store import SQLiteStore

EventPublisher = Callable[[PipelineEvent], Awaitable[None]]

STEP_SPECS: list[StepSpec] = [
    StepSpec(
        step_id=StepId.M1_CLEAN,
        title="基因组清洗与体检",
        title_en="Genome Cleaning & QC",
        description="FASTA 净化、单基因最长/canonical 去冗余与内部终止密码子分流",
        depends_on=[],
        guardrails=["G1"],
    ),
    StepSpec(
        step_id=StepId.M2_IDENTIFY,
        title="双重鉴定与结构域确权",
        title_en="Dual Identification & Domain Validation",
        description="pyhmmer (--cut_ga) + DIAMOND + 本地 CDD Specific hit 边界确权与染色体顺序重命名",
        depends_on=[StepId.M1_CLEAN],
        guardrails=["G2", "G3"],
    ),
    StepSpec(
        step_id=StepId.M3_PROPERTIES,
        title="理化性质与亚细胞定位",
        title_en="Physicochemical Properties & Localization",
        description="Biopython ProtParam 分子量/pI/GRAVY/不稳定系数与轻量亚细胞定位",
        depends_on=[StepId.M2_IDENTIFY],
        guardrails=[],
    ),
    StepSpec(
        step_id=StepId.M4_PHYLOGENY,
        title="多序列比对与系统发育",
        title_en="MSA & Phylogeny",
        description="MAFFT 比对、质量修剪与 IQ-TREE/FastTree 最大似然树构建",
        depends_on=[StepId.M2_IDENTIFY],
        guardrails=["G4"],
    ),
    StepSpec(
        step_id=StepId.M5_STRUCTURE,
        title="结构与基序五合一联动",
        title_en="Composite Tree-Motif-Domain-Gene Structure",
        description="按全局 ID 映射表对齐进化树、基序、结构域与外显子/内含子坐标",
        depends_on=[StepId.M4_PHYLOGENY],
        guardrails=["G3"],
    ),
    StepSpec(
        step_id=StepId.M6_SYNTENY,
        title="染色体定位与共线性复制",
        title_en="Chromosomal Mapping & Synteny Duplication",
        description="染色体密度分布、种内/种间共线性与五类基因复制模式溯源",
        depends_on=[StepId.M2_IDENTIFY],
        guardrails=[],
    ),
    StepSpec(
        step_id=StepId.M7_SELECTION,
        title="选择压力与 WGD 年代",
        title_en="Selection Pressure & WGD Ks",
        description="蛋白引导密码子回译、Ka/Ks 与共线性锚定对 Ks 峰拟合",
        depends_on=[StepId.M6_SYNTENY],
        guardrails=["G5"],
    ),
    StepSpec(
        step_id=StepId.M8_PROMOTER,
        title="启动子顺式元件调控",
        title_en="Promoter Cis-Element Analysis",
        description="上游 2 kb TE 掩蔽与 GC 背景校准，按光/激素/胁迫/发育四大类汇总",
        depends_on=[StepId.M2_IDENTIFY],
        guardrails=["G6"],
    ),
    StepSpec(
        step_id=StepId.M9_EXPRESSION,
        title="表达谱与旁系演化分类",
        title_en="Expression & Paralog Divergence",
        description="多条件表达热图与旁系同源四分类（Balanced/Dominance/Specialized/Diverged）",
        depends_on=[StepId.M6_SYNTENY],
        guardrails=["G7"],
        optional=True,
    ),
]

STEP_SPEC_MAP: dict[StepId, StepSpec] = {spec.step_id: spec for spec in STEP_SPECS}


def compute_file_hashes(path: Path) -> dict[str, Any]:
    """计算单个文件的 MD5、SHA-256 与字节大小。"""
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            md5.update(chunk)
            sha256.update(chunk)
            size += len(chunk)
    return {"md5": md5.hexdigest(), "sha256": sha256.hexdigest(), "size_bytes": size}


def _find_asset(project: ProjectMetadata, roles: tuple[str, ...]) -> Path | None:
    for asset in project.assets:
        if asset.role in roles:
            p = Path(asset.path)
            if p.is_file():
                return p
    return None


def _build_gff3_tx_to_gene_map(gff_path: Path | None) -> dict[str, str]:
    """从 GFF3 构建 transcript_id / protein_id -> gene_id 权威映射（兼容 Ensembl/RAP-DB/RefSeq/Phytozome）。"""
    if gff_path is None or not gff_path.is_file():
        return {}
    tx_to_gene: dict[str, str] = {}
    prot_to_tx: dict[str, str] = {}

    def _strip_prefix(val: str) -> str:
        for pfx in ("gene:", "transcript:", "mRNA:", "CDS:", "cds-"):
            if val.startswith(pfx):
                val = val[len(pfx) :]
        return val.strip()

    with gff_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line or line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 9:
                continue
            ftype = parts[2]
            if ftype not in ("mRNA", "transcript", "CDS"):
                continue
            attrs: dict[str, str] = {}
            for item in parts[8].split(";"):
                if "=" in item:
                    k, v = item.split("=", 1)
                    attrs[k.strip()] = v.strip()
            if ftype in ("mRNA", "transcript"):
                tx_raw = attrs.get("ID") or attrs.get("transcript_id") or ""
                parent_raw = (attrs.get("Parent") or "").split(",")[0]
                tx_id = _strip_prefix(tx_raw)
                gene_id = _strip_prefix(parent_raw)
                if tx_id and gene_id:
                    tx_to_gene[tx_id] = gene_id
                    if tx_raw.strip() and tx_raw.strip() != tx_id:
                        tx_to_gene[tx_raw.strip()] = gene_id
                t_attr = attrs.get("transcript_id")
                if t_attr and gene_id:
                    tx_to_gene[_strip_prefix(t_attr)] = gene_id
            elif ftype == "CDS":
                prot = attrs.get("protein_id") or ""
                parent_raw = (attrs.get("Parent") or "").split(",")[0]
                if prot and parent_raw:
                    prot_to_tx[prot.strip()] = _strip_prefix(parent_raw)

    for prot_id, tx_id in prot_to_tx.items():
        if tx_id in tx_to_gene:
            tx_to_gene.setdefault(prot_id, tx_to_gene[tx_id])
    return tx_to_gene


def _infer_gene_key(clean_id: str, description: str, tx_to_gene: dict[str, str]) -> str:
    """稳健推断单基因去冗余主键：优先 GFF3 映射 -> FASTA 描述 gene: 字段 -> 通用剪接后缀剥离。"""
    if clean_id in tx_to_gene:
        return tx_to_gene[clean_id]
    stripped = clean_id[4:] if clean_id.startswith("cds-") else clean_id
    if stripped in tx_to_gene:
        return tx_to_gene[stripped]

    # Ensembl / RefSeq FASTA 描述常含 `gene:Os06g0608300` 或 `[gene=XXX]` / `locus_tag=XXX`
    import re

    m_gene = re.search(r"(?:^|\s|\[)(?:gene|locus_tag)[:=]([^\s\];,]+)", description)
    if m_gene:
        g = m_gene.group(1).strip()
        for pfx in ("gene:", "gene-"):
            if g.startswith(pfx):
                g = g[len(pfx) :]
        if g:
            return g

    # 通用剪接异构体后缀剥离（.1, .2, .t1, .p1, -01, -02, -T1, -P1）
    base = re.sub(r"(\.(?:t|p|mRNA)?\d+|-(?:T|P)?\d{1,3})$", "", clean_id, flags=re.IGNORECASE)
    return base or clean_id


def _run_m1_clean(project: ProjectMetadata, out_dir: Path) -> tuple[dict[str, Any], list[GuardrailReport], list[str]]:
    """M1 真实基础引擎：FASTA 净化、按基因最长转录本去冗余与内部终止密码子分流。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    pep_path = _find_asset(project, ("protein_fasta", "seed_protein"))
    gff_path = _find_asset(project, ("gff3",))

    if pep_path is None:
        guardrail = GuardrailReport(
            guardrail_id="G1",
            title="FASTA 净化与去冗余",
            level=GuardrailLevel.WARN,
            summary="未检测到蛋白 FASTA 输入文件，当前仅完成工作区初始化校验。",
            metrics={"input_sequences": 0},
            actionable_hint="请在输入面板拖入蛋白 FASTA 或选择内置拟南芥 WRKY 示例集。",
        )
        return {"input_sequences": 0, "canonical_sequences": 0, "internal_stop_flagged": 0}, [guardrail], []

    tx_to_gene = _build_gff3_tx_to_gene_map(gff_path)
    raw_count = 0
    internal_stop_ids: list[str] = []
    longest_by_gene: dict[str, tuple[str, str]] = {}

    for rec in SeqIO.parse(str(pep_path), "fasta"):
        raw_count += 1
        clean_id = rec.id.split()[0]
        seq_str = str(rec.seq).strip().upper()
        if seq_str.endswith("*") or seq_str.endswith("."):
            seq_str = seq_str[:-1]
        if "*" in seq_str or "." in seq_str:
            internal_stop_ids.append(clean_id)
            continue
        gene_key = _infer_gene_key(clean_id, rec.description, tx_to_gene)
        prev = longest_by_gene.get(gene_key)
        if prev is None or len(seq_str) > len(prev[1]):
            longest_by_gene[gene_key] = (clean_id, seq_str)

    cleaned_fasta = out_dir / "canonical_proteins.faa"
    with cleaned_fasta.open("w", encoding="utf-8", newline="\n") as fh:
        for _, (seq_id, seq_str) in sorted(longest_by_gene.items()):
            fh.write(f">{seq_id}\n{seq_str}\n")

    flagged_file = out_dir / "internal_stop_quarantine.txt"
    flagged_file.write_text("\n".join(internal_stop_ids) + ("\n" if internal_stop_ids else ""), encoding="utf-8")

    gff_gene_count = 0
    if gff_path is not None:
        with gff_path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("#") or not line.strip():
                    continue
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 3 and parts[2] == "gene":
                    gff_gene_count += 1

    duplicates_removed = raw_count - len(longest_by_gene) - len(internal_stop_ids)
    level = GuardrailLevel.WARN if internal_stop_ids else GuardrailLevel.PASS
    guardrail = GuardrailReport(
        guardrail_id="G1",
        title="FASTA 净化与单基因去冗余",
        level=level,
        summary=(
            f"输入 {raw_count} 条蛋白，保留 {len(longest_by_gene)} 条单基因最长规范序列，"
            f"去冗余 {duplicates_removed} 条，分流含内部终止密码子序列 {len(internal_stop_ids)} 条。"
        ),
        metrics={
            "raw_sequences": raw_count,
            "canonical_sequences": len(longest_by_gene),
            "isoforms_deduplicated": duplicates_removed,
            "internal_stop_quarantined": len(internal_stop_ids),
            "gff3_gene_models": gff_gene_count,
        },
        actionable_hint=(
            "已自动分流疑似假基因/注释异常序列，不影响下游建树。"
            if internal_stop_ids
            else "序列格式与异构体去冗余全部通过，可有效避免 Ks = 0 假峰。"
        ),
    )
    summary = {
        "input_sequences": raw_count,
        "canonical_sequences": len(longest_by_gene),
        "isoforms_deduplicated": duplicates_removed,
        "internal_stop_flagged": len(internal_stop_ids),
        "gff3_gene_models": gff_gene_count,
        "cleaned_fasta": str(cleaned_fasta),
    }
    return summary, [guardrail], [str(cleaned_fasta), str(flagged_file)]


def _run_m3_properties(project: ProjectMetadata, out_dir: Path) -> tuple[dict[str, Any], list[GuardrailReport], list[str]]:
    """M3 真实基础引擎：Biopython ProtParam 本地计算全家族理化性质表（优先读取 M2 重命名确权集）。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    ws = Path(project.workspace_dir)
    m2_confirmed = ws / "cache" / "M2_identify" / "confirmed_family.faa"
    m1_cleaned = ws / "cache" / "M1_clean" / "canonical_proteins.faa"
    pep_path = (
        m2_confirmed
        if m2_confirmed.is_file()
        else (m1_cleaned if m1_cleaned.is_file() else _find_asset(project, ("protein_fasta", "seed_protein")))
    )
    if pep_path is None:
        return {"protein_count": 0}, [], []

    valid_aa = set("ACDEFGHIKLMNPQRSTVWY")
    rows: list[dict[str, Any]] = []
    for rec in SeqIO.parse(str(pep_path), "fasta"):
        seq = "".join(ch for ch in str(rec.seq).upper() if ch in valid_aa)
        if not seq:
            continue
        pa = ProteinAnalysis(seq)
        rows.append(
            {
                "gene_id": rec.id,
                "length_aa": len(seq),
                "mw_kda": round(pa.molecular_weight() / 1000.0, 2),
                "pi": round(pa.isoelectric_point(), 2),
                "instability_index": round(pa.instability_index(), 2),
                "stable": pa.instability_index() <= 40.0,
                "gravy": round(pa.gravy(), 3),
            }
        )

    tsv_path = out_dir / "physicochemical_properties.tsv"
    header = "gene_id\tlength_aa\tmw_kda\tpi\tinstability_index\tstable\tgravy\n"
    with tsv_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(header)
        for row in rows:
            fh.write(
                f"{row['gene_id']}\t{row['length_aa']}\t{row['mw_kda']}\t{row['pi']}\t"
                f"{row['instability_index']}\t{row['stable']}\t{row['gravy']}\n"
            )

    if not rows:
        return {"protein_count": 0}, [], [str(tsv_path)]

    lengths = [r["length_aa"] for r in rows]
    pis = [r["pi"] for r in rows]
    gravys = [r["gravy"] for r in rows]
    unstable_count = sum(1 for r in rows if not r["stable"])
    summary = {
        "protein_count": len(rows),
        "length_aa_min": min(lengths),
        "length_aa_max": max(lengths),
        "length_aa_median": round(float(median(lengths)), 1),
        "pi_min": min(pis),
        "pi_max": max(pis),
        "pi_mean": round(float(mean(pis)), 2),
        "gravy_mean": round(float(mean(gravys)), 3),
        "unstable_protein_count": unstable_count,
        "unstable_ratio_pct": round(unstable_count / len(rows) * 100.0, 1),
        "top_longest": sorted(rows, key=lambda x: x["length_aa"], reverse=True)[:5],
        "table_preview": rows[:15],
    }
    json_path = out_dir / "physicochemical_summary.json"
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary, [], [str(tsv_path), str(json_path)]


class DAGRunner:
    """支持拓扑依赖校验、缓存断点续跑与实时事件流的异步 DAG 调度器。"""

    def __init__(self, store: SQLiteStore) -> None:
        self.store = store
        self._running_tasks: dict[str, asyncio.Task[None]] = {}

    def get_dag_status(self, project_id: str) -> DAGRunStatus:
        step_map = self.store.get_step_runs(project_id)
        steps = [step_map[spec.step_id] for spec in STEP_SPECS]
        statuses = {s.status for s in steps}
        if StepStatus.FAILED in statuses:
            overall = StepStatus.FAILED
        elif StepStatus.RUNNING in statuses:
            overall = StepStatus.RUNNING
        elif statuses == {StepStatus.COMPLETED}:
            overall = StepStatus.COMPLETED
        elif StepStatus.COMPLETED in statuses:
            overall = StepStatus.RUNNING
        else:
            overall = StepStatus.PENDING
        return DAGRunStatus(project_id=project_id, overall_status=overall, steps=steps)

    def _compute_cache_key(
        self,
        project: ProjectMetadata,
        step_id: StepId,
        params: dict[str, Any],
        upstream_keys: dict[StepId, str],
    ) -> str:
        payload = {
            "step_id": step_id.value,
            "pfam_ids": project.pfam_ids,
            "assets": [a.model_dump() for a in project.assets],
            "params": params,
            "upstream": {k.value: v for k, v in sorted(upstream_keys.items())},
        }
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    async def run_pipeline(
        self,
        project: ProjectMetadata,
        target_steps: list[StepId] | None = None,
        force: bool = False,
        publish: EventPublisher | None = None,
    ) -> DAGRunStatus:
        """按拓扑顺序执行全部或指定步骤，命中 cache_key 自动跳过实现断点续跑。"""
        existing = self.store.get_step_runs(project.project_id)
        ordered_specs = [spec for spec in STEP_SPECS if target_steps is None or spec.step_id in target_steps]

        for spec in ordered_specs:
            step_id = spec.step_id
            upstream_keys = {dep: existing[dep].cache_key for dep in spec.depends_on}
            params = existing[step_id].params
            cache_key = self._compute_cache_key(project, step_id, params, upstream_keys)

            if (
                not force
                and existing[step_id].status == StepStatus.COMPLETED
                and existing[step_id].cache_key == cache_key
            ):
                if publish:
                    await publish(
                        PipelineEvent(
                            event_type="step_log",
                            project_id=project.project_id,
                            step_id=step_id,
                            message=f"[{step_id.value}] Cache hit ({cache_key}), skipped.",
                        )
                    )
                continue

            record = StepRunRecord(
                step_id=step_id,
                status=StepStatus.RUNNING,
                cache_key=cache_key,
                params=params,
                started_at=datetime.now(timezone.utc),
            )
            self.store.save_step_run(project.project_id, record)
            if publish:
                await publish(
                    PipelineEvent(
                        event_type="step_started",
                        project_id=project.project_id,
                        step_id=step_id,
                        message=f"Starting {step_id.value}: {spec.title}",
                    )
                )

            t0 = time.perf_counter()
            try:
                summary, guardrails, artifacts = await asyncio.to_thread(
                    self._execute_step,
                    project,
                    step_id,
                )
                duration = round(time.perf_counter() - t0, 3)
                record.status = StepStatus.COMPLETED
                record.finished_at = datetime.now(timezone.utc)
                record.duration_sec = duration
                record.summary = summary
                record.guardrails = guardrails
                record.artifacts = artifacts
                self.store.save_step_run(project.project_id, record)
                existing[step_id] = record
                if publish:
                    await publish(
                        PipelineEvent(
                            event_type="step_completed",
                            project_id=project.project_id,
                            step_id=step_id,
                            message=f"Completed {step_id.value} in {duration}s",
                            payload={"summary": summary, "guardrails": [g.model_dump() for g in guardrails]},
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                record.status = StepStatus.FAILED
                record.finished_at = datetime.now(timezone.utc)
                record.duration_sec = round(time.perf_counter() - t0, 3)
                record.error_message = str(exc)
                self.store.save_step_run(project.project_id, record)
                if publish:
                    await publish(
                        PipelineEvent(
                            event_type="step_failed",
                            project_id=project.project_id,
                            step_id=step_id,
                            message=f"Failed {step_id.value}: {exc}",
                        )
                    )
                break

        status = self.get_dag_status(project.project_id)
        if publish:
            await publish(
                PipelineEvent(
                    event_type="dag_finished",
                    project_id=project.project_id,
                    message=f"Pipeline finished with status: {status.overall_status.value}",
                    payload={"overall_status": status.overall_status.value},
                )
            )
        return status

    def _execute_step(
        self,
        project: ProjectMetadata,
        step_id: StepId,
    ) -> tuple[dict[str, Any], list[GuardrailReport], list[str]]:
        cache_root = Path(project.workspace_dir) / "cache"
        if step_id == StepId.M1_CLEAN:
            return _run_m1_clean(project, cache_root / "M1_clean")
        if step_id == StepId.M2_IDENTIFY:
            return run_m2_identify(project, cache_root / "M2_identify")
        if step_id == StepId.M3_PROPERTIES:
            return _run_m3_properties(project, cache_root / "M3_properties")
        if step_id == StepId.M4_PHYLOGENY:
            return run_m4_phylogeny(project, cache_root / "M4_phylogeny")
        if step_id == StepId.M5_STRUCTURE:
            return run_m5_structure(project, cache_root / "M5_structure")
        if step_id == StepId.M6_SYNTENY:
            return run_m6_synteny(project, cache_root / "M6_synteny")
        if step_id == StepId.M7_SELECTION:
            return run_m7_selection(project, cache_root / "M7_selection")
        if step_id == StepId.M8_PROMOTER:
            return run_m8_promoter(project, cache_root / "M8_promoter")
        if step_id == StepId.M9_EXPRESSION:
            return run_m9_expression(project, cache_root / "M9_expression")
        raise ValueError(f"Unsupported step_id: {step_id}")
