# GeneKin 系统架构与实施蓝图（v1.0 MVP）

> 更新时间：2026-12-20 11:22 CST  
> 适用范围：Milestone 0 – Milestone 2（单基因组 9 步一键闭环 + 软件内交互出图 + AI 深度解读），同时预留 V2（泛基因组 / 单倍型 / 3D 结构 / 远程 HPC）扩展接口。

---

## 1. 总体系统架构

GeneKin 采用 **三层解耦 + 单一跨平台栈** 架构：

```mermaid
flowchart LR
    UI["桌面壳 & Web UI<br/>Tauri v2 (Rust) + React 19 + TS"]
    API["FastAPI 控制面<br/>REST + WebSocket + SQLite"]
    DAG["异步 DAG 执行引擎<br/>断点续跑 / 缓存 / 7道护栏"]
    BIO["生信引擎层<br/>绿区内存库 + 黄区独立子进程"]
    PLOT["统一绘图层<br/>PlotSpec JSON -> 前端交互 / 后端真矢量"]
    AI["AI 科研引擎<br/>OpenAI-Compatible + Grounded Context + Tool Calling"]
    MCP["外部 MCP Server<br/>确定性工具暴露给 AI Agent"]
    DB["Database Hub<br/>Pfam-A / CDD / JASPAR 按需拉取"]

    UI <-->|"HTTP / WS (本机或远程Linux)"| API
    API --> DAG
    DAG --> BIO
    BIO --> DB
    DAG --> PLOT
    DAG --> AI
    API --> PLOT
    API --> AI
    MCP --> API
```

### 1.1 关键工程决策

1. **桌面单机 + 实验室 Linux Web 同构**：前端打包为静态资源，桌面版由 Tauri WebView 加载并自动托管本机 FastAPI；切换到实验室 Linux 服务器时，仅修改后端 Endpoint（`http(s)://<host>:<port>`）即可把重型计算卸载到服务器。
2. **单一 Python 运行时**：开发态用 `uv` + 本机隔离工具链；发布态用单一精简 `Pixi` 运行时启动 FastAPI，Rust 侧负责进程拉起、健康检查、端口探测与窗口关闭时的进程树清理。
3. **本机已实测可用开发工具链（2026-12-20）**：
   - 前端与外壳：`node v26.13.1`、`npm 11.20.0`、`rustc/cargo 1.99.0`
   - Python 与包管理：`Python 3.13.2`、`uv 0.12.5`
   - 本机已有生信二进制：`mafft`、`iqtree3`、`FastTree`、`diamond`、`blastp`、`rpsblast`、`hmmsearch`、`gffread`
   - 缺省补齐项：`trimAl`（MVP 内置纯 Python 质量/空位修剪作为零依赖默认项，检测到 `trimal` 时自动切换）与 `pixi`（打包阶段启用）。

---

## 2. 四大核心数据契约（Milestone 0 率先冻结）

### 2.1 Workspace & Project Schema（SQLite + 项目目录）

每个分析项目在磁盘上以独立自包含目录存放，元数据由 SQLite 记录，保证可迁移、可断点续跑、可追溯：

```text
<project_dir>/
├── project.json               # 项目配置、物种名、家族名、目标 Pfam/种子、输入文件 SHA-256
├── inputs/                    # 输入文件只读软链或引用清单（不复制大基因组）
├── cache/
│   ├── M1_clean/              # 清洗后最长转录本蛋白、CDS、规范化 GFF3、假基因分流池
│   ├── M2_identify/           # pyhmmer/DIAMOND/CDD 原始与确权表、全局 ID 映射表 id_map.tsv
│   ├── M3_properties/         # 理化性质表、亚细胞定位表
│   ├── M4_phylogeny/          # MSA、修剪后 MSA、Newick 树、模型日志
│   ├── M5_structure/          # Motif/Domain/GeneStructure 统一坐标 JSON
│   ├── M6_synteny/            # 染色体密度、种内/种间共线性、五类复制分类表
│   ├── M7_selection/          # 密码子回译对齐、Ka/Ks 表、锚定对 Ks 分布
│   ├── M8_promoter/           # 上游 2 kb 顺式元件命中与四大类统计
│   └── M9_expression/         # 表达矩阵聚类、旁系表达四分类表
├── plots/                     # 各图 PlotSpec JSON + 导出的矢量 PDF/SVG/PNG
├── ai/                        # AI 解读缓存、对话记录与引用溯源
└── exports/                   # 一键打包产物（HTML 报告、Excel 三线表、RO-Crate、.seqbench）
```

### 2.2 DAG Pipeline 与 7 道质控护栏契约

每个模块注册为一个标准 `StepSpec`：
- `step_id`（`M1`–`M9`）、`depends_on`、`params_schema`（Pydantic 模型）
- `cache_key` = `SHA256(上游输出哈希 + 本步参数 + 工具版本号 + 数据库版本号)`
- 状态流转：`pending` → `running` → `needs_review`（触发护栏待人工确认，可选自动放行）→ `completed` / `failed` / `skipped`

**7 道自动化质控护栏**：
1. **G1 清洗与去冗余**：截断 FASTA ID 空格后缀；可选过滤未挂载短 Scaffold；提取单基因最长/canonical 转录本根除 `Ks = 0` 假峰；分离含内部终止密码子序列进入「备查池」。
2. **G2 双重确权拦截**：`pyhmmer (--cut_ga)` 与 `DIAMOND/BLASTP` 取并集 → `rpsblast+/rpsbproc` 检查 `CDD Specific hit` 与最小覆盖度；拦截残缺片段并在前端高亮供一键复核。
3. **G3 全局 ID 一致性锚点**：M2 产出唯一权威 `id_map.tsv`（`raw_transcript_id` ↔ `raw_gene_id` ↔ `renamed_id`），下游 M3–M9 与全部绘图强制查表对齐，彻底杜绝树/结构域/GFF 错位。
4. **G4 建树参数与规模自愈**：自动检测 `IQ-TREE` 分区 `-mem` 冲突并剥离冲突参数；超过内存/序列数阈值（如 >500 条）自动建议或切换 `FastTree 2`。
5. **G5 共线性 Ks 纯化**：WGD `Ks` 峰值拟合强制仅取共线性锚定基因对（剔除 TD/PD 近端噪声），自动标记 `Ks > 2.0` 饱和失真对。
6. **G6 启动子假阳性抑制**：上游 2 kb 自动掩蔽简单重复/TE 低复杂度区，按目标基因组实际 GC 含量校准背景，默认显著性收紧至 `p <= 1e-5`（支持 FDR）。
7. **G7 全链路 RO-Crate 溯源**：每次运行固化输入双哈希（MD5 + SHA-256）、软件 `--version`、数据库发布日期与完整参数。

### 2.3 统一声明式绘图协议（`PlotSpec JSON`）

为保证“屏幕所见即导出所得”，后端各模块产出**数据层 JSON**，软件维护一份**样式与布局层 `PlotSpec JSON`**：
- `figure_type`：`composite_tree_domain` | `phylo_tree` | `circos_synteny` | `linear_synteny` | `kaks_dist` | `promoter_expr`
- `canvas`：`width_mm`（预设单栏 `85 mm` / 双栏 `175 mm` / 自定义）、`height_mm`、`dpi`（600）
- `typography`：英文字体 `Arial`、学名 `Times New Roman Italic`、中文字体 `Source Han Sans SC VF`、各级字号（pt）
- `palette`：内置 `Nature` / `Cell` / `Okabe-Ito` / 自定义亚家族色板（Control 固定 `#999999`）
- `tracks` & `interactions`：各轨道开关、宽比、分支旋转节点集合、折叠亚家族、自展值显示阈值、图例位置

**渲染分工**：
- **前端画布（React + SVG/Canvas）**：读取同一份 `PlotSpec` + 数据 JSON，提供毫秒级交互微调（点击节点旋转/重定根、改配色、改字号、拖轨道宽比、框选高亮基因）。
- **后端出版级导出引擎（Python Matplotlib / Marsilea / pyCirclize / pyGenomeViz / SVG-to-PDF）**：读取最终修改后的 `PlotSpec JSON`，严格按毫米尺寸与嵌入字体渲染真矢量 `PDF`、`SVG` 和 `600 DPI PNG`，并执行尺寸/字号/边界裁剪自动校验。

### 2.4 AI 零幻觉引擎契约（`AIGroundedContext` + Tool Calling）

**Provider 接入（Phase 1 首选）**：
- 标准 **OpenAI-Compatible Chat Completions & Tool Calling Client**，预设主流服务商模板（DeepSeek、通义千问 Qwen、OpenAI、硅基流动、以及兼容 `/v1` 的本地 Ollama / 自定义中转），配置项极简：`Base URL`、`API Key`（本机 Keychain/加密存储）、`Model Name`。
- **隐私开关（默认开启）**：Strict Summary Mode —— 仅向 LLM 发送脱敏后的结构化统计摘要 JSON、基因重命名编号与质控指标，**绝不发送原始基因组/蛋白/启动子序列**。

**Grounded Context 组装器**：
- 每个模块运行结束后生成轻量 `<step>_summary.json`（<8 KB），包含精确计数、分布分位数、Top/Outlier 基因明细表、统计检验值与质控警告清单。
- AI Prompt 强制约束：① 只能引用 `context` 中出现的数字与基因 ID；② 每条核心结论附带引用锚点 `[ref:M7.positive_selection]`，前端渲染为可点击芯片，点击直接定位到对应数据表行或高亮图上基因；③ 明确区分“计算预测”与“实验证实”，自动附带合理湿实验验证建议（如优先推荐做 RT-qPCR、亚细胞定位或互作实验的候选基因）。

**内置确定性 AI Tools（自然语言控图 & 筛选）**：
- `query_genes(filters)`：按亚家族、复制类型、Ka/Ks 区间、特定顺式元件、表达四分类组合筛选基因。
- `update_plot_spec(figure_id, patch)`：修改配色、字体字号、栏宽、隐藏低支持率标签、开关轨道、旋转节点并立即刷新前端画布。
- `export_figure(figure_id, format, preset)`：按期刊规范直接导出 PDF/SVG/PNG。
- `generate_manuscript_section(section, language)`：基于全链路 `summary.json` + `RO-Crate` 生成中/英文 *Methods* 或 *Results* 草稿。

---

## 3. MVP（9 大模块）输入输出与工具映射表

| 模块 | 输入 | 绿区 / 黄区引擎 | 核心数据与图表产物 |
| :--- | :--- | :--- | :--- |
| **M1 清洗体检** | `Genome.fa`, `GFF3` | 纯 Python 高速解析器（可选 `gffread`） | 清洗后 `.pep`/`.cds`/`.gff3`、假基因池、体检报告 |
| **M2 鉴定确权** | 清洗蛋白、Pfam ID/种子 | `pyhmmer`（绿）+ `DIAMOND`（黄）+ `rpsblast+`（绿） | 权威 `id_map.tsv`、结构域确权表、残缺拦截表 |
| **M3 理化定位** | 家族蛋白 FASTA | `Biopython ProtParam`（绿）+ 轻量本地定位器 | 三线理化表（MW/pI/GRAVY 等）、亚细胞分布图 |
| **M4 系统发育** | 目标+参考家族蛋白 | `MAFFT`（绿）+ Python/`trimAl`（黄）+ `IQ-TREE`/`FastTree`（黄） | 修剪后比对、Newick 树、环形/矩形进化树图 |
| **M5 多维结构** | 树、结构域、基序、GFF3 | 本地开源基序扫描 / BYOB MEME + `Marsilea` 导出 | **五合一核心联动主图**（树+亚家族+基序+结构域+基因结构） |
| **M6 染色体共线性** | 全基因组蛋白与 GFF3 | `DIAMOND`（黄）+ `MCScanX`/`WGDI`（绿）+ `pyCirclize`/`pyGenomeViz` | 染色体定位密度图、种内 Circos 图、跨物种共线性、五类复制比例 |
| **M7 选择压力** | 同源基因对 CDS/蛋白 | 纯 Python 密码子回译 + `WGDI -ks`（绿）/ `PAML`（黄） | `Ka/Ks` 统计表、山脊/箱线图、锚定对 `Ks` 峰值图 |
| **M8 启动子调控** | 基因组 + GFF3 | 上游 2 kb 提取（TE/GC 校准）+ `JASPAR 2026`/`New PLACE` | 顺式元件热图与四大类分组统计图 |
| **M9 表达演化** | 可选 TPM 矩阵 | `scipy`/`pandas` 聚类 + 旁系表达四分类算法 | 表达聚类热图、旁系保留四分类散点图 |

---

## 4. 软件界面信息架构（Apple HIG 克制美学）

采用**三栏自适应工作台**（浅色 `#F5F5F7/#FFFFFF`、深色 `#000000/#1C1C1E` 自动适配，单一语义强调色 `#0066CC`）：

1. **左栏（导航与流水线状态，可折叠）**：
   - 顶部：新建向导 / 示范项目 / Database Hub / 设置（API 与远程服务器配置）。
   - 中部：M1–M9 纵向步骤列表（带状态灯、耗时、护栏徽标；点击任一步骤切换中央视图）。
2. **中栏（主工作区）**：
   - **一键启动台**：拖拽上传区 + Pfam/种子选择 + 体检卡片 +「一键全自动运行」主按钮。
   - **模块结果区**：顶部分段切换「交互画布 | 数据三线表 | 质控与运行日志」；画布上方提供精简修图工具栏（色板、栏宽、字号、旋转、导出 PDF/SVG/PNG）。
3. **右栏（AI 科研副驾，可折叠抽屉）**：
   - 标签 1「**智能解读**」：当前模块自动生成的结构化科研解读卡片（带可点击数据锚点 + 候选基因 Top 榜 + 局限性提示）。
   - 标签 2「**对话控图 & 写作**」：自然语言聊天框，支持改图、复合条件筛基因、一键生成中英文 *Results* / *Methods* 段落。

---

## 5. 分阶段开发与验收里程碑

### Milestone 0：工程地基与契约冻结（第 1–2 周）
- 初始化 `apps/desktop`（Tauri v2 + React 19 + Vite + Tailwind）与 `backend`（FastAPI + SQLite + Pydantic v2 + `uv`）。
- 落地 Tauri Sidecar 托管 FastAPI 生命周期、WebSocket 实时日志推送与后端本地/远程切换。
- 编写四大核心契约 Schema 与内置公开金标准数据集（拟南芥 TAIR10 *WRKY* 72 基因小样本子集）。
- **验收标准**：桌面端一键启动并连通后端，跑通模拟 DAG 断点续跑与健康检查测试。

### Milestone 1：单基因组 9 步流水线 + 7 道护栏 + 内置交互出图（第 3–6 周）
- **波次 1A（M1–M5 最小可出主图闭环）**：Database Hub（Pfam-A/CDD 拉取）、M1 清洗、M2 鉴定确权重命名、M3 理化、M4 建树、M5 五合一核心主图（前端实时修图 + 后端真矢量 PDF/SVG 导出）。
- **波次 1B（M6–M9 演化与功能闭环）**：染色体定位、共线性与五类复制、纯 Python 密码子回译与 `Ka/Ks`/`Ks` 锚定峰、启动子四大类扫描、表达热图与旁系四分类。
- **验收标准**：用拟南芥 *WRKY* 全流程一键零报错跑通，产出全部 6 张矢量图与三线 Excel 表，通过自动化回归测试（基因数、结构域边界、无 `Ks = 0` 伪影、矢量字体嵌入）。

### Milestone 2：AI 深度融合、MCP 与一键报告（第 7–9 周）
- 落地 OpenAI-Compatible Provider 适配层（预设 DeepSeek/Qwen/OpenAI/硅基流动/自定义 `/v1`）+ 隐私脱敏网关。
- 完成 M1–M9 全部 `AIGroundedContext` 摘要器与前端可溯源解读卡片。
- 实现自然语言控图 & 基因筛选 Tool Calling、中英文 *Results* / *Methods* 生成器、Apple HIG 离线 HTML 总结报告与本地 MCP Server。
- **验收标准**：断网隐私模式下验证零原始序列外发；联网 API 下验证单图解读锚点 100% 命中源数据、自然语言改色/改栏宽实时生效并准确导出 PDF。

### Milestone 3：打包发布与 V2 扩展预留（第 10 周起）
- GitHub Actions 自动化构建 macOS DMG 与 Windows 安装包（附 SHA-256 校验与第三方许可清单）。
- 接入远程 Linux / SLURM 任务分发；按统一 `Workspace Schema` 平滑扩展 V2 泛基因组 PAV/SV、群体单倍型/KASP（`geneHapR` 范式）与 Foldseek 3Di 结构系统发育。
