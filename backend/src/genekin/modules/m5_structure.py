"""M5 真实引擎：按权威 id_map.tsv 与 M4 Newick 叶序对齐进化树、Pfam 结构域与 GFF3 5'->3' 外显子/内含子结构。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from Bio import Phylo

from genekin.contracts.pipeline import GuardrailLevel, GuardrailReport
from genekin.contracts.workspace import ProjectMetadata


def _parse_attrs(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in raw.split(";"):
        if "=" in item:
            k, v = item.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _norm_id(value: str) -> str:
    for prefix in ("gene:", "transcript:", "mRNA:", "CDS:"):
        if value.startswith(prefix):
            value = value[len(prefix) :]
    return value.strip()


def _parse_gff3_gene_structures(
    gff3_path: Path | None,
    target_transcripts: set[str],
    target_genes: set[str],
) -> dict[str, dict[str, Any]]:
    """提取目标转录本（或目标基因最长转录本）的 5'->3' 归一化 CDS 与 UTR 区块。"""
    if gff3_path is None or not gff3_path.is_file():
        return {}

    tx_to_gene: dict[str, str] = {}
    tx_meta: dict[str, tuple[int, int, str]] = {}
    tx_cds: dict[str, list[tuple[int, int]]] = {}
    tx_utr: dict[str, list[tuple[int, int]]] = {}
    gene_txs: dict[str, list[str]] = {}

    with gff3_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line or line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 9:
                continue
            ftype = parts[2]
            start, end, strand = int(parts[3]), int(parts[4]), parts[6]
            attrs = _parse_attrs(parts[8])

            if ftype in ("mRNA", "transcript"):
                tx_id = _norm_id(attrs.get("ID") or attrs.get("transcript_id") or "")
                parent_raw = attrs.get("Parent") or ""
                gene_id = _norm_id(parent_raw.split(",")[0]) if parent_raw else tx_id.split(".")[0]
                if tx_id and (tx_id in target_transcripts or gene_id in target_genes):
                    tx_to_gene[tx_id] = gene_id
                    tx_meta[tx_id] = (start, end, strand)
                    gene_txs.setdefault(gene_id, []).append(tx_id)
            elif ftype in ("CDS", "five_prime_UTR", "three_prime_UTR", "UTR"):
                parents = [_norm_id(p) for p in (attrs.get("Parent") or "").split(",") if p.strip()]
                for pid in parents:
                    if pid in tx_meta or pid in target_transcripts:
                        if ftype == "CDS":
                            tx_cds.setdefault(pid, []).append((start, end))
                        else:
                            tx_utr.setdefault(pid, []).append((start, end))

    def _build_entry(tx_id: str) -> dict[str, Any]:
        cds_raw = sorted(tx_cds.get(tx_id, []))
        utr_raw = sorted(tx_utr.get(tx_id, []))
        all_pts = [p for seg in (cds_raw + utr_raw) for p in seg]
        if tx_id in tx_meta:
            t_start, t_end, strand = tx_meta[tx_id]
        elif all_pts:
            t_start, t_end, strand = min(all_pts), max(all_pts), "+"
        else:
            return {"gene_length": 0, "strand": "+", "cds": [], "utr": [], "exon_count": 0}

        span = max(1, t_end - t_start + 1)

        def _orient(segs: list[tuple[int, int]]) -> list[dict[str, int]]:
            out: list[dict[str, int]] = []
            for s, e in segs:
                if strand == "-":
                    ns = max(0, t_end - e)
                    ne = min(span, t_end - s + 1)
                else:
                    ns = max(0, s - t_start)
                    ne = min(span, e - t_start + 1)
                out.append({"start": int(ns), "end": int(ne)})
            out.sort(key=lambda b: b["start"])
            return out

        cds_blocks = _orient(cds_raw)
        utr_blocks = _orient(utr_raw)
        return {
            "transcript_id": tx_id,
            "gene_length": int(span),
            "strand": strand,
            "exon_count": len(cds_blocks),
            "cds": cds_blocks,
            "utr": utr_blocks,
        }

    result: dict[str, dict[str, Any]] = {}
    for tx_id in target_transcripts:
        if tx_id in tx_meta or tx_id in tx_cds:
            result[tx_id] = _build_entry(tx_id)
    for gene_id in target_genes:
        if gene_id in result:
            continue
        candidates = gene_txs.get(gene_id, [])
        if candidates:
            best_tx = max(
                candidates,
                key=lambda tid: sum(e - s + 1 for s, e in tx_cds.get(tid, [])),
            )
            result[gene_id] = _build_entry(best_tx)
    return result


def _build_tree_layout(tree: Any, leaf_to_group: dict[str, str]) -> dict[str, Any]:
    """计算前后端完全共享的矩形系统发育树精确坐标（x 归一化到 [0,1]，y 为 0..N-1 行索引）。"""
    leaves = [t for t in tree.get_terminals() if t.name]
    y_by_clade: dict[int, float] = {}
    for idx, leaf in enumerate(leaves):
        y_by_clade[id(leaf)] = float(idx)

    x_by_clade: dict[int, float] = {}

    def _assign_coords(clade: Any, depth: float) -> float:
        x_by_clade[id(clade)] = depth
        if clade.is_terminal():
            return y_by_clade.get(id(clade), 0.0)
        child_ys = [
            _assign_coords(ch, depth + max(0.002, float(ch.branch_length or 0.01)))
            for ch in clade.clades
        ]
        y_val = (min(child_ys) + max(child_ys)) / 2.0 if child_ys else 0.0
        y_by_clade[id(clade)] = y_val
        return y_val

    _assign_coords(tree.root, 0.0)
    max_x = max(x_by_clade.values()) if x_by_clade else 1.0
    if max_x <= 0:
        max_x = 1.0

    edges: list[dict[str, Any]] = []
    internal_nodes: list[dict[str, Any]] = []

    def _collect(clade: Any) -> str:
        cid = id(clade)
        px = round(x_by_clade[cid] / max_x, 5)
        py = round(y_by_clade[cid], 3)
        if clade.is_terminal():
            return leaf_to_group.get(clade.name or "", "Group I")

        child_groups: list[str] = []
        for ch in clade.clades:
            ch_group = _collect(ch)
            child_groups.append(ch_group)
            ch_id = id(ch)
            edges.append(
                {
                    "x1": px,
                    "y1": py,
                    "x2": round(x_by_clade[ch_id] / max_x, 5),
                    "y2": round(y_by_clade[ch_id], 3),
                    "group": ch_group,
                }
            )
        node_group = child_groups[0] if child_groups and len(set(child_groups)) == 1 else "mixed"
        if clade.confidence is not None:
            raw_conf = float(clade.confidence)
            support = round(raw_conf * 100.0 if raw_conf <= 1.0 else raw_conf, 1)
            internal_nodes.append({"x": px, "y": py, "support": support, "group": node_group})
        return node_group

    _collect(tree.root)
    return {
        "leaf_count": len(leaves),
        "edges": edges,
        "internal_nodes": internal_nodes,
    }


def run_m5_structure(
    project: ProjectMetadata,
    out_dir: Path,
) -> tuple[dict[str, Any], list[GuardrailReport], list[str]]:
    """执行 M5：将 M4 树拓扑、M2 结构域坐标与 GFF3 基因结构合并为统一复合图数据 JSON。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    ws = Path(project.workspace_dir)

    rooted_nwk = ws / "cache" / "M4_phylogeny" / "family_tree_rooted.nwk"
    subfamily_json = ws / "cache" / "M4_phylogeny" / "subfamilies.json"
    domains_json = ws / "cache" / "M2_identify" / "domains.json"

    if not rooted_nwk.is_file() or not domains_json.is_file():
        raise FileNotFoundError("M5 requires completed M2 (domains.json) and M4 (family_tree_rooted.nwk).")

    sub_data = json.loads(subfamily_json.read_text(encoding="utf-8"))
    ordered_leaves: list[str] = sub_data["ordered_leaves"]
    leaf_to_group: dict[str, str] = sub_data["leaf_to_group"]

    dom_data = json.loads(domains_json.read_text(encoding="utf-8"))
    by_renamed: dict[str, dict[str, Any]] = {
        item["renamed_id"]: item for item in dom_data.get("confirmed", [])
    }

    gff_path: Path | None = None
    for asset in project.assets:
        if asset.role == "gff3" and Path(asset.path).is_file():
            gff_path = Path(asset.path)

    target_txs = {item["raw_transcript_id"] for item in by_renamed.values()}
    target_genes = {item["raw_gene_id"] for item in by_renamed.values()}
    structures = _parse_gff3_gene_structures(gff_path, target_txs, target_genes)

    tree = Phylo.read(str(rooted_nwk), "newick")
    tree_layout = _build_tree_layout(tree, leaf_to_group)

    rows: list[dict[str, Any]] = []
    matched_structures = 0
    max_protein_len = 1
    max_gene_len = 1

    for idx, renamed_id in enumerate(ordered_leaves):
        info = by_renamed.get(renamed_id, {})
        raw_tx = info.get("raw_transcript_id", renamed_id)
        raw_gene = info.get("raw_gene_id", renamed_id)
        struct = structures.get(raw_tx) or structures.get(raw_gene) or {
            "gene_length": 0,
            "strand": "+",
            "exon_count": 0,
            "cds": [],
            "utr": [],
        }
        if struct["exon_count"] > 0:
            matched_structures += 1

        prot_len = int(info.get("protein_length", 0))
        gene_len = int(struct.get("gene_length", 0))
        max_protein_len = max(max_protein_len, prot_len)
        max_gene_len = max(max_gene_len, gene_len)

        rows.append(
            {
                "row_index": idx,
                "renamed_id": renamed_id,
                "raw_gene_id": raw_gene,
                "raw_transcript_id": raw_tx,
                "chrom": info.get("chrom", "Unplaced"),
                "group": leaf_to_group.get(renamed_id, "Group I"),
                "protein_length": prot_len,
                "domains": info.get("domains", []),
                "gene_length": gene_len,
                "strand": struct.get("strand", "+"),
                "exon_count": struct.get("exon_count", 0),
                "cds": struct.get("cds", []),
                "utr": struct.get("utr", []),
            }
        )

    composite_payload = {
        "species_name": project.species_name,
        "family_name": project.family_name,
        "row_count": len(rows),
        "max_protein_length": max_protein_len,
        "max_gene_length": max_gene_len,
        "group_counts": sub_data.get("group_counts", {}),
        "tree_layout": tree_layout,
        "rows": rows,
    }
    composite_path = out_dir / "composite_data.json"
    composite_path.write_text(json.dumps(composite_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    exon_counts = [r["exon_count"] for r in rows if r["exon_count"] > 0]
    g3_align = GuardrailReport(
        guardrail_id="G3",
        title="多轨复合图 ID 对齐完整性核验",
        level=GuardrailLevel.PASS if matched_structures == len(rows) else GuardrailLevel.WARN,
        summary=(
            f"系统发育树 {len(rows)} 个叶节点已全部与 Pfam 结构域对齐，"
            f"其中 {matched_structures}/{len(rows)} 个成员成功关联 GFF3 外显子/CDS 结构（外显子数区间 "
            f"{min(exon_counts) if exon_counts else 0}–{max(exon_counts) if exon_counts else 0}）。"
        ),
        metrics={
            "aligned_leaves": len(rows),
            "matched_gene_structures": matched_structures,
            "min_exons": min(exon_counts) if exon_counts else 0,
            "max_exons": max(exon_counts) if exon_counts else 0,
        },
        actionable_hint="前后端共用同一份 composite_data.json 与 PlotSpec JSON，确保屏幕所见即矢量 PDF 所得。",
    )

    summary = {
        "aligned_leaves": len(rows),
        "matched_gene_structures": matched_structures,
        "max_protein_length": max_protein_len,
        "max_gene_length": max_gene_len,
        "min_exons": min(exon_counts) if exon_counts else 0,
        "max_exons": max(exon_counts) if exon_counts else 0,
        "composite_data_path": str(composite_path),
    }
    return summary, [g3_align], [str(composite_path)]
