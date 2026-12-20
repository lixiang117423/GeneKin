# Changelog

All notable changes to **GeneKin** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.7.1] - 2026-12-20

### Added & Fixed
- **Whole-Project Grounded AI Dossier, Reasoning-Model Resilience, Chat Markdown Tables & Manuscript Abstract AI Highlight (`ai/qa_engine.py`, `ai/client.py`, `api/app.py`, `AiCopilotPanel.tsx`, `manuscript/`)**:
  - Upgraded `qa_engine.py` to feed the entire structured project dossier (zero raw sequences) into AI Q&A: project metadata & input checksums, cached live software/tool versions & license zones (`detect_all_tools`), per-step execution params/durations/artifacts/G1–G7 guardrails, M2 domain-quarantine audit, full compact cross-module member catalog (`member_catalog_rows`, `genes_by_chrom`, `genes_by_subfamily`, `genes_by_dup_mode`, `multi_domain_genes`), duplication-grouped `synteny_pairs_by_type` with merged `Ka/Ks`, per-motif promoter gene rankings (`top_genes_by_motif`), expression Tau extremes, pan-genome summaries, and `figure_specs`.
  - Switched chat Q&A to direct Markdown output with optional fenced `plot_patch` extraction, fixed `content: null` stringification and unclosed `<think>` truncation in `client.py`, added automatic `expect_json=False` retry in `chat_json`, and guaranteed non-empty chat fallback (zero blank bubbles).
  - Upgraded `AiCopilotPanel.tsx` with a full Markdown block renderer (headings, GFM tables, lists, blockquotes, code blocks, inline formatting) and empty-response defensive guard.
  - Strengthened the *Horticulture Research* manuscript Abstract (197 words ≤ 200) and Keywords to highlight GeneKin's integrated, privacy-enforced grounded AI copilot, regenerated `GeneKin_HorticultureResearch.docx` (24-page LibreOffice PDF verified), and refreshed `CHECKSUMS.tsv`.

## [0.7.0] - 2026-12-20

### Added
- **Horticultural Pan-Genome (7 Peach Cultivars), 347-Member NLR Stress Test, Live Cloud LLM Hallucination Audit & draw.io Architecture (`qa_engine.py`, `scripts/run_hr_addon_benchmarks.py`, `scripts/build_hr_panels_r.R`, `result/benchmark/tables/16_*`–`19_*`)**:
  - Fixed empty-content / forced `json_object` truncation edge case in `backend/src/genekin/ai/qa_engine.py` (`expect_json=False` with JSON-or-Markdown extraction + explicit empty-response fallback; passed 21/21 `pytest`).
  - Audited live cloud LLM (`deepseek-flash`) bare vs. GeneKin `AIGroundedContext` across 32 cross-species queries (28 quantitative factual + 4 plot actions): factual exact match jumped from **21.4% (6/28)** to **100.0% (28/28; 32/32 overall)**, numerical hallucination dropped from **42.9% (12/28)** to **0.0% (0/28)**, with 100% inline citations and 1.83× lower latency (`3.69 s` vs. `6.75 s`).
  - Added 7-cultivar chromosome-scale *Prunus persica* horticultural pan-genome benchmark (1.65 GB; `PpWRKY` 58 queries in `108.4 s`, closed $\alpha = 0.000$; `PpNAC` 112 queries in `254.7 s`, open $\alpha = 0.032$, 83 Core / 13 Dispensable / 3 Private / 40 CNV loci) and 347-member *P. persica* NLR (`PF00931`) large-superfamily M1–M8 stress test (`147.8 s`, 678 pairs, 45.2% TD, 28 positive-selection pairs, native Circos PDF in `1.72 s`).
  - Redesigned Figure 1a in `draw.io` with zero arrow misalignment and scrubbed all internal `V2` phase labels across figures, tables, README, and manuscript deliverables.
- **Public GitHub Release Readiness, Manuscript URL Sync & Cross-Platform GitHub Actions CI (`README.md`, `LICENSE`, `.gitignore`, `.github/workflows/release-desktop.yml`)**:
  - Added project `README.md`, MIT `LICENSE` (with 3-tier open-source isolation notice), and `.gitignore` exclusions for local manuscript drafts and heavy benchmark run directories (`result/benchmark/projects/`, `figures/`, `reports/`) while retaining structured source tables (`result/benchmark/tables/`).
  - Updated *Horticulture Research* v2 manuscript (`GeneKin_HorticultureResearch_v2.md`/`.docx`: Abstract 197 words, Main 5,304 words, 24-page LibreOffice PDF verified) and `Cover_Letter_HorticultureResearch.md` with the public repository URL (`https://github.com/lixiang117423/GeneKin`).
  - Hardened `.github/workflows/release-desktop.yml` for macOS arm64 (Homebrew `mafft`/`diamond`, official NCBI BLAST+ arm64, native `clang`-compiled `FastTree.c`, official `iqtree-2.3.6-macOS` binary) and Windows x64, plus tag-triggered automatic GitHub Release publishing.
- **Magpie-Style Live AI Model Discovery & `models.dev` Catalog Integration (`ai/catalog.py`, `ai/client.py`, `ai/providers.py`, `SettingsModal.tsx`)**:
  - Added local-cached `models.dev/api.json` (24h TTL) catalog enrichment, multi-endpoint `/v1/models` + `/models` probing, Google AI Studio native `/v1beta/models` pairing (`x-goog-api-key` + `pageToken`), Anthropic `has_more`/`last_id` pagination, dual-auth fallback, non-chat model filtering (`embed`/`tts`/`whisper`/`image`/`video`), separated `id`/`name` display, `Magpie Local Gateway` (`127.0.0.1:3425/v1`) preset, and fixed stale preset default lock-in in `SettingsModal.tsx` (rebuilt `GeneKin_0.7.0_aarch64.dmg`).
- **Object-Level Editable Vector PowerPoint (`.pptx`) Export (`exports/svg_to_pptx.py`, `exports/pptx_exporter.py`, `api/app.py`, `i18n.ts`)**:
  - Built zero-dependency pure-Python Matplotlib SVG → OOXML DrawingML compiler (`svg_to_pptx.py`) that compiles every `<path>`, `<rect>`, `<line>`, `<use>` marker, and rotated `<text>` into native editable PowerPoint `<p:sp>` (`<a:custGeom>`) shapes and live `<p:sp txBox="1">` text boxes (Arial + `思源黑体 VF` + italic Times New Roman) wrapped in an ungroupable `<p:grpSp>` canvas—enabling biologists unfamiliar with Adobe Illustrator to edit every bar, Circos ribbon, and gene label directly inside PowerPoint/WPS.
  - Upgraded all single-figure (`?fmt=pptx`), pan-genome (`?fmt=pptx`), and full-deck (`/exports/figures-pptx`) endpoints to native vector PPTX (e.g., tomato `SlWRKY` Circos slide: `1,220` editable vector shapes + `107` live text boxes + `0` raster images, `134.5 KB` in `714.9 ms`, 15.6× smaller and 39% faster than raster PNG slides; verified via `pytest`, LibreOffice headless Impress PDF export, and visual audit).
- ***Horticulture Research* CLI Gold-Standard Concordance Benchmark, M7 NG86 Fix, Zero-Overlap Circos Redesign & v2 Submission Package (`m7_selection.py`, `extra_renderers.py`, `scripts/run_hr_cli_concordance.py`, `scripts/refresh_hr_m7_and_cli.py`, `scripts/build_hr_deliverables_v2.py`)**:
  - Fixed Nei–Gojobori (1986) stop-adjacent per-site denominator (`syn_mut / non_stop`, `nsyn_mut / non_stop`) in `backend/src/genekin/modules/m7_selection.py` (passed 21/21 `pytest tests/backend`), reducing pooled M7 vs. `PAML 4.10.10 yn00` NG86 `Ks` MAE 4.3× (`0.0937 -> 0.0216`) and `Ka/Ks` MAE 5.9× (`0.0433 -> 0.0073`, `r = 0.99911`, 99.6% selection-regime agreement across 247 pairs in 4 clades).
  - Executed 3 standalone CLI concordance benchmarks: (i) `pyhmmer 0.12.3` vs. `HMMER 3.4 hmmsearch --cut_ga` across 6 whole proteomes (521/521 identical hits, `Jaccard = 1.0000`, bit-score `r >= 0.99998`); (ii) M7 vs. `PAML 4.10.10 yn00` (`NG86` & `YN00`, same alignment & independent `MAFFT`); (iii) Tomato `SlWRKY` 5-tool native CLI pipeline (`32.29 ± 3.22 s`, 223 subprocess calls, ~180 LOC glue, 1,097 temp files) vs. GeneKin full M1–M8 (`10.43 ± 1.43 s`, 3.10× faster end-to-end, 29.91× faster `Ka/Ks`).
  - Redesigned embedded Circos typography & PAVA radial label balancing in `backend/src/genekin/plotting/extra_renderers.py` (`0` bbox overlaps on `Fig3a`, `Fig4a`, `Fig4b`), composed new `FigS1_CLI_Concordance` via VectorCraft CLI (7/7 figures passed 4/4 programmatic QA + 100% visual QA), and produced `v2` deliverables (`GeneKin_HorticultureResearch_v2.md`/`.docx` [Abstract 193 words, Main 5,066 words, 23-page LibreOffice PDF verified], `GeneKin_HR_Supplementary_Tables_S1_S9.xlsx` [15 sheets], and dual-hash-archived `GeneKin_HR_Benchmark_Report_v2.html` [`check_html_report.py OK`]).
- ***Horticulture Research* Full Benchmark Suite, 6 VectorCraft Figures & Submission Package (`journal.md`, `scripts/run_hr_benchmark*.py`, `scripts/build_hr_*.{py,R}`, `scripts/compose_hr_figures_vc.py`, `manuscript/`)**:
  - Executed 18 replicated full-genome runs across 4 Ensembl Plants release-60 genomes (*S. lycopersicum* SL3.0, *P. persica* NCBIv2, *A. thaliana* TAIR10, *O. sativa* IRGSP-1.0) × WRKY/NAC (8.08–21.95 s end-to-end), controlled G1/G2/G5/G6 guardrail ablations, 10-accession *A. thaliana* `PRJEB73474` pan-genome benchmark (60.52 s), 32-query grounded AI & 20-payload privacy audit, and delivery export benchmarks.
  - Composed 6 publication-grade multi-panel figures strictly via VectorCraft CLI (`Fig1`–`Fig6`, 178 mm, Arial, 600 DPI PNG, 4/4 programmatic QA + multi-round visual QA), generated styled `GeneKin_HR_Supplementary_Tables_S1_S8.xlsx`, Crossref-verified 38-entry `references.bib`, drafted full *Horticulture Research* Research Article (Abstract 196 words, Main Text 4,271 words) in Markdown + LibreOffice-verified Word `.docx`, Cover Letter, Mock Peer Review audit, and dual-hash-archived Apple HIG HTML benchmark report (`check_html_report.py OK`).
- **Persistent Global AI Settings & 15+ Multi-Provider Support (`ai/providers.py`, `ai/client.py`, `storage/sqlite_store.py`, `SettingsModal.tsx`)**:
  - Added SQLite-backed persistent global AI settings (`app_settings` table with `0600` file permissions on POSIX, excluded from all project exports & RO-Crate manifests) via `GET /settings/ai/providers`, `GET /settings/ai`, `PUT /settings/ai`, `POST /settings/ai/models` (automatic live model discovery across OpenAI-compatible `/models`, Anthropic `/v1/models`, Gemini `/v1beta/models`, and Ollama `/api/tags` with searchable default-model dropdown), and `POST /settings/ai/test` ("Test Connection"). Configure an API key once and reuse it automatically across all projects and app restarts; each provider remembers its own key/model/endpoint independently with masked UI display (`sk-a...1234`).
  - Expanded built-in AI provider catalog to 15 providers across 4 categories (China: DeepSeek, 通义千问 Qwen/DashScope, 智谱 GLM, 月之暗面 Kimi/Moonshot, 字节豆包 Volcengine Ark, 硅基流动 SiliconFlow, MiniMax; Global: OpenAI, Anthropic Claude, Google Gemini, OpenRouter, Groq, xAI Grok; Local: Ollama / LM Studio; Custom Relay), with native routing for `openai_compatible`, `anthropic` (`/v1/messages`), and `gemini` (`:generateContent`) protocols plus `<think>`/fence-tolerant JSON parsing.
- **Grounded Analysis Q&A Engine & Multi-Turn Chat Copilot (`ai/qa_engine.py`, `AiCopilotPanel.tsx`)**:
  - Added `POST /projects/{id}/ai/chat` backed by a deterministic cross-module table query engine (`M1`–`M9` + `V2_pangenome` + all cached TSV tables) with strict raw-sequence privacy guardrails.
  - Directly answers natural-language questions over real analysis results (e.g., `"本次分析一共鉴定到多少个WRKY"`, chromosome counts, gene-specific profiles like `AtWRKY1`, longest/shortest proteins, duplication modes, Ka/Ks positive selection/saturation, promoter cis-elements, and plot tweaks) in both `live_llm` mode (using saved AI settings automatically) and zero-hallucination `local_grounded_qa` mode when offline, with inline evidence citations and formatted chat bubbles.
- **TBtools-Style Intraspecific Synteny Atlas (`modules/m6_synteny.py`, `plotting/extra_renderers.py`)**:
  - Computed real per-1 Mb chromosomal gene density in `m6_synteny.py` (`gene_density` in `synteny_plot_data.json`) and redesigned `render_synteny_figure()` into publication-grade **TBtools Advanced Circos** (clockwise chromosome ideogram arcs, inner Mb scale ticks, YlOrRd gene-density heatmap ring, PAVA collision-free radial gene labels with leader lines, and layered gray background + amber TD + crimson red WGD/Segmental cubic/quadratic Bézier synteny ribbons) plus one-click switching to **TBtools Dual-Row Linear Synteny** (`extra.synteny_style = "tbtools_linear"`).
- **Native PowerPoint (`.pptx`) Figure & Full-Deck Export (`exports/pptx_exporter.py`)**:
  - Built zero-dependency pure-Python OOXML 16:9 `.pptx` exporter following academic PPT typography (`Arial` Latin + `思源黑体 VF` CJK + italic `Times New Roman` for species names).
  - Enabled `?fmt=pptx` on every individual figure export (`fig1_composite`, `fig_m3_properties`, `fig2_phylo`, `fig3_circos`, `fig5_kaks`, `fig6_promoter_expr`, and `v2_pangenome_atlas`) and added `POST /projects/{id}/exports/figures-pptx` to package a complete multi-slide presentation deck (cover + KPI cards + all completed figures).
- **Multi-Format Manuscript Draft Export Including Word `.docx` (`exports/manuscript_exporter.py`)**:
  - Added `POST /projects/{id}/manuscript/export` supporting **Microsoft Word (`.docx`)**, **Markdown (`.md`)**, **LaTeX (`.tex`)**, **Print-Ready HTML (`.html`)**, and **BibTeX (`.bib`)**.
  - Pure-Python OOXML `.docx` output includes styled multi-subsection Materials & Methods and Results, an academic three-line quantitative summary table, true italic *species* and journal names (`Times New Roman`), Arial + `思源黑体 VF` fonts, optional embedded high-res publication figures, and formatted references.
- **Non-*Arabidopsis* Blind Full-Genome Stress Test & Multi-Genome Hardening (`dag_runner.py`, `m2_identify.py`, `m6_synteny.py`, `extra_renderers.py`)**:
  - Validated end-to-end on unseen full-genome **Rice (*Oryza sativa* Japonica IRGSP-1.0, Ensembl Plants r60: 42,582 proteins, 78 MB GFF3, 48 MB CDS, 12 chromosomes)** with unseen **NAC (`PF02365`)** HMM (`97` confirmed `OsNAC1`–`OsNAC97`, `6,778` splice isoforms deduplicated, `152` homolog pairs, WGD anchor median `Ks = 0.7347`).
  - Fixed universal M1 isoform deduplication (GFF3 `transcript/protein -> gene` mapping + FASTA `gene:`/`locus_tag=` parsing + `.N`/`-01`/`-T1` suffixes) and M2 GFF3 locus indexing (`gene` + `mRNA`/`transcript` + RefSeq `CDS protein_id`), resolving Ensembl/RAP-DB (`Os01t...` vs `Os01g...`) and RefSeq (`XP_...`) compatibility.
  - Upgraded M6 to read true physical chromosome lengths from GFF3 `##sequence-region`/genes with p98 gene-density scaling, added 12+ chromosome two-line TBtools Linear headers, 45° rotated X ticks for >6 chromosomes, and clean `N/A` missing-module formatting in Word/PPTX.
- **Verification**: Passed 21/21 `pytest` (including `test_v07_features.py` 8/8 & `test_bundled_runtime.py` 3/3), `tsc --noEmit && vite build`, `cargo check`, LibreOffice `.pptx`/`.docx` PDF conversion + 5/5 Arabidopsis & 4/4 12-chromosome Rice visual QA audits, live interactive browser E2E QA (0 console errors / 0 failed requests), clean-PATH bundled runtime check (`version: 0.7.0`, 0 Mach-O host leaks), and macOS release bundle build (`GeneKin.app` 345.55 MiB, `GeneKin_0.7.0_aarch64.dmg` 125.07 MiB; MD5 `879c030a2431b704734dbdb50c16eead`, SHA-256 `fad432a6efe141729ca84e56e22a8edfe8bc736c39f839b5dce6cc15bb1ab388`).

## [0.6.0] - 2026-12-20

### Added
- **Self-Contained Zero-Config Desktop Bundle (`scripts/prepare_bundle.py`, `lib.rs`, `tool_detector.py`, `tauri.conf.json`)**:
  - Embedded relocatable standalone Python 3.12 (`python-build-standalone`) with full backend dependencies (`pyhmmer 0.12.3`, `Biopython`, `FastAPI`, `Matplotlib`, `OpenPyXL`), core bioinformatics executables (`MAFFT v7.526`, `NCBI BLAST+ 2.17.0+` [`makeblastdb`, `blastp`, `tblastn`, `rpsblast`], `DIAMOND 2.2.8`, `FastTree 2.1.11`, `IQ-TREE 3.1.4`), built-in *A. thaliana* TAIR10 WRKY demo dataset + 27-genome manifest, and `THIRD_PARTY_LICENSES/NOTICE.md` + `BUNDLE_MANIFEST.json` directly into `GeneKin.app` / `GeneKin_0.6.0_aarch64.dmg`.
  - Automated macOS Mach-O dynamic library relocation (`install_name_tool` + ad-hoc `codesign`) and zero host-path leak auditing (0 `/opt/homebrew` or `/Users/` leaks verified).
  - Upgraded Rust Tauri v2 sidecar (`lib.rs`) to auto-discover bundled Python inside `resource_dir()`, inject `GENEKIN_BUNDLED_BIN`, `GENEKIN_EXAMPLES_DIR`, `PYTHONNOUSERSITE=1`, log backend output to `~/.genekin/logs/backend.log`, and hide console windows on Windows (`CREATE_NO_WINDOW`).
  - Added Windows x64 official binary staging support in `scripts/prepare_bundle.py` and dual-platform GitHub Actions release workflow (`.github/workflows/release-desktop.yml`).
- **Complete Per-Module Workbench Architecture, Figures, Tables & Manuscript Overhaul**:
  - Redesigned desktop navigation (`App.tsx`, `ExtraFigurePanel.tsx`, `StepDataTable.tsx`) so the left sidebar uniquely drives the main workspace: clicking any module `M1`–`M9` renders that module's own metrics, guardrails, live high-res publication figure preview (with lightbox zoom and PDF/SVG/PNG export), and searchable paginated full data table (`GET /projects/{id}/steps/{step_id}/table`).
  - Added dedicated M2–M3 (`render_properties_figure`) and M4 (`render_phylo_figure`) publication renderers alongside `fig1_composite`, `fig3_circos`, `fig5_kaks`, and `fig6_promoter_expr`, plus `GET /projects/{id}/plots/{figure_id}/preview`, Okabe-Ito `Group IV` color fix (`#CC79A7`), and visual QA fixes across all 6 figures.
  - Replaced raw `http://127.0.0.1:18421` header input with a clean `"内置引擎就绪"` / `"Built-in Engine Ready"` status pill (tucking remote server & underlying engine/license modal behind the popover), removed redundant top tabs, added workspace deletion (`DELETE /projects/{id}`) with duplicate-demo prevention, and made Pan-Genome (`PAN`) dynamically driven by single- vs. multi-genome project inputs (`pangenome_dir` asset).
  - Upgraded `manuscript_draft.py` to full multi-subsection journal-grade Materials & Methods (`2.1`–`2.5/+`) and Results (`3.1`–`3.6/+`) with live software versions, 7 verified BibTeX entries, one-click Copy buttons, and `.md` export.
  - Added full Chinese/English (`中文 / EN`) bilingual UI toggle (`i18n.ts`) and replaced the application icon with the new Apple HIG emerald helix-tree emblem across macOS (`icon.icns`), Windows (`icon.ico`), PNG assets, and in-app brand header.
  - **Verification**: Passed 13/13 `pytest`, `tsc --noEmit && vite build`, `cargo check`, 6/6 visual figure QA audit, live interactive browser end-to-end QA across M1–M9 / Export & Manuscript / EN–ZH toggle / Workspace delete, clean-PATH (`env -i PATH=/usr/bin:/bin`) bundled runtime verification, and dual-hash verified install to `/Applications/GeneKin.app` (339.47 MiB) / `GeneKin_0.6.0_aarch64.dmg` (122.85 MiB; MD5 `8e089cb019efce74863ec43d4415a4bf`, SHA-256 `f9aa73fff4dec7b8505d1cc80e9c8fafcd1c9fe681ffd4ae3a74b8696460fb52`).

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
