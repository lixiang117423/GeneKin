"""M4 真实引擎：MAFFT 多序列比对 + 空位/保守度修剪 + FastTree/IQ-TREE 建树 + 自动亚家族聚类。"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from Bio import Phylo, SeqIO

from genekin.contracts.pipeline import GuardrailLevel, GuardrailReport
from genekin.contracts.workspace import ProjectMetadata
from genekin.engine.tool_detector import detect_all_tools


def _tool_map() -> dict[str, str]:
    return {t.tool_id: t.executable for t in detect_all_tools() if t.available and t.executable}


def _trim_alignment_python(
    in_fasta: Path,
    out_fasta: Path,
    max_gap_fraction: float = 0.5,
) -> dict[str, int]:
    """内置纯 Python 列修剪器（当未安装 trimAl 时作为零依赖默认实现）。"""
    records = list(SeqIO.parse(str(in_fasta), "fasta"))
    if not records:
        return {"raw_columns": 0, "trimmed_columns": 0}

    n_seq = len(records)
    raw_len = len(records[0].seq)
    kept_cols: list[int] = []
    for col in range(raw_len):
        gaps = sum(1 for rec in records if str(rec.seq[col]) in ("-", ".", "X", "?"))
        if gaps / n_seq <= max_gap_fraction:
            kept_cols.append(col)

    # 防止过度修剪导致列过少（至少保留 30 列或原长度）
    if len(kept_cols) < min(30, raw_len):
        kept_cols = list(range(raw_len))

    with out_fasta.open("w", encoding="utf-8", newline="\n") as fh:
        for rec in records:
            seq_s = str(rec.seq)
            trimmed = "".join(seq_s[c] for c in kept_cols)
            fh.write(f">{rec.id}\n{trimmed}\n")

    return {"raw_columns": raw_len, "trimmed_columns": len(kept_cols)}


def _assign_subfamilies_from_tree(tree: Any, max_groups: int = 4) -> tuple[list[str], dict[str, str]]:
    """按系统发育树最大分支切分叶序并赋予 Group I..IV 亚家族标签。"""
    try:
        tree.root_at_midpoint()
    except Exception:  # noqa: BLE001
        pass
    tree.ladderize(reverse=True)
    ordered_leaves = [t.name for t in tree.get_terminals() if t.name]
    if not ordered_leaves:
        return [], {}

    # 取根节点向下逐层展开直到得到 3-4 个主要进化枝
    clades = list(tree.root.clades)
    while len(clades) < max_groups:
        splittable = [c for c in clades if not c.is_terminal() and len(c.get_terminals()) >= 4]
        if not splittable:
            break
        largest = max(splittable, key=lambda c: len(c.get_terminals()))
        idx = clades.index(largest)
        clades[idx : idx + 1] = list(largest.clades)

    roman = ["Group I", "Group II", "Group III", "Group IV", "Group V"]
    leaf_to_group: dict[str, str] = {}
    for g_idx, clade in enumerate(clades):
        g_name = roman[min(g_idx, len(roman) - 1)]
        for leaf in clade.get_terminals():
            if leaf.name:
                leaf_to_group[leaf.name] = g_name

    for leaf in ordered_leaves:
        leaf_to_group.setdefault(leaf, "Group I")
    return ordered_leaves, leaf_to_group


def run_m4_phylogeny(
    project: ProjectMetadata,
    out_dir: Path,
    tree_engine: str = "auto",
) -> tuple[dict[str, Any], list[GuardrailReport], list[str]]:
    """执行 M4：MAFFT 比对 -> 列修剪 -> FastTree/IQ-TREE 最大似然建树（含 G4 护栏）。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    ws = Path(project.workspace_dir)
    input_faa = ws / "cache" / "M2_identify" / "confirmed_family.faa"
    if not input_faa.is_file():
        input_faa = ws / "cache" / "M1_clean" / "canonical_proteins.faa"
    if not input_faa.is_file():
        raise FileNotFoundError(f"Input FASTA for M4 not found: {input_faa}")

    seq_count = sum(1 for _ in SeqIO.parse(str(input_faa), "fasta"))
    tools = _tool_map()
    threads = max(1, (os.cpu_count() or 2) // 2)

    aligned_faa = out_dir / "aligned_mafft.faa"
    trimmed_faa = out_dir / "aligned_trimmed.faa"
    tree_nwk = out_dir / "family_tree.nwk"

    # 1. MAFFT 多序列比对（绿区 BSD）
    mafft_exe = tools.get("mafft")
    if not mafft_exe:
        raise RuntimeError("MAFFT executable not found; cannot run M4 alignment.")
    mafft_proc = subprocess.run(
        [mafft_exe, "--auto", "--thread", str(threads), "--quiet", str(input_faa)],
        capture_output=True,
        text=True,
        timeout=300,
        check=True,
    )
    aligned_faa.write_text(mafft_proc.stdout, encoding="utf-8")

    # 2. 列修剪（优先 trimAl 黄区子进程，否则内置 Python 修剪）
    trimal_exe = tools.get("trimal")
    if trimal_exe:
        subprocess.run(
            [trimal_exe, "-in", str(aligned_faa), "-out", str(trimmed_faa), "-automated1"],
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
        )
        raw_len = len(next(SeqIO.parse(str(aligned_faa), "fasta")).seq)
        trim_len = len(next(SeqIO.parse(str(trimmed_faa), "fasta")).seq)
        trim_engine = "trimAl (-automated1)"
        trim_stats = {"raw_columns": raw_len, "trimmed_columns": trim_len}
    else:
        trim_stats = _trim_alignment_python(aligned_faa, trimmed_faa, max_gap_fraction=0.5)
        trim_engine = "built-in Python gap trimmer (<=50% gap)"

    # 3. 系统发育建树（黄区 GPL 独立子进程；G4 护栏：自动决定 FastTree / IQ-TREE 并规避分区 -mem 冲突）
    chosen_engine = tree_engine
    g4_note = ""
    if chosen_engine == "auto":
        # 对桌面端快速一键闭环：有 FastTree 时默认秒级收敛，用户也可切 iqtree 精算
        if "fasttree" in tools:
            chosen_engine = "fasttree"
            g4_note = "桌面一键模式自动选用 FastTree 2（LG/JTT+CAT + SH-like 支持率）实现秒级最大似然建树；专家模式可一键切至 IQ-TREE 3 + 1000 UFBoot。"
        elif "iqtree" in tools:
            chosen_engine = "iqtree"
            g4_note = "调用 IQ-TREE 3 自动模型选择并自动跳过分区冲突参数 -mem。"
        else:
            raise RuntimeError("Neither FastTree nor IQ-TREE is available.")

    if chosen_engine == "fasttree" and "fasttree" in tools:
        ft_proc = subprocess.run(
            [tools["fasttree"], "-lg", "-gamma", str(trimmed_faa)],
            capture_output=True,
            text=True,
            timeout=300,
            check=True,
        )
        tree_nwk.write_text(ft_proc.stdout.strip() + "\n", encoding="utf-8")
        engine_label = "FastTree 2 (-lg -gamma)"
    else:
        iq_prefix = out_dir / "iqtree_run"
        # G4 护栏：绝不在可能分区/自动模式下传入冲突的 -mem 标志
        subprocess.run(
            [
                tools["iqtree"],
                "-s",
                str(trimmed_faa),
                "-m",
                "MFP",
                "-B",
                "1000",
                "-T",
                str(threads),
                "--prefix",
                str(iq_prefix),
                "--redo",
            ],
            capture_output=True,
            text=True,
            timeout=600,
            check=True,
        )
        iq_treefile = Path(f"{iq_prefix}.treefile")
        tree_nwk.write_text(iq_treefile.read_text(encoding="utf-8"), encoding="utf-8")
        engine_label = "IQ-TREE 3 (-m MFP -B 1000)"

    # 4. 解析树拓扑、中点定根与亚家族聚类
    tree = Phylo.read(str(tree_nwk), "newick")
    ordered_leaves, leaf_to_group = _assign_subfamilies_from_tree(tree, max_groups=4)
    # 写回中点定根+阶梯排序后的规范树，确保前后端叶序 100% 一致
    rooted_nwk = out_dir / "family_tree_rooted.nwk"
    Phylo.write(tree, str(rooted_nwk), "newick")

    group_counts: dict[str, int] = {}
    for grp in leaf_to_group.values():
        group_counts[grp] = group_counts.get(grp, 0) + 1

    supports = [
        float(clade.confidence) * (100.0 if float(clade.confidence) <= 1.0 else 1.0)
        for clade in tree.get_nonterminals()
        if clade.confidence is not None
    ]
    high_support_pct = (
        round(sum(1 for s in supports if s >= 70.0) / len(supports) * 100.0, 1)
        if supports
        else 0.0
    )

    subfamily_json = out_dir / "subfamilies.json"
    subfamily_json.write_text(
        json.dumps(
            {
                "ordered_leaves": ordered_leaves,
                "leaf_to_group": leaf_to_group,
                "group_counts": group_counts,
                "engine": engine_label,
                "trim_engine": trim_engine,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    g4 = GuardrailReport(
        guardrail_id="G4",
        title="比对修剪与最大似然建树质控",
        level=GuardrailLevel.PASS,
        summary=(
            f"MAFFT 比对共 {trim_stats['raw_columns']} 列，经 {trim_engine} 保留 {trim_stats['trimmed_columns']} 列保守位点；"
            f"由 {engine_label} 构建 {len(ordered_leaves)} 叶最大似然树（支持率>=70 节点占比 {high_support_pct}%）。"
        ),
        metrics={
            "sequence_count": seq_count,
            "raw_columns": trim_stats["raw_columns"],
            "trimmed_columns": trim_stats["trimmed_columns"],
            "tree_engine": engine_label,
            "high_support_nodes_pct": high_support_pct,
            "group_counts": group_counts,
        },
        actionable_hint=g4_note or "已完成中点定根与阶梯排序，供 M5 多轨图精确对齐。",
    )

    summary = {
        "sequence_count": seq_count,
        "raw_columns": trim_stats["raw_columns"],
        "trimmed_columns": trim_stats["trimmed_columns"],
        "trim_engine": trim_engine,
        "tree_engine": engine_label,
        "high_support_nodes_pct": high_support_pct,
        "group_counts": group_counts,
        "rooted_newick_path": str(rooted_nwk),
    }
    return summary, [g4], [str(aligned_faa), str(trimmed_faa), str(rooted_nwk), str(subfamily_json)]
