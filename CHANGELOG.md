# Changelog

All notable changes to **GeneKin** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-20

### Added
- **Milestone 1A (M2 / M4 / M5 Real Pipeline & Publication Vector Export)**:
  - **M2 (`m2_identify.py`)**: Integrated in-memory `pyhmmer` (`--cut_ga` gathering threshold), multi-pattern GFF3 ID normalization, domain coverage guardrail (`G2`), natural chromosomal ordering rename (`AtWRKY1..72`), and authoritative `id_map.tsv` (`G3`).
  - **M4 (`m4_phylogeny.py`)**: Integrated `MAFFT --auto`, built-in gap trimmer (with `trimAl` auto-upgrade), `FastTree 2` / `IQ-TREE 3` ML phylogeny (`G4`), midpoint rooting, ladderization, and automated subfamily clustering.
  - **M5 (`m5_structure.py` & `composite_renderer.py`)**: Built unified 5'-to-3' GFF3 exon/CDS/UTR + Pfam domain + ML tree layout JSON shared between frontend interactive SVG (`CompositeFigureCanvas.tsx`) and backend true-vector `PDF` / `SVG` / `600 DPI PNG` export (`pdf.fonttype=42`, exact `175 mm` double-column sizing).
  - **AI Chat-to-Plot & Live DeepSeek Verification**: Added strict whitelist `plot_patch` sanitization and verified zero-hallucination grounded interpretation + natural-language palette switching against live DeepSeek API.

## [0.1.0] - 2026-12-20

### Added
- **Milestone 0 Foundation**: Bootstrapped monorepo with `backend/` (Python FastAPI + SQLite + `uv`) and `apps/desktop/` (Tauri v2 Rust shell + React 19 + TypeScript + Tailwind CSS v4).
- **Four Core Contracts**: Froze Pydantic v2 & TypeScript 1:1 contracts for Workspace/Project metadata, 9-step DAG pipeline with 7 QC guardrails, declarative `PlotSpec JSON`, and `AIGroundedContext` with strict raw-sequence privacy guardrail.
- **Working M1 & M3 Engines + Golden Dataset**: Bundled public *Arabidopsis thaliana* TAIR10 *WRKY* (72 canonical genes, `PF03106_WRKY.hmm`) with dual MD5/SHA-256 checksums, real FASTA/GFF3 canonical deduplication (M1), Biopython ProtParam physicochemical calculator (M3), cache-key resume DAG runner, OpenAI-compatible AI client with offline deterministic fallback, and 3-pane Apple HIG desktop UI.
- **Verification**: Passed `py_compile`, `pytest` (3/3), `tsc --noEmit`, `vite build`, Tauri `cargo check` (0 warnings), and live HTTP end-to-end double-check.

## [0.0.1] - 2026-12-20

### Added
- Completed product positioning and technical architecture design for **GeneKin** (`Tauri v2 + React 19 + Python FastAPI + SQLite`).
- Defined project governance, 3-tier license compliance boundaries, 7 bioinformatics QC guardrails, and zero-hallucination AI grounded-context rules in `AGENTS.md`.
- Authored full v1.0 MVP architecture blueprint and Milestone 0–3 roadmap in `docs/ARCHITECTURE.md`.
- Added `.gitignore` tailored for hybrid Rust/TypeScript/Python bioinformatics workspaces.
