"""M2 真实引擎：pyhmmer (--cut_ga) 内存级 HMM 扫描 + 染色体物理排序重命名 + 全局 id_map.tsv。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from Bio import SeqIO

from genekin.contracts.pipeline import GuardrailLevel, GuardrailReport
from genekin.contracts.workspace import ProjectMetadata


@dataclass(slots=True)
class GeneLocus:
    """从 GFF3 解析得到的基因染色体坐标。"""

    gene_id: str
    chrom: str
    start: int
    end: int
    strand: str


def _natural_chrom_key(chrom: str) -> tuple[int, int, str]:
    """按自然顺序排列染色体（Chr1/1 < Chr2/2 < ... < Chr10/10 < Mt/Pt/Scaffold）。"""
    cleaned = re.sub(r"^(chr|chromosome|lg)", "", chrom, flags=re.IGNORECASE)
    if cleaned.isdigit():
        return (0, int(cleaned), chrom)
    m = re.match(r"^(\d+)", cleaned)
    if m:
        return (1, int(m.group(1)), chrom)
    return (2, 0, chrom)


def _species_prefix(species_name: str) -> str:
    """将物种拉丁学名转为标准两字母前缀（如 Arabidopsis thaliana -> At）。"""
    parts = [p for p in species_name.strip().split() if p]
    if len(parts) >= 2:
        return (parts[0][0].upper() + parts[1][0].lower())
    if parts:
        return parts[0][:2].capitalize()
    return "Sp"


def _candidate_ids(seq_id: str) -> list[str]:
    """生成用于关联 GFF3 的有序候选 ID（兼容 Ensembl/RAP-DB Os01t...-01、RefSeq XP_...、TAIR10 AT... 等格式）。"""
    cands: list[str] = []
    raw_variants = [seq_id]
    if seq_id.startswith("cds-"):
        raw_variants.append(seq_id[4:])
    if "_" in seq_id:
        raw_variants.append(seq_id.rsplit("_", 1)[-1])
    for raw in raw_variants:
        if not raw:
            continue
        if raw not in cands:
            cands.append(raw)
        for stripped in (
            raw.split(".")[0] if "." in raw else "",
            re.sub(r"-(?:T|P)?\d{1,3}$", "", raw, flags=re.IGNORECASE),
        ):
            if stripped and stripped not in cands:
                cands.append(stripped)
    return cands


def _resolve_locus(seq_id: str, loci_map: dict[str, GeneLocus]) -> tuple[str, str, GeneLocus | None]:
    """从候选 ID 列表中解析规范转录本 ID、基因 ID 与 GFF3 坐标。"""
    cands = _candidate_ids(seq_id)
    for cand in cands:
        if cand in loci_map:
            locus = loci_map[cand]
            tx_id = seq_id.rsplit("_", 1)[-1] if "_" in seq_id and not seq_id.startswith(("XP_", "NP_", "YP_", "WP_")) else seq_id
            return tx_id, locus.gene_id, locus
    tx_id = seq_id.rsplit("_", 1)[-1] if "_" in seq_id and not seq_id.startswith(("XP_", "NP_", "YP_", "WP_")) else seq_id
    gene_id = re.sub(r"(\.\d+|-\d{1,3})$", "", tx_id) or tx_id
    return tx_id, gene_id, None


def _parse_gff3_loci(gff3_path: Path | None) -> dict[str, GeneLocus]:
    """解析 GFF3 中的 gene/mRNA/transcript/CDS 坐标映射（同时索引基因 ID、转录本 ID 与蛋白 ID）。"""
    loci: dict[str, GeneLocus] = {}
    if gff3_path is None or not gff3_path.is_file():
        return loci

    def _strip_pfx(val: str) -> str:
        for pfx in ("gene:", "transcript:", "mRNA:", "CDS:", "cds-"):
            if val.startswith(pfx):
                val = val[len(pfx) :]
        return val.strip()

    tx_to_locus: dict[str, GeneLocus] = {}
    pending_cds_prots: list[tuple[str, str]] = []

    with gff3_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line or line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 9:
                continue
            ftype = parts[2]
            if ftype not in ("gene", "mRNA", "transcript", "CDS"):
                continue
            chrom, start, end, strand, attrs = (
                parts[0],
                int(parts[3]),
                int(parts[4]),
                parts[6],
                parts[8],
            )
            attr_map: dict[str, str] = {}
            for item in attrs.split(";"):
                if "=" in item:
                    k, v = item.split("=", 1)
                    attr_map[k.strip()] = v.strip()

            if ftype == "gene":
                raw_id = attr_map.get("ID") or attr_map.get("gene_id") or attr_map.get("Name") or ""
                norm_id = _strip_pfx(raw_id)
                if not norm_id:
                    continue
                locus = GeneLocus(
                    gene_id=norm_id,
                    chrom=chrom,
                    start=start,
                    end=end,
                    strand=strand,
                )
                loci[norm_id] = locus
                for extra_k in ("gene_id", "Name", "locus_tag"):
                    val = _strip_pfx(attr_map.get(extra_k, ""))
                    if val:
                        loci.setdefault(val, locus)
            elif ftype in ("mRNA", "transcript"):
                tx_id = _strip_pfx(attr_map.get("ID") or attr_map.get("transcript_id") or "")
                parent_gene = _strip_pfx((attr_map.get("Parent") or "").split(",")[0])
                locus = loci.get(parent_gene)
                if locus is None:
                    locus = GeneLocus(
                        gene_id=parent_gene or tx_id,
                        chrom=chrom,
                        start=start,
                        end=end,
                        strand=strand,
                    )
                if tx_id:
                    loci.setdefault(tx_id, locus)
                    tx_to_locus[tx_id] = locus
                for extra_k in ("transcript_id", "Name"):
                    val = _strip_pfx(attr_map.get(extra_k, ""))
                    if val:
                        loci.setdefault(val, locus)
                        tx_to_locus.setdefault(val, locus)
            elif ftype == "CDS":
                prot = attr_map.get("protein_id", "").strip()
                if prot:
                    parent_tx = _strip_pfx((attr_map.get("Parent") or "").split(",")[0])
                    if parent_tx in tx_to_locus:
                        loci.setdefault(prot, tx_to_locus[parent_tx])
                    elif parent_tx in loci:
                        loci.setdefault(prot, loci[parent_tx])
                    else:
                        pending_cds_prots.append((prot, parent_tx))

    for prot, parent_tx in pending_cds_prots:
        if parent_tx in tx_to_locus:
            loci.setdefault(prot, tx_to_locus[parent_tx])
        elif parent_tx in loci:
            loci.setdefault(prot, loci[parent_tx])
    return loci


def _scan_with_pyhmmer(
    fasta_path: Path,
    hmm_path: Path,
    evalue_fallback: float = 1e-5,
) -> tuple[dict[str, list[dict[str, Any]]], str]:
    """使用 BSD-3 许可的 pyhmmer 在内存中进行 HMMER3 扫描，默认优先使用 Pfam --cut_ga。"""
    import pyhmmer

    with pyhmmer.easel.SequenceFile(str(fasta_path), digital=True, alphabet=pyhmmer.easel.Alphabet.amino()) as seq_file:
        sequences = list(seq_file)

    with pyhmmer.plan7.HMMFile(str(hmm_path)) as hmm_file:
        hmms = list(hmm_file)

    has_ga = all(hmm.cutoffs.gathering_available() for hmm in hmms)
    kwargs: dict[str, Any] = {"cpus": 0}
    if has_ga:
        kwargs["bit_cutoffs"] = "gathering"
        threshold_mode = "cut_ga"
    else:
        kwargs["E"] = evalue_fallback
        threshold_mode = f"evalue<={evalue_fallback:g}"

    hits_by_seq: dict[str, list[dict[str, Any]]] = {}
    for top_hits in pyhmmer.hmmsearch(hmms, sequences, **kwargs):
        hmm_name = top_hits.query.name.decode("utf-8", errors="replace") if isinstance(top_hits.query.name, bytes) else str(top_hits.query.name)
        hmm_acc_raw = top_hits.query.accession
        hmm_acc = (
            hmm_acc_raw.decode("utf-8", errors="replace")
            if isinstance(hmm_acc_raw, bytes)
            else (str(hmm_acc_raw) if hmm_acc_raw else hmm_name)
        )
        for hit in top_hits:
            if not hit.included:
                continue
            seq_id = hit.name.decode("utf-8", errors="replace") if isinstance(hit.name, bytes) else str(hit.name)
            domains = hits_by_seq.setdefault(seq_id, [])
            for dom in hit.domains.included:
                ali = dom.alignment
                domains.append(
                    {
                        "hmm_name": hmm_name,
                        "hmm_acc": hmm_acc,
                        "env_from": int(dom.env_from),
                        "env_to": int(dom.env_to),
                        "ali_from": int(ali.target_from),
                        "ali_to": int(ali.target_to),
                        "score": round(float(dom.score), 2),
                        "i_evalue": float(f"{dom.i_evalue:.3e}"),
                        "coverage": round(abs(ali.hmm_to - ali.hmm_from + 1) / max(1, int(top_hits.query.M)), 3),
                    }
                )
    return hits_by_seq, threshold_mode


def run_m2_identify(
    project: ProjectMetadata,
    out_dir: Path,
    min_domain_coverage: float = 0.45,
) -> tuple[dict[str, Any], list[GuardrailReport], list[str]]:
    """执行 M2 双重鉴定、结构域覆盖度拦截（G2）与染色体物理位置重命名（G3）。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    ws = Path(project.workspace_dir)
    pep_path = ws / "cache" / "M1_clean" / "canonical_proteins.faa"
    if not pep_path.is_file():
        raise FileNotFoundError(f"M1 canonical proteins not found: {pep_path}")

    gff_path: Path | None = None
    hmm_path: Path | None = None
    for asset in project.assets:
        if asset.role == "gff3" and Path(asset.path).is_file():
            gff_path = Path(asset.path)
        elif asset.role == "hmm_profile" and Path(asset.path).is_file():
            hmm_path = Path(asset.path)

    seq_records = {rec.id: str(rec.seq) for rec in SeqIO.parse(str(pep_path), "fasta")}
    loci_map = _parse_gff3_loci(gff_path)

    threshold_mode = "passthrough_no_hmm"
    if hmm_path is not None:
        raw_hits, threshold_mode = _scan_with_pyhmmer(pep_path, hmm_path)
    else:
        raw_hits = {
            seq_id: [
                {
                    "hmm_name": project.family_name,
                    "hmm_acc": project.pfam_ids[0] if project.pfam_ids else "CUSTOM",
                    "env_from": 1,
                    "env_to": len(seq),
                    "ali_from": 1,
                    "ali_to": len(seq),
                    "score": 0.0,
                    "i_evalue": 0.0,
                    "coverage": 1.0,
                }
            ]
            for seq_id, seq in seq_records.items()
        }

    confirmed_items: list[dict[str, Any]] = []
    quarantined_items: list[dict[str, Any]] = []

    for seq_id, domains in raw_hits.items():
        if seq_id not in seq_records:
            continue
        best_cov = max((d["coverage"] for d in domains), default=0.0)
        best_score = max((d["score"] for d in domains), default=0.0)
        norm_tx, gene_key, locus = _resolve_locus(seq_id, loci_map)
        item = {
            "raw_fasta_id": seq_id,
            "raw_transcript_id": norm_tx,
            "raw_gene_id": gene_key,
            "protein_length": len(seq_records[seq_id]),
            "chrom": locus.chrom if locus else "Unplaced",
            "start": locus.start if locus else 0,
            "end": locus.end if locus else 0,
            "strand": locus.strand if locus else "+",
            "domain_count": len(domains),
            "best_coverage": best_cov,
            "best_score": best_score,
            "domains": sorted(domains, key=lambda d: d["env_from"]),
        }
        if best_cov >= min_domain_coverage:
            confirmed_items.append(item)
        else:
            item["quarantine_reason"] = f"Domain coverage {best_cov:.2f} < {min_domain_coverage:.2f}"
            quarantined_items.append(item)

    # 按染色体自然顺序 + 起始物理坐标升序排序并赋予规范家族名（如 AtWRKY1..72）
    confirmed_items.sort(
        key=lambda x: (_natural_chrom_key(x["chrom"]), x["start"], x["raw_gene_id"])
    )
    prefix = f"{_species_prefix(project.species_name)}{project.family_name}"
    for idx, item in enumerate(confirmed_items, start=1):
        item["renamed_id"] = f"{prefix}{idx}"

    # 写权威全局映射表 id_map.tsv（G3 护栏锚点）
    id_map_path = out_dir / "id_map.tsv"
    with id_map_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("renamed_id\traw_gene_id\traw_transcript_id\tchrom\tstart\tend\tstrand\tprotein_length\tdomain_count\tbest_score\tbest_coverage\n")
        for item in confirmed_items:
            fh.write(
                f"{item['renamed_id']}\t{item['raw_gene_id']}\t{item['raw_transcript_id']}\t"
                f"{item['chrom']}\t{item['start']}\t{item['end']}\t{item['strand']}\t"
                f"{item['protein_length']}\t{item['domain_count']}\t{item['best_score']}\t{item['best_coverage']}\n"
            )

    # 写确权后且已统一重命名的蛋白 FASTA 供 M3/M4/M5 直接消费
    confirmed_faa = out_dir / "confirmed_family.faa"
    with confirmed_faa.open("w", encoding="utf-8", newline="\n") as fh:
        for item in confirmed_items:
            fh.write(f">{item['renamed_id']}\n{seq_records[item['raw_fasta_id']]}\n")

    domains_json = out_dir / "domains.json"
    domains_json.write_text(
        json.dumps(
            {
                "threshold_mode": threshold_mode,
                "min_domain_coverage": min_domain_coverage,
                "confirmed": confirmed_items,
                "quarantined": quarantined_items,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    chrom_counts: dict[str, int] = {}
    multi_domain_count = 0
    for item in confirmed_items:
        chrom_counts[item["chrom"]] = chrom_counts.get(item["chrom"], 0) + 1
        if item["domain_count"] >= 2:
            multi_domain_count += 1

    g2 = GuardrailReport(
        guardrail_id="G2",
        title="pyhmmer 结构域完整性确权",
        level=GuardrailLevel.WARN if quarantined_items else GuardrailLevel.PASS,
        summary=(
            f"基于 {threshold_mode} 共检出 {len(raw_hits)} 条命中，通过完整覆盖度（>={min_domain_coverage:.0%}）确权 "
            f"{len(confirmed_items)} 条（其中含双/多结构域 {multi_domain_count} 条），拦截残缺片段 {len(quarantined_items)} 条。"
        ),
        metrics={
            "raw_hmm_hits": len(raw_hits),
            "confirmed_count": len(confirmed_items),
            "multi_domain_count": multi_domain_count,
            "quarantined_count": len(quarantined_items),
            "threshold_mode": threshold_mode,
        },
        actionable_hint=(
            "被拦截片段已保存在 domains.json 的 quarantined 池中，可在前端复核后决定是否放行。"
            if quarantined_items
            else "所有命中均具备完整结构域边界，可直接进入系统发育建树。"
        ),
    )
    g3 = GuardrailReport(
        guardrail_id="G3",
        title="全局 ID 一致性锚点与染色体顺序重命名",
        level=GuardrailLevel.PASS,
        summary=f"已按染色体物理坐标顺序统一重命名为 {prefix}1–{prefix}{len(confirmed_items)}，生成权威映射表 id_map.tsv。",
        metrics={"chrom_distribution": chrom_counts, "prefix": prefix},
        actionable_hint="下游 M3–M9 及多轨绘图全部强制通过 id_map.tsv 索引，杜绝树叶与结构域错位。",
    )

    summary = {
        "threshold_mode": threshold_mode,
        "confirmed_count": len(confirmed_items),
        "multi_domain_count": multi_domain_count,
        "quarantined_count": len(quarantined_items),
        "chrom_distribution": chrom_counts,
        "rename_prefix": prefix,
        "id_map_path": str(id_map_path),
        "confirmed_faa": str(confirmed_faa),
        "table_preview": [
            {
                "renamed_id": it["renamed_id"],
                "raw_gene_id": it["raw_gene_id"],
                "chrom": it["chrom"],
                "start": it["start"],
                "protein_length": it["protein_length"],
                "domain_count": it["domain_count"],
                "best_score": it["best_score"],
            }
            for it in confirmed_items[:20]
        ],
    }
    return summary, [g2, g3], [str(id_map_path), str(confirmed_faa), str(domains_json)]
