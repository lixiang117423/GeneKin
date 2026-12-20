# GeneKin

**Local-first, guardrail-enforced desktop and remote-HPC workbench for reproducible single- and pan-genome gene family analysis.**

GeneKin unifies deterministic plant gene family characterization (`M1`–`M9` plus annotation-free pan-genome PAV/CNV profiling), publication-grade vector rendering (including TBtools-style Circos plots and object-level editable vector PowerPoint `.pptx` decks), RO-Crate v1.1 provenance packaging, and zero-hallucination grounded AI interpretation in a single cross-platform application (`Tauri v2` + `React 19` + `Python FastAPI` + `SQLite`).

---

## Key Capabilities

- **Seven Automated Quality-Control Guardrails (`G1`–`G7`)**:
  - `G1`: Universal FASTA sanitization, GFF3/FASTA canonical longest-isoform deduplication (eliminating splice-isoform *K*s = 0 artifacts), and internal stop-codon quarantine.
  - `G2`: In-memory `pyhmmer` profile HMM search (`--cut_ga`) + ≥ 50% domain HMM coverage filtering.
  - `G3`: Authoritative global ID mapping (`id_map.tsv`) linking raw transcript, parent locus, and chromosomally ordered gene IDs.
  - `G4`: Phylogenetic memory self-healing and FastTree 2 / IQ-TREE engine routing.
  - `G5`: Syntenic WGD-anchor isolation for paleopolyploidy *K*s peak dating + explicit *K*s > 2.0 saturation flagging (Nei–Gojobori 1986 with stop-codon denominator correction).
  - `G6`: Promoter low-complexity/microsatellite masking + species-empirical GC% calibration against open PLACE/JASPAR plant cis-element dictionaries.
  - `G7`: Full-chain RO-Crate v1.1 provenance manifests with MD5 + SHA-256 dual checksums and exact tool versions.
- **Annotation-Free Pan-Genome Engine**: DNA-level `tblastn` exon clustering across raw multi-accession assemblies with PAV/CNV matrices, Core/Soft-core/Dispensable/Private tiers, and permutation-based Heaps' law modeling.
- **One-Click Publication Delivery**: Vector PDF/SVG, 600 DPI PNG, TBtools-style Circos, **object-level editable native-vector PowerPoint (`.pptx`)**, Word (`.docx`), offline Apple HIG HTML reports, and RO-Crate bundles.
- **Zero-Hallucination Grounded AI Copilot**: Queries structured summary tables only (`AIGroundedContext`), with deterministic local Q&A and strict raw-sequence privacy blocking.
- **Three-Tier Open-Source License Isolation**:
  - **Green zone (MIT/BSD/Apache-2.0/Public Domain)**: `pyhmmer`, Biopython, `MAFFT`, `NCBI BLAST+`, Matplotlib, pure-Python codon back-translation & *K*a/*K*s.
  - **Yellow zone (GPL CLI subprocesses only)**: `DIAMOND`, `FastTree 2`, `IQ-TREE 2/3`.
  - **Red zone (excluded)**: `MEME Suite`, `KaKs_Calculator 3.0`, `PlantCARE`.

---

## Repository Layout

```text
GeneKin/
├── apps/desktop/              # Tauri v2 (Rust) + React 19 + TypeScript desktop UI
├── backend/                   # Python FastAPI backend, DAG engine, M1–M9, pan-genome engine, exporters & AI
├── examples/
│   ├── atwrky_tair10/         # Built-in Arabidopsis thaliana TAIR10 WRKY gold-standard dataset (72 genes)
│   └── at_pangenome_27/       # ENA PRJEB73474 27-accession pan-genome manifest
├── result/benchmark/tables/   # Complete structured benchmark source tables (Tables S1–S9 inputs)
├── scripts/                   # Desktop bundler, benchmark suites & CLI concordance verification scripts
├── tests/backend/             # Pytest unit, integration & bundled-runtime regression tests
└── docs/                      # Architecture specification & dataset provenance
```

---

## Quick Start (Development)

### 1. Backend (Python 3.12 + `uv`)

```bash
cd backend
uv sync --group dev
uv run pytest ../tests/backend
uv run uvicorn genekin.api.app:app --host 127.0.0.1 --port 18421
```

### 2. Desktop Frontend (Node 22 + Rust + Tauri v2)

```bash
cd apps/desktop
npm ci
npm run dev          # Frontend dev server
# or build native desktop app:
npm run tauri build
```

### 3. Self-Contained Desktop Installers (macOS arm64 & Windows x64)

Automated builds run via GitHub Actions (`.github/workflows/release-desktop.yml`) using `scripts/prepare_bundle.py`, which packages a relocatable Python 3.12 runtime, backend dependencies, core bioinformatics binaries, example datasets, and third-party license notices.

Pre-built installers (`.dmg` for macOS arm64, `.exe`/`.msi` for Windows x64) with SHA-256 and MD5 checksums are published under **GitHub Actions Artifacts / Releases**.

---

## Reproducing Published Benchmarks

All benchmark source tables underlying the *Horticulture Research* study (`Tables S1–S9`) are included in [`result/benchmark/tables/`](result/benchmark/tables/):

- **Reference genomes** (Ensembl Plants release 60): *Arabidopsis thaliana* (TAIR10), *Solanum lycopersicum* (SL3.0), *Prunus persica* (NCBIv2), and *Oryza sativa* Japonica (IRGSP-1.0) — exact file sizes and MD5/SHA-256 checksums in `result/benchmark/tables/01_dataset_provenance.tsv`.
- **Pan-genome assemblies**: 10 geographically diverse *A. thaliana* PacBio assemblies from ENA BioProject `PRJEB73474` (manifest in `examples/at_pangenome_27/manifest_27_accessions.tsv`).
- **Verification scripts**:
  - `scripts/run_hr_benchmark.py` (single-genome M1–M8 timing & G1/G2/G5/G6 ablations)
  - `scripts/run_hr_benchmark_part2.py` (pan-genome profiling, grounded AI privacy/factuality & delivery exports)
  - `scripts/run_hr_cli_concordance.py` (`pyhmmer` vs. `HMMER 3.4`, M7 vs. `PAML 4.10.10 yn00`, and 5-tool native CLI pipeline)

---

## License

Released under the [MIT License](LICENSE). See `LICENSE` and `THIRD_PARTY_LICENSES/NOTICE.md` (inside desktop bundles) for third-party tool license notices.
