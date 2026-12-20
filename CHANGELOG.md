# Changelog

All notable changes to **GeneKin** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
