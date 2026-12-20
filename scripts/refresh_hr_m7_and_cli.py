#!/usr/bin/env python3
"""使用修正后的 Nei-Gojobori (1986) non_stop 分母公式刷新全部 6 组基准测试的 M7 结果、
G5 消融汇总表与 PAML yn00 CLI 一致性验证，确保代码、表格、图表与稿件口径 100% 一致。"""

from __future__ import annotations

import csv
import json
import shutil
import statistics
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path("/Users/lixiang/Work/01_projects/62_GeneKin")
sys.path.insert(0, str(REPO_ROOT / "backend" / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from genekin.contracts.pipeline import StepId
from genekin.modules.m7_selection import run_m7_selection
from genekin.storage.sqlite_store import SQLiteStore
import run_hr_cli_concordance as cli_bench

PROJECTS_DIR = REPO_ROOT / "result" / "benchmark" / "projects"
TABLES_DIR = REPO_ROOT / "result" / "benchmark" / "tables"

RUNS = [
    ("at_wrky", "Arabidopsis thaliana", "WRKY"),
    ("sl_wrky", "Solanum lycopersicum", "WRKY"),
    ("sl_nac", "Solanum lycopersicum", "NAC"),
    ("pp_wrky", "Prunus persica", "WRKY"),
    ("pp_nac", "Prunus persica", "NAC"),
    ("os_nac", "Oryza sativa", "NAC"),
]


def _write_tsv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames, delimiter="\t")
        w.writeheader()
        w.writerows(rows)


def refresh_m7_all() -> None:
    print("=== Refreshing M7 (fixed Nei-Gojobori 1986 non_stop denominator) across 6 datasets ===")
    # 读入旧 02_species_benchmark_summary.tsv 仅刷新 M7 相关列
    sum_path = TABLES_DIR / "02_species_benchmark_summary.tsv"
    with sum_path.open("r", encoding="utf-8") as fh:
        sum_reader = csv.DictReader(fh, delimiter="\t")
        sum_fields = list(sum_reader.fieldnames or [])
        sum_rows = list(sum_reader)
    sum_by_id = {r["run_id"]: r for r in sum_rows}

    g5_rows: list[dict[str, Any]] = []

    for run_id, species, fam in RUNS:
        rep3_dir = PROJECTS_DIR / run_id / "rep3"
        db_path = rep3_dir / "genekin.sqlite3"
        store = SQLiteStore(db_path)
        pid = store.list_projects()[0].project_id
        proj = store.get_project(pid)
        assert proj is not None

        m7_out = rep3_dir / "cache" / "M7_selection"
        summary, guardrails, artifacts = run_m7_selection(proj, m7_out)

        # 更新 SQLite 中的 M7 步骤摘要与护栏
        step_rec = store.get_step_runs(pid)[StepId.M7_SELECTION]
        step_rec.summary = summary
        step_rec.guardrails = guardrails
        store.save_step_run(pid, step_rec)

        # 同步复制最新 M7 表格至 projects/<run_id>/tables/
        tdir = PROJECTS_DIR / run_id / "tables"
        shutil.copy2(m7_out / "kaks_results.tsv", tdir / "M7_kaks_results.tsv")
        shutil.copy2(m7_out / "kaks_plot_data.json", tdir / "M7_kaks_plot_data.json")

        # 刷新 02_species_benchmark_summary.tsv 中的 M7 列
        sr = sum_by_id[run_id]
        sr["evaluated_kaks_pairs"] = str(summary["evaluated_pairs"])
        sr["valid_unsat_kaks_pairs"] = str(summary["valid_non_saturated_pairs"])
        sr["saturated_ks_gt_2"] = str(summary["saturated_pairs"])
        sr["purifying_pairs"] = str(summary["purifying_pairs"])
        sr["positive_selection_pairs"] = str(summary["positive_pairs"])
        sr["kaks_median"] = "" if summary["kaks_median"] is None else str(summary["kaks_median"])
        sr["wgd_ks_median"] = "" if summary["wgd_anchor_ks_median"] is None else str(summary["wgd_anchor_ks_median"])

        # 重算 06_ablation_g5_kaks.tsv
        all_ks: list[float] = []
        wgd_all: list[float] = []
        wgd_unsat: list[float] = []
        non_wgd_unsat: list[float] = []
        sat_all = 0
        with (tdir / "M7_kaks_results.tsv").open("r", encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                ks = float(row["ks"])
                sat = row["saturated"].lower() == "true" or ks > 2.0
                all_ks.append(ks)
                if sat:
                    sat_all += 1
                if row["dup_type"] == "WGD_Segmental":
                    wgd_all.append(ks)
                    if not sat:
                        wgd_unsat.append(ks)
                elif not sat:
                    non_wgd_unsat.append(ks)

        g5_rows.append(
            {
                "run_id": run_id,
                "species": species,
                "family": fam,
                "all_pairs_n": len(all_ks),
                "all_pairs_ks_median": round(statistics.median(all_ks), 4) if all_ks else "",
                "wgd_pairs_n": len(wgd_all),
                "wgd_unsat_pairs_n": len(wgd_unsat),
                "wgd_unsat_ks_median": round(statistics.median(wgd_unsat), 4) if wgd_unsat else "",
                "wgd_unsat_ks_iqr": (
                    round(statistics.quantiles(wgd_unsat, n=4)[2] - statistics.quantiles(wgd_unsat, n=4)[0], 4)
                    if len(wgd_unsat) >= 4
                    else ""
                ),
                "non_wgd_unsat_pairs_n": len(non_wgd_unsat),
                "saturated_gt2_n": sat_all,
                "saturated_gt2_pct": round(100.0 * sat_all / max(1, len(all_ks)), 2),
                "noise_or_saturated_excluded_n": len(all_ks) - len(wgd_unsat),
                "noise_or_saturated_excluded_pct": round(100.0 * (len(all_ks) - len(wgd_unsat)) / max(1, len(all_ks)), 2),
            }
        )
        print(
            f"  {run_id:8s} | eval={summary['evaluated_pairs']:3d} unsat={summary['valid_non_saturated_pairs']:3d} "
            f"sat={summary['saturated_pairs']:3d} pos={summary['positive_pairs']} "
            f"| Ka/Ks_med={summary['kaks_median']} | WGD_Ks_med={summary['wgd_anchor_ks_median']}"
        )

    _write_tsv(sum_path, sum_fields, sum_rows)
    _write_tsv(TABLES_DIR / "06_ablation_g5_kaks.tsv", list(g5_rows[0].keys()), g5_rows)

    print("\n=== Re-running Benchmark B (M7 vs PAML 4.10.10 yn00) after NG86 fix ===")
    cli_bench.run_benchmark_m7_yn00()


if __name__ == "__main__":
    refresh_m7_all()
