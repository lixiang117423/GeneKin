# Changelog

All notable changes to **GeneKin** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.5.0] - 2026-12-20

### Added
- **V2 Pan-Genome Gene Family Engine (`modules/pangenome.py`, `plotting/pangenome_renderer.py`)**:
  - Added dual-mode pan-genome scanning: DNA-level `tblastn` reference-guided exon-clustering scan (zero GFF3 dependency, directly compatible with raw chromosome assemblies) and multi-accession `pyhmmer` + `BLASTP` proteome batch mode.
  - Implemented PAV/CNV copy-number matrix, 4-tier classification (`Core`, `Soft-core`, `Dispensable`, `Private`), permutation-based Heaps law openness fitting (`N(n) = kappa * n^alpha`), and internal-stop/pseudogene allele flagging (`G-PAN`).
  - Added Igolkina et al. (2025, *Nature Genetics*, ENA `PRJEB73474`) 27-accession *A. thaliana* manifest (`examples/at_pangenome_27/manifest_27_accessions.tsv`) and cross-platform downloader (`scripts/download_at27_pangenome.sh`).
  - Built publication-ready dual-panel pan-genome atlas vector renderer (PDF/SVG/600 DPI PNG), desktop "泛基因组 (V2)" interactive panel (`PangenomePanel.tsx`), MCP tool `genekin_run_pangenome`, and automatic `V2_pangenome` grounded context injection for AI interpretation.
  - Verified end-to-end on real `PRJEB73474` cross-continental *A. thaliana* assemblies (`Col-0.6909`, `Sha.10015`, `Tnz-1.10024`), live DeepSeek interpretation, and rebuilt macOS `GeneKin.app` / `GeneKin_0.5.0_aarch64.dmg`.

## [0.4.1] - 2026-12-20

### Added
- **Desktop Release Polish & Native macOS Bundles**:
  - Integrated `tauri-plugin-dialog` (`@tauri-apps/plugin-dialog`) so every custom input field in the desktop app opens the native macOS/Windows file picker.
  - Hardened Rust Sidecar Python resolution (`lib.rs`) and added automatic frontend `/health` reconnection so double-clicking `GeneKin.app` launches the local FastAPI engine automatically.
  - Generated 1024×1024 phylogenetic-branch application icons (`icon.png` and macOS `icon.icns`) and verified release builds (`GeneKin.app` and `GeneKin_0.4.1_aarch64.dmg`).

## [0.4.0] - 2026-12-20

### Added
- **Milestone 2 (One-Click Delivery Center, Manuscript Drafting & Local Deterministic MCP Server)**:
  - **Excel Exporter (`exports/excel_exporter.py`)**: Styled multi-sheet workbook (`说明`, `M2_Members`, `M3_Properties`, `M6_Synteny`, `M7_KaKs`, `M8_Promoters`, optional `M9_Expression`) with frozen header row, auto-filter, no merged cells, and low-saturation formatting.
  - **RO-Crate v1.1 Provenance (`exports/ro_crate.py`)**: JSON-LD provenance graph recording input MD5/SHA-256 checksums, live tool versions, 3-tier license zones, guardrail reports, and cache keys.
  - **Apple HIG Single-File HTML Report (`exports/report_builder.py`)**: Self-contained offline HTML report with collapsible sidebar TOC, light/dark adaptive palette, 2x2 provenance bento grids, inline 300 DPI figures with lightbox zoom, auto-paginated tables (>5 rows), and zero external links (verified `OK` via `check_html_report.py`).
  - **Bilingual Manuscript Generator (`exports/manuscript_draft.py`)**: Deterministic Chinese & English *Materials & Methods*, *Results*, and BibTeX generator with optional live LLM academic polishing strictly anchored to grounded facts (verified live with DeepSeek).
  - **Local Deterministic MCP Server (`mcp_server.py`)**: Standard JSON-RPC 2.0 stdio MCP server exposing 6 deterministic tools (`genekin_detect_tools`, `genekin_create_demo_project`, `genekin_run_pipeline`, `genekin_get_grounded_context`, `genekin_export_bundle`, `genekin_generate_manuscript`).
  - **Desktop UI (`App.tsx`)**: Added "一键交付 & 写作" tab for one-click HTML/Excel/RO-Crate download and bilingual Methods/Results generation.
  - **Verification**: Passed 8/8 `pytest`, `tsc --noEmit && vite build`, `check_html_report.py` (`OK`), and live DeepSeek polishing check.

## [0.3.0] - 2026-12-20

### Added
- **Milestone 1B (Complete Single-Genome M1–M9 Pipeline, Custom Import & Multi-Figure Vector Export)**:
  - **Datasets (`docs/DATASETS.md` & `examples/atwrky_tair10/`)**: Registered TAIR10 single-genome and Igolkina et al. (2025, *Nature Genetics*, ENA `PRJEB73474`) 27-genome *A. thaliana* pangenome benchmarks; extracted real 72/72 *AtWRKY* TAIR10 CDS and 5'-upstream 2 kb promoters with MD5/SHA-256 checksums.
  - **M6 (`m6_synteny.py`)**: Integrated DIAMOND/BLAST+ family self-alignment, chromosomal mapping, intraspecific synteny links, and 5-mode duplication classification (WGD/Segmental, TD, PD, DSD, Singleton).
  - **M7 (`m7_selection.py`)**: Implemented zero-ParaAT/zero-KaKs_Calculator green-zone Python protein-guided codon back-translation + Nei-Gojobori (1986) JC-corrected `Ka/Ks`, with `G5` guardrail separating WGD anchors (`Ks` median `0.9246`) and flagging `Ks > 2.0` saturation.
  - **M8 (`m8_promoter.py`)**: Implemented `G6` low-complexity/SSR masking, real promoter GC% calibration (`31.89%` on TAIR10 *AtWRKY*), and open 4-category plant cis-element scanning (Light/Hormone/Stress/Development; `W-box` top hit with 207 sites).
  - **M9 (`m9_expression.py`)**: Implemented optional TPM/FPKM expression alignment, Yanai `Tau` tissue specificity, and 4-way paralog divergence classifier (`Balanced`, `Dominance`, `Specialized`, `Diverged`).
  - **Frontend & Vector Plotting (`extra_renderers.py`, `ExtraFigurePanel.tsx`, `App.tsx`)**: Added custom local-file project wizard (FASTA/GFF3/HMM/CDS/Promoter/TPM) and 4-figure interactive switcher with true-vector PDF/SVG/600 DPI PNG export (`fig1_composite`, `fig3_circos`, `fig5_kaks`, `fig6_promoter_expr`).
  - **Verification**: Passed 6/6 `pytest`, frontend `tsc/vite build`, 4-figure `pdfinfo` checks, and live DeepSeek full M1–M8 interpretation.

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
