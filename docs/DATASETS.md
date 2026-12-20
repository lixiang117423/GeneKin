# GeneKin 基准测试数据集规范（DATASETS.md）

> 更新时间：2026-12-20 11:34 CST  
> 存储红线：单文件 >100 MB 的全基因组序列与 27 份泛基因组组装文件**严禁纳入 Git 仓库**，统一外置至 `/Users/lixiang/Downloads/GeneKin/`（或超算工作目录）并记录 MD5 + SHA-256 双哈希。

---

## 1. 单基因组金标准测试集（Milestone 0–1B：M1–M9 全链路）

- **物种**：*Arabidopsis thaliana*（Col-0，TAIR10 / Ensembl Plants Araport11）
- **核心基准家族**：**WRKY**（`PF03106`，72 个规范基因）
- **仓库内轻量金标准子集**（已就位，带双哈希）：
  - `examples/atwrky_tair10/AtWRKY_TAIR10_proteins.faa`（72 条蛋白，33 KB）
  - `examples/atwrky_tair10/AtWRKY_TAIR10_genes.gff3`（72 个基因完整模型，235 KB）
  - `examples/atwrky_tair10/PF03106_WRKY.hmm`（Pfam-A 隐马尔可夫模型，29 KB）
  - `examples/atwrky_tair10/CHECKSUMS.tsv`（MD5 + SHA-256 校验记录）
- **M6–M9 完整单基因组扩展数据**（外置路径 `/Users/lixiang/Downloads/GeneKin/arabidopsis_tair10/`）：
  - TAIR10 5 条主染色体 DNA（用于 M8 上游 2 kb 启动子提取、TE 掩蔽与 GC 背景校准）
  - TAIR10 规范 CDS FASTA（用于 M7 纯 Python 蛋白引导密码子回译与 `Ka/Ks` / `Ks` 峰计算）
  - TAIR10 全基因组蛋白与 GFF3（用于 M6 共线性锚定对与五类基因复制模式归类）
  - 配套多组织表达矩阵（可选来自 GEO `GSE226691`：seedlings / 9-leaf rosettes / flowers / pollen，用于 M9 聚类热图与旁系同源四分类）

---

## 2. 泛基因组金标准测试集（Phase 2 / V2：泛家族 PAV、SV 与跨种质演化）

- **来源文献**（已本地核验）：
  - Igolkina, A. A., Vorbrugg, S., Rabanal, F. A., Liu, H.-J., Ashkenazy, H., Kornienko, A. E., ..., Weigel, D., & Nordborg, M. (2025). *A comparison of 27 Arabidopsis thaliana genomes and the path toward an unbiased characterization of genetic polymorphism*. **Nature Genetics**. DOI: `10.1038/s41588-025-02293-0`
  - 本地文献路径：`/Users/lixiang/Work/03_literature/01_pdfs/拟南芥泛基因组-A_comparison_of_27_Arabidopsis_thaliana_genomes_and_the_path_toward_an_unbiased_characterization_of_genetic_polymorphism.pdf`
- **官方公开数据入口**：
  - **27 份组装基因组 & 原始长短读长**：ENA BioProject `PRJEB73474`（Study `ERP158243`）
  - **配套多组织转录组（RNA-seq，苗期/9叶莲座/花/花粉）**：GEO `GSE226691`
  - **配套甲基化组（BS-seq）**：GEO `GSE43857`
  - **配套 ChIP-seq / sRNA-seq**：GEO `GSE226682` / `GSE224571`
  - **官方浏览器与泛基因组资源门户**：`https://1001genomes.org/`
  - **分析脚本与泛基因组工具归档**：
    - `https://github.com/Gregor-Mendel-Institute/1001Gplus_paper`（Zenodo DOI: `10.5281/zenodo.15790915`）
    - `https://github.com/iganna/pannagram`（v1.1 Zenodo DOI: `10.5281/zenodo.15791785`）
- **推荐外置存放目录**：
  - 本机轻量抽样或完整包：`/Users/lixiang/Downloads/GeneKin/arabidopsis_pangenome_27/`
  - 重型 27 基因组全量比对与泛家族建库：优先在实验室超算/Linux 端执行，本机留存轻量汇总与子集回归测试。
- **V2 泛基因组验收目标（以 27 份拟南芥 WRKY / NLR 家族为标杆）**：
  1. 27 份基因组全量 `pyhmmer` 批量鉴定 + 核心（Core）/ 可变（Dispensable）/ 私有（Private）PAV 矩阵与 Heaps 开放度拟合；
  2. 结合 27 基因组结构变异（TE 插入 / DEL / INS / INV）定位导致拷贝数变异或移码突变的候选成员；
  3. 跨品系同源对 `Ka/Ks` 演化速率对比与多组织（`GSE226691`）表达分化解读。
