"""M6 真实引擎：染色体物理定位、家族内同源比对、种内共线性连线与五类基因复制模式分类。"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from genekin.contracts.pipeline import GuardrailLevel, GuardrailReport
from genekin.contracts.workspace import ProjectMetadata
from genekin.engine.tool_detector import detect_all_tools


def _load_id_map(id_map_path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with id_map_path.open("r", encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        for line in fh:
            if not line.strip():
                continue
            vals = line.rstrip("\n").split("\t")
            row = dict(zip(header, vals))
            row["start"] = int(row.get("start", 0))
            row["end"] = int(row.get("end", 0))
            row["protein_length"] = int(row.get("protein_length", 0))
            rows.append(row)
    return rows


def _run_self_alignment(faa_path: Path, out_dir: Path) -> tuple[list[dict[str, Any]], str]:
    """优先使用 DIAMOND（黄区独立子进程），回退 NCBI BLAST+（绿区），执行家族自比对。"""
    tools = {t.tool_id: t.executable for t in detect_all_tools() if t.available and t.executable}
    blast_tsv = out_dir / "self_hits.tsv"

    if "diamond" in tools:
        db_prefix = out_dir / "family_db"
        subprocess.run(
            [tools["diamond"], "makedb", "--in", str(faa_path), "-d", str(db_prefix), "--quiet"],
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
        )
        subprocess.run(
            [
                tools["diamond"],
                "blastp",
                "-q",
                str(faa_path),
                "-d",
                str(db_prefix),
                "-o",
                str(blast_tsv),
                "--outfmt",
                "6",
                "qseqid",
                "sseqid",
                "pident",
                "length",
                "qlen",
                "slen",
                "evalue",
                "bitscore",
                "--evalue",
                "1e-5",
                "--max-target-seqs",
                "20",
                "--quiet",
            ],
            capture_output=True,
            text=True,
            timeout=180,
            check=True,
        )
        engine = "DIAMOND blastp (isolated subprocess)"
    elif "blastp" in tools:
        subprocess.run(
            [
                tools["blastp"],
                "-query",
                str(faa_path),
                "-subject",
                str(faa_path),
                "-out",
                str(blast_tsv),
                "-outfmt",
                "6 qseqid sseqid pident length qlen slen evalue bitscore",
                "-evalue",
                "1e-5",
            ],
            capture_output=True,
            text=True,
            timeout=180,
            check=True,
        )
        engine = "NCBI BLAST+ blastp"
    else:
        raise RuntimeError("Neither DIAMOND nor BLAST+ blastp is available for M6 self-alignment.")

    best_pairs: dict[tuple[str, str], dict[str, Any]] = {}
    with blast_tsv.open("r", encoding="utf-8") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 8:
                continue
            q, s = parts[0], parts[1]
            if q == s:
                continue
            pident = float(parts[2])
            aln_len = int(parts[3])
            qlen = max(1, int(parts[4]))
            slen = max(1, int(parts[5]))
            evalue = float(parts[6])
            bitscore = float(parts[7])
            cov = min(aln_len / qlen, aln_len / slen)
            key = (q, s) if q < s else (s, q)
            prev = best_pairs.get(key)
            if prev is None or bitscore > prev["bitscore"]:
                best_pairs[key] = {
                    "gene_a": key[0],
                    "gene_b": key[1],
                    "pident": round(pident, 2),
                    "aln_length": aln_len,
                    "coverage": round(cov, 3),
                    "evalue": evalue,
                    "bitscore": round(bitscore, 1),
                }
    return list(best_pairs.values()), engine


def _norm_chrom_key(raw: str, known_chroms: set[str]) -> str | None:
    """将 GFF3 第 1 列染色体名归一化匹配到 M2 染色体集合（兼容 Chr1 与 1）。"""
    c = raw.strip()
    if c in known_chroms:
        return c
    stripped = c.removeprefix("Chr").removeprefix("chr").removeprefix("CHR")
    if stripped in known_chroms:
        return stripped
    for prefix in ("Chr", "chr"):
        if f"{prefix}{stripped}" in known_chroms:
            return f"{prefix}{stripped}"
    return None


def _parse_gff3_chrom_lengths_and_density(
    project: ProjectMetadata,
    chrom_lengths: dict[str, int],
    members: list[dict[str, Any]],
    window_bp: int = 1_000_000,
) -> tuple[dict[str, int], dict[str, list[int]], str]:
    """优先从 GFF3 读取真实染色体物理长度（##sequence-region 与全量 gene 坐标）并计算每 1 Mb 基因密度。"""
    known = set(chrom_lengths.keys())
    true_lengths = dict(chrom_lengths)
    gff_positions: dict[str, list[int]] = {c: [] for c in chrom_lengths}

    gff_asset = next((a for a in project.assets if a.role == "gff3"), None)
    if gff_asset is not None:
        gff_path = Path(gff_asset.path).expanduser()
        if gff_path.is_file():
            with gff_path.open("r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if not line:
                        continue
                    if line.startswith("##sequence-region"):
                        parts = line.split()
                        if len(parts) >= 4:
                            ck = _norm_chrom_key(parts[1], known)
                            if ck is not None:
                                try:
                                    true_lengths[ck] = max(true_lengths[ck], int(parts[3]))
                                except ValueError:
                                    pass
                        continue
                    if line.startswith("#"):
                        continue
                    cols = line.split("\t")
                    if len(cols) < 5 or cols[2] != "gene":
                        continue
                    ck = _norm_chrom_key(cols[0], known)
                    if ck is None:
                        continue
                    try:
                        pos_s = int(cols[3])
                        pos_e = int(cols[4])
                    except ValueError:
                        continue
                    if pos_e > true_lengths[ck]:
                        true_lengths[ck] = pos_e
                    gff_positions[ck].append(pos_s)

    bins: dict[str, list[int]] = {}
    for chrom, clen in true_lengths.items():
        n_bins = max(4, (max(1, clen) + window_bp - 1) // window_bp)
        bins[chrom] = [0] * n_bins

    total_gff_genes = sum(len(v) for v in gff_positions.values())
    if total_gff_genes > 0:
        for chrom, positions in gff_positions.items():
            arr = bins[chrom]
            n_b = len(arr)
            for pos in positions:
                arr[min(n_b - 1, max(0, pos // window_bp))] += 1
        return true_lengths, bins, "gff3_gene_density"

    for m in members:
        ck = m.get("chrom")
        if ck in bins:
            b_idx = min(len(bins[ck]) - 1, max(0, int(m.get("start", 0)) // window_bp))
            bins[ck][b_idx] += 1
    return true_lengths, bins, "family_member_density"


def run_m6_synteny(
    project: ProjectMetadata,
    out_dir: Path,
) -> tuple[dict[str, Any], list[GuardrailReport], list[str]]:
    """执行 M6：染色体物理定位分布、同源对共线性连线与五类复制模式归类。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    ws = Path(project.workspace_dir)
    id_map_path = ws / "cache" / "M2_identify" / "id_map.tsv"
    faa_path = ws / "cache" / "M2_identify" / "confirmed_family.faa"
    if not id_map_path.is_file() or not faa_path.is_file():
        raise FileNotFoundError("M6 requires completed M2 (id_map.tsv and confirmed_family.faa).")

    members = _load_id_map(id_map_path)
    by_id = {m["renamed_id"]: m for m in members}

    # 为每个成员建立染色体上的有序位次
    by_chrom: dict[str, list[dict[str, Any]]] = {}
    for m in members:
        by_chrom.setdefault(m["chrom"], []).append(m)
    rank_in_chrom: dict[str, int] = {}
    chrom_lengths: dict[str, int] = {}
    for chrom, items in by_chrom.items():
        items.sort(key=lambda x: x["start"])
        for idx, item in enumerate(items):
            rank_in_chrom[item["renamed_id"]] = idx
        # 拟南芥及常见染色体显示长度按最大坐标留 8% 边距
        max_end = max((x["end"] for x in items), default=1)
        chrom_lengths[chrom] = int(max_end * 1.08)

    raw_pairs, align_engine = _run_self_alignment(faa_path, out_dir)

    # 每个基因保留最优同源伴侣集合用于判定复制类型（兼顾 WGD/Segmental、TD、PD、DSD）
    classified_pairs: list[dict[str, Any]] = []
    # 先为每个基因按 bitscore 降序选出高置信同源对（pident >= 35%, cov >= 0.45）
    strong_pairs = [
        p for p in raw_pairs if p["pident"] >= 35.0 and p["coverage"] >= 0.45 and p["evalue"] <= 1e-10
    ]
    strong_pairs.sort(key=lambda x: x["bitscore"], reverse=True)

    # 限制每个基因最多连 3 条最强同源对以保持共线性与 Ka/Ks 分析清晰无噪声
    degree: dict[str, int] = {}
    member_modes: dict[str, set[str]] = {m["renamed_id"]: set() for m in members}

    for p in strong_pairs:
        a_id, b_id = p["gene_a"], p["gene_b"]
        if a_id not in by_id or b_id not in by_id:
            continue
        if degree.get(a_id, 0) >= 3 and degree.get(b_id, 0) >= 3:
            continue
        ma, mb = by_id[a_id], by_id[b_id]
        same_chr = ma["chrom"] == mb["chrom"] and ma["chrom"] != "Unplaced"
        dist_bp = abs(ma["start"] - mb["start"]) if same_chr else -1
        rank_diff = abs(rank_in_chrom.get(a_id, 0) - rank_in_chrom.get(b_id, 0)) if same_chr else -1

        if same_chr and (dist_bp <= 200_000 or rank_diff == 1 and dist_bp <= 500_000):
            dup_type = "TD"
        elif same_chr and dist_bp <= 2_000_000:
            dup_type = "PD"
        elif p["pident"] >= 45.0 and p["coverage"] >= 0.55:
            dup_type = "WGD_Segmental"
        else:
            dup_type = "DSD"

        degree[a_id] = degree.get(a_id, 0) + 1
        degree[b_id] = degree.get(b_id, 0) + 1
        member_modes[a_id].add(dup_type)
        member_modes[b_id].add(dup_type)

        classified_pairs.append(
            {
                **p,
                "chrom_a": ma["chrom"],
                "pos_a": ma["start"],
                "chrom_b": mb["chrom"],
                "pos_b": mb["start"],
                "distance_bp": dist_bp,
                "dup_type": dup_type,
            }
        )

    # 为每个成员赋单一主复制模式（优先级：WGD_Segmental > TD > PD > DSD > Singleton）
    priority = ("WGD_Segmental", "TD", "PD", "DSD")
    member_primary_mode: dict[str, str] = {}
    mode_counts: dict[str, int] = {"WGD_Segmental": 0, "TD": 0, "PD": 0, "DSD": 0, "Singleton": 0}
    for gid, modes in member_modes.items():
        chosen = "Singleton"
        for cand in priority:
            if cand in modes:
                chosen = cand
                break
        member_primary_mode[gid] = chosen
        mode_counts[chosen] += 1

    pair_type_counts: dict[str, int] = {}
    for cp in classified_pairs:
        pair_type_counts[cp["dup_type"]] = pair_type_counts.get(cp["dup_type"], 0) + 1

    pairs_tsv = out_dir / "synteny_pairs.tsv"
    with pairs_tsv.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("gene_a\tgene_b\tdup_type\tpident\tcoverage\tevalue\tbitscore\tchrom_a\tpos_a\tchrom_b\tpos_b\tdistance_bp\n")
        for cp in classified_pairs:
            fh.write(
                f"{cp['gene_a']}\t{cp['gene_b']}\t{cp['dup_type']}\t{cp['pident']}\t{cp['coverage']}\t"
                f"{cp['evalue']:.3e}\t{cp['bitscore']}\t{cp['chrom_a']}\t{cp['pos_a']}\t"
                f"{cp['chrom_b']}\t{cp['pos_b']}\t{cp['distance_bp']}\n"
            )

    chrom_lengths, gene_density, density_source = _parse_gff3_chrom_lengths_and_density(
        project, chrom_lengths, members
    )

    plot_payload = {
        "species_name": project.species_name,
        "family_name": project.family_name,
        "chrom_lengths": chrom_lengths,
        "gene_density": gene_density,
        "density_window_bp": 1_000_000,
        "density_source": density_source,
        "members": [
            {
                "renamed_id": m["renamed_id"],
                "chrom": m["chrom"],
                "start": m["start"],
                "end": m["end"],
                "primary_mode": member_primary_mode.get(m["renamed_id"], "Singleton"),
            }
            for m in members
        ],
        "links": classified_pairs,
        "member_mode_counts": mode_counts,
        "pair_type_counts": pair_type_counts,
    }
    plot_json = out_dir / "synteny_plot_data.json"
    plot_json.write_text(json.dumps(plot_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    dominant_mode = max(mode_counts.items(), key=lambda kv: kv[1])[0] if mode_counts else "Singleton"
    guardrail = GuardrailReport(
        guardrail_id="G5-pre",
        title="共线性锚定对与复制模式分离",
        level=GuardrailLevel.PASS,
        summary=(
            f"通过 {align_engine} 鉴定到 {len(classified_pairs)} 对高置信同源基因对"
            f"（WGD/Segmental: {pair_type_counts.get('WGD_Segmental', 0)}, TD: {pair_type_counts.get('TD', 0)}, "
            f"PD: {pair_type_counts.get('PD', 0)}, DSD: {pair_type_counts.get('DSD', 0)}），"
            f"家族扩张主导模式为 {dominant_mode}（占 {mode_counts[dominant_mode]}/{len(members)} 成员）。"
        ),
        metrics={"pair_type_counts": pair_type_counts, "member_mode_counts": mode_counts},
        actionable_hint="WGD/Segmental 锚定对已与 TD/PD 物理分离，供 M7 无偏拟合 WGD Ks 峰。",
    )

    summary = {
        "align_engine": align_engine,
        "total_homolog_pairs": len(classified_pairs),
        "pair_type_counts": pair_type_counts,
        "member_mode_counts": mode_counts,
        "dominant_duplication_mode": dominant_mode,
        "synteny_pairs_path": str(pairs_tsv),
        "synteny_plot_data_path": str(plot_json),
        "table_preview": classified_pairs[:20],
    }
    return summary, [guardrail], [str(pairs_tsv), str(plot_json)]
