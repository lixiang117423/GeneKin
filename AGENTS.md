# GeneKin 项目核心规范（AGENTS.md）

## 1. 项目定位与生态边界

- **产品定位**：**GeneKin** 是本地优先（Local-First）、AI 驱动的一站式一键基因家族分析与出版级出图工作台。
- **核心哲学**：确定性生信引擎算真相 + 软件内交互画布直接出图 + AI 读取真实结构化统计结果做零幻觉解读与论文辅助。
- **与 `SeqBench` 的生态分工**：
  - `SeqBench`：单/多序列微观编辑、精细比对、湿实验（酶切/电泳/引物/加样方案）。
  - `GeneKin`：全基因组 / 泛基因组级基因家族批量鉴定、演化分析、多轨出版复合图与 AI 结果解读。两者通过标准化工作区导出实现上下游联动。

## 2. 技术栈硬性约定

- **单一跨平台栈**：`Tauri v2 (Rust)` + `React 19 + TypeScript + Tailwind CSS` + `Python FastAPI`（本地/远程同构后端）+ `SQLite`。
- **桌面与服务器同构**：前端仅通过 REST + WebSocket 与 FastAPI 通信；桌面版由 Rust Sidecar 托管本机 FastAPI，重计算可一键将后端地址切换至实验室 Linux 工作站 / HPC。
- **运行时与打包红线**：
  - 开发态使用 `uv` 与隔离的本地生信工具链；分发态使用单一精简 `Pixi` 运行时启动 FastAPI，**严禁 PyInstaller 嵌套 Pixi 形成双重 Python 环境**。
  - 严禁在未获确认前安装或升级宿主机系统包。

## 3. 开源与商业化许可证三层隔离红线

1. **绿区（MIT / BSD / Apache-2.0，可直接随包分发或内存调用）**：
   - `pyhmmer`（BSD-3，Cython 内存绑定 HMMER3）、`Biopython`、`NCBI BLAST+ / rpsblast+`、`MAFFT`（BSD）、`MCScanX`（BSD-2）、`WGDI` 核心模块（BSD-2）、自研 Python 密码子回译（替代 ParaAT）、本地 `JASPAR 2026 CORE + New PLACE` 功能词典（替代 PlantCARE）、`Matplotlib / Marsilea / pyCirclize / pyGenomeViz`（MIT）。
2. **黄区（GPL-2.0 / GPL-3.0，仅允许独立子进程 CLI 隔离，严禁内存 import 或静态链接）**：
   - `DIAMOND`、`trimAl`、`IQ-TREE 2/3`、`FastTree 2`、`PAML (codeml/yn00)`、`OrthoFinder`、`DupGen_finder`。发布包须附完整许可证文本与上游源码链接。
3. **红区（严禁打包内置）**：
   - `MEME Suite`（含 `pymemesuite`）、`KaKs_Calculator 3.0`、`PlantCARE`、`WoLF PSORT`、`TargetP 2.0`、`psRNATarget`。确需调用 `MEME` 时仅支持用户自备路径（BYOB）并勾选非商业用途声明。

## 4. 生信与 AI 零幻觉红线

- **7 道自动化质控护栏不可静默跳过**：① FASTA 净化 + 单基因最长/canonical 去冗余（防 `Ks = 0` 假峰）+ 内部终止密码子分流；② `pyhmmer (--cut_ga)` + `DIAMOND` + 本地 `CDD Specific hit` 边界确权；③ ID 全局一致性映射表；④ `IQ-TREE` 分区 `-mem` 冲突自愈与大矩阵提示切 `FastTree 2`；⑤ WGD `Ks` 拟峰仅限共线性锚定对且标示 `Ks > 2.0` 饱和警告；⑥ 启动子扫描 TE 掩蔽 + 物种真实 GC 背景 + 严格显著性阈值；⑦ 全链路 `RO-Crate` 版本与参数溯源。
- **AI 绝对禁令**：严禁让 LLM 凭图猜测数字或编造文献；所有 AI 解读必须基于后端生成的 `AI Grounded Context JSON`，每条关键数值与基因名须可回溯至真实统计表字段；默认开启隐私脱敏模式（仅发送统计摘要与基因编号，不上传原始基因组序列）。

## 5. 仓库目录规划

```text
62_GeneKin/
├── AGENTS.md                  # 项目红线与协作总纲
├── CHANGELOG.md               # 语义化版本变更日志
├── .gitignore                 # 屏蔽大基因组、特征库与构建产物
├── docs/
│   └── ARCHITECTURE.md        # 系统架构、核心契约与分阶段实施蓝图
├── apps/
│   └── desktop/               # Tauri v2 (Rust) + React 19 + TypeScript 前端
├── backend/                   # Python FastAPI + DAG 调度 + 9 大生信模块 + 绘图 + AI + MCP
├── examples/                  # 公开金标准测试集（如拟南芥 TAIR10 WRKY 72 基因）
├── scripts/                   # 打包、验证与基准脚本
└── tests/                     # 后端单测、金标准端到端回归测试与前端组件测试
```

## 6. 质量与验收标准

- 每个分析模块必须同时交付：确定性引擎代码 + 结构化 JSON/TSV 产物 + 对应 `PlotSpec` + 对应 `AIGroundedContext` 摘要器 + 真实数据自动化回归测试。
- 每次迭代须通过静态检查（`py_compile` / `pytest` / `tsc --noEmit` / `vitest` / `cargo check`）并在内置金标准数据集上实跑验收。
