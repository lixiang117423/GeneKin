# Public Input Data Provenance (*Arabidopsis thaliana* TAIR10 WRKY Family)

- **Retrieved**: 2026-12-18 11:58 UTC
- **Species / Assembly**: *Arabidopsis thaliana* (`TAIR10`, Ensembl Plants Release 60)
- **License / Status**: 100% Public Reference Genome Data (zero unpublished laboratory data)
- **Proteome Source**: `https://ftp.ensemblgenomes.ebi.ac.uk/pub/plants/release-60/fasta/arabidopsis_thaliana/pep/Arabidopsis_thaliana.TAIR10.pep.all.fa.gz`
- **GFF3 Source**: `https://ftp.ensemblgenomes.ebi.ac.uk/pub/plants/release-60/gff3/arabidopsis_thaliana/Arabidopsis_thaliana.TAIR10.60.gff3.gz`
- **HMM Profiles**: Pfam `PF03106.21` (`WRKY`, CC0-1.0) & `PF00931.30` (`NB-ARC`, CC0-1.0)
- **Selection Rule**: Genome-wide `hmmsearch` (`PF03106_WRKY.hmm`, E-value ≤ 1e-5) on the TAIR10 proteome, retaining the longest canonical protein isoform per unique locus (`72` genes, including the 5 historical mutant aliases `ZAP1/AtWRKY1`, `TTR1/AtWRKY16`, `TTG2/AtWRKY44`, `RRS1/AtWRKY52`, and `ABO3/AtWRKY63`)

## File Integrity (Dual MD5 + SHA-256)

| File | Records / Lines | MD5 | SHA-256 |
| :--- | ---: | :--- | :--- |
| `AtWRKY_TAIR10_proteins.faa` | 72 proteins | `1b125c5b29a39b06f19f969e5a9977da` | `cee04b34d58f2d6613b9a88308fa878e14df9e96445f4af014993eacd0752eda` |
| `AtWRKY_TAIR10_genes.gff3` | 1679 GFF3 lines | `c3f29f1857a5d8548d14b868dff95253` | `a7fb61bed1e86e8dd76e91d2636bdc7c0025928474e373cdf6341af8e00d1ec7` |
