/** GeneKin 桌面端中英文双语字典（默认持久化到 localStorage）。 */

export type UiLang = "zh" | "en";

const STORAGE_KEY = "genekin_ui_lang";

export function loadInitialLang(): UiLang {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === "zh" || saved === "en") return saved;
  } catch {
    // 忽略隐私模式或禁用存储异常
  }
  return "zh";
}

export function saveUiLang(lang: UiLang): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    // 忽略隐私模式或禁用存储异常
  }
}

export const STEP_DESC_EN: Record<string, string> = {
  M1: "FASTA sanitization, canonical longest-isoform deduplication, and internal stop codon screening.",
  M2: "In-memory pyhmmer (--cut_ga) domain confirmation, natural chromosomal ordering rename, and authoritative ID map.",
  M3: "Protein length, molecular weight (kDa), isoelectric point (pI), instability index, and GRAVY calculation.",
  M4: "MAFFT alignment, gap/entropy trimming, FastTree 2 / IQ-TREE ML phylogeny, midpoint rooting, and subfamily clustering.",
  M5: "5'-to-3' normalized GFF3 exon/CDS/UTR gene structure aligned with Pfam domains and ML phylogeny.",
  M6: "DIAMOND / BLAST+ self-alignment, chromosomal mapping, synteny links, and 5-mode duplication classification.",
  M7: "Protein-guided codon back-translation and Nei-Gojobori JC-corrected Ka/Ks with WGD anchor Ks & saturation filtering.",
  M8: "Low-complexity/SSR masking, species promoter GC% calibration, and 4-category cis-acting element scanning.",
  M9: "Optional TPM/FPKM expression alignment, Yanai Tau tissue specificity, and paralog divergence classification.",
};

const DICT = {
  zh: {
    toggleLeftSidebar: "折叠/展开左侧导航栏",
    toggleRightSidebar: "折叠/展开右侧 AI 解读栏",
    backendUrlTitle: "点击查看内置引擎状态或切换远程计算节点",
    engineBundledReady: "内置引擎就绪",
    engineLocalReady: "本机引擎就绪",
    engineRemoteReady: "远程计算节点",
    engineStarting: "内置引擎启动中...",
    engineOffline: "引擎未连接",
    computeNodeTitle: "计算引擎位置（高级）",
    computeNodeDesc: "默认使用软件内置引擎纯离线运行；处理超大规模基因组时可切换至实验室 Linux 服务器。",
    applyEndpointBtn: "应用连接",
    resetLocalEngineBtn: "恢复内置引擎",
    viewEngineDetailsBtn: "查看底层引擎与开源许可详情",
    closeBtn: "关闭",
    startingBannerTitle: "正在自动启动内置生信引擎，请稍候...",
    startingBannerDesc: "首次打开桌面版约需 2–4 秒初始化内置 Python 与分析工具，无需任何手动配置。",
    runAllBtn: "一键运行流水线",
    runningBtn: "流水线运行中...",
    workspaceTitle: "项目工作区",
    customBtn: "+ 新建",
    demoBtn: "WRKY 示例",
    deleteProjectTitle: "从工作区移除该项目",
    confirmDeleteBtn: "确认移除",
    cancelBtn: "取消",
    inputScopeLabel: "分析数据规模",
    singleGenomeMode: "单基因组",
    multiGenomeMode: "多基因组 / 泛基因组",
    pangenomeDirPlaceholder: "多品系基因组目录（含多个 .fna 或 .faa，自动启用泛基因组）",
    pickFolderTitle: "选择本地文件夹",
    projectNamePlaceholder: "项目名称",
    speciesPlaceholder: "物种拉丁名",
    familyPlaceholder: "家族名",
    proteinFastaPlaceholder: "参考蛋白 FASTA (必需)",
    gff3Placeholder: "GFF3 注释 (可选)",
    hmmPlaceholder: "Pfam HMM (可选)",
    cdsPlaceholder: "CDS FASTA (M7 可选)",
    promoterPlaceholder: "2kb 启动子 (M8 可选)",
    exprPlaceholder: "TPM 表达矩阵 (M9 可选)",
    pickFileTitle: "打开系统文件选择器",
    createAndLoadBtn: "创建并载入项目",
    emptyProjectsHint: "点击「WRKY 示例」一键体验拟南芥 72 基因完整分析，或点击「+ 新建」导入自己的数据。",
    dagTitle: "分析模块",
    panModuleTitle: "泛基因家族 (PAV/CNV)",
    deliverSidebarBtn: "导出报告与论文初稿",
    singleGenomeBadge: "单基因组",
    multiGenomeBadge: "多基因组",
    enablePangenomeBtn: "追加多基因组目录（开启泛基因组）",
    backendDisconnectedTitle: "尚未连接到 GeneKin 后端引擎",
    backendDisconnectedHint: "请等待内置引擎启动完成，或在顶部状态栏切换远程服务器地址。",
    welcomeTitle: "欢迎使用 GeneKin 一站式基因家族工作台",
    welcomeDesc: "全内置零配置引擎算真相 + 每个模块专属高清出版图与可查数据表 + 零幻觉 AI 科研解读。点击下方按钮加载拟南芥 TAIR10 WRKY 72 基因示范集，立即体验。",
    loadDemoBtn: "加载拟南芥 WRKY 示范项目",
    statusLabel: "状态",
    suggestionPrefix: "建议：",
    wsStreamTitle: "实时运行事件流",
    wsWaiting: "等待流水线运行事件...",
    m1NotRunHint: "点击右上角「一键运行流水线」开始全套基因家族分析。",
    // Figures & Tables per module
    figM3Title: "染色体分布与蛋白理化性质三联图",
    figPhyloTitle: "最大似然系统发育树与亚家族组成图",
    figSyntenyTitle: "种内共线性与基因复制图谱（TBtools 风格）",
    syntenyStyleCircos: "TBtools 圈图 (Circos)",
    syntenyStyleLinear: "TBtools 线性共线性",
    figKaksTitle: "Ka vs. Ks 饱和检验与选择压力分布图",
    figPromoterTitle: "启动子四大类顺式元件与 Top 10 富集基序图",
    m2TableTitle: "M2 确权家族成员明细表",
    m3TableTitle: "M3 家族蛋白理化性质完整表",
    m6TableTitle: "M6 同源基因对与复制模式明细表",
    m7TableTitle: "M7 复制基因对 Ka/Ks 与选择压力明细表",
    m8TableTitle: "M8 上游 2 kb 启动子顺式元件明细表",
    m9TableTitle: "M9 表达谱特异性与旁系分化明细表",
    m9MissingTitle: "当前项目尚未导入 TPM / FPKM 表达矩阵",
    m9MissingDesc: "M9 表达谱与旁系分化分析为可选步骤。你可以现在选择本地表达矩阵文件（TSV/CSV，首列为基因 ID）追加到当前项目，系统将自动执行 M9 计算。",
    attachExprBtn: "选择并导入 TPM 表达矩阵",
    runningM9Btn: "正在计算 M9...",
    zoomFigureBtn: "放大预览",
    figurePreviewLoadingError: "图表预览生成中或源数据尚未就绪，请先运行流水线。",
    tableFilterPlaceholder: "搜索基因或关键词...",
    tableShowAllBtn: "展开全部",
    tablePaginateBtn: "分页显示",
    tablePrevBtn: "上一页",
    tableNextBtn: "下一页",
    // Deliver & Manuscript
    deliverTitle: "一键导出科研交付包",
    deliverDesc: "全部报告、数据表与溯源清单均在本地生成，支持直接审阅、论文附件投稿与可复现归档。",
    downloadHtmlBtn: "下载 Apple HIG 离线 HTML 报告",
    downloadExcelBtn: "下载规范多 Sheet Excel 汇总表",
    downloadPptxDeckBtn: "下载全套可编辑矢量 PPT (.pptx)",
    downloadRoCrateBtn: "下载 RO-Crate v1.1 溯源清单",
    manuscriptTitle: "论文 Materials & Methods / Results 多小节初稿",
    manuscriptDesc: "严格锚定后端全部真实统计值与软件版本（含 2.1–2.5+ 与 3.1–3.6+ 分节）；已在设置中配置 AI Key 时自动启用学术润色。",
    draftLangZh: "中文初稿",
    draftLangEn: "English Draft",
    generateDraftBtn: "一键生成完整初稿",
    generatingBtn: "生成中...",
    copyBtn: "复制",
    copiedBtn: "已复制",
    exportWordBtn: "导出 Word (.docx)",
    exportMdBtn: "Markdown (.md)",
    exportTexBtn: "LaTeX (.tex)",
    exportHtmlDraftBtn: "HTML (.html)",
    exportBibBtn: "BibTeX (.bib)",
    includeFiguresLabel: "附带高清插图",
    // Settings Modal
    settingsBtn: "设置",
    settingsModalTitle: "AI 供应商与全局设置",
    settingsModalDesc: "密钥与偏好设置保存在本机应用数据库中，设置一次后所有项目与重启均自动生效，绝不写入项目导出包。",
    settingsCatChina: "国内主流模型",
    settingsCatGlobal: "国际主流模型",
    settingsCatLocal: "本地模型",
    settingsCatCustom: "自定义接口",
    settingsSavedBadge: "已存密钥",
    settingsActiveBadge: "当前生效",
    settingsApiKeyLabel: "API Key",
    settingsKeyKeepHint: "已安全保存密钥（留空保持不变，输入新值即可替换）",
    settingsClearKeyBtn: "清除密钥",
    settingsBaseUrlLabel: "接口地址 (Base URL)",
    settingsResetUrlBtn: "恢复默认",
    settingsModelLabel: "默认模型",
    settingsFetchModelsBtn: "获取模型列表",
    settingsFetchingModelsBtn: "正在获取...",
    settingsModelSearchPlaceholder: "筛选模型名称...",
    settingsSelectDefaultModel: "从自动获取的可用模型中选择默认模型",
    settingsCustomModelPlaceholder: "或直接手动输入模型 ID",
    settingsModelsLiveBadge: "已实时获取",
    settingsModelsCatalogBadge: "官方目录",
    settingsModelsPresetBadge: "推荐列表",
    settingsProtocolLabel: "通信协议",
    settingsPrivacyLabel: "数据脱敏策略",
    settingsPrivacyStrict: "严格脱敏（仅统计摘要与编号，绝不外发序列）",
    settingsPrivacyMeta: "标准元数据（允许基因功能描述，仍禁发序列）",
    settingsTempLabel: "创造度 (Temperature)",
    settingsTestBtn: "测试连接",
    settingsTestingBtn: "测试中...",
    settingsSaveBtn: "保存并启用",
    settingsSavingBtn: "保存中...",
    settingsSavedToast: "AI 设置已永久保存，后续无需重复填写。",
    // AI Copilot & Q&A
    aiTabChat: "智能问答",
    aiTabBrief: "模块解读",
    aiConfigureBtn: "配置 AI",
    aiLocalModeLabel: "本地事实引擎（可零幻觉回答结果）",
    aiChatPlaceholder: "基于本次分析结果提问，如：一共鉴定到多少个 WRKY？",
    aiSendBtn: "发送",
    aiSendingBtn: "思考中...",
    aiClearChatBtn: "清空对话",
    aiRefreshBriefBtn: "重新解读当前模块",
    aiChatWelcomeTitle: "基于真实分析结果的零幻觉问答",
    aiChatWelcomeDesc: "直接提问成员数量、染色体分布、任意基因理化/外显子特征、复制模式、Ka/Ks 选择压力或启动子顺式元件，AI 会实时调用后端统计表作答。",
    aiLiveBadge: "云端大模型 · 事实锚定",
    aiLocalBadge: "本地结果引擎 · 零幻觉",
    // Engine details modal
    toolsPanelTitle: "底层生信引擎与开源许可证三层隔离状态",
    badgeBundled: "内置免配置",
    badgeSystem: "系统环境",
    toolNotDetected: "未检测到",
    toolReady: "已就绪",
    toolFallback: "内置降级",
    // AI Copilot
    aiTitle: "AI 零幻觉科研解读",
    privacyBadge: "隐私脱敏已开启",
    aiCurrentScopeLabel: "当前解读范围",
    providerLabel: "OpenAI 兼容服务商",
    providerQwen: "通义千问 (Qwen)",
    providerSiliconflow: "硅基流动",
    providerOllama: "本地 Ollama (/v1)",
    modelPlaceholder: "模型名称",
    apiKeyPlaceholder: "API Key（留空自动启用本地确定性解读）",
    aiQuestionPlaceholder: "针对当前模块提问，或输入改图指令...",
    interpretBtn: "解读",
    interpretingBtn: "解读中...",
    aiSummaryTitle: "核心结论",
    aiFindingsTitle: "关键发现（锚定源数据）",
    aiCandidatesTitle: "优先关注候选基因",
    aiLimitationsTitle: "方法学边界与局限",
    aiEmptyHint: "运行流水线后，AI 将严格基于后端真实统计 JSON 生成可溯源解读，绝不编造数值或上传原始基因组序列。",
    // CompositeFigureCanvas
    singleColBtn: "单栏 85mm",
    doubleColBtn: "双栏 175mm",
    bootstrapLabel: "支持率≥",
    membersUnit: "个成员",
    proteinLabel: "蛋白",
    domainLabel: "结构域",
    domainUnit: "个",
    exonLabel: "外显子",
    compositeEmptyHint: "请先点击右上角「一键运行流水线」完成计算，五合一交互式多轨图将自动渲染在此处。",
    // ExtraFigurePanel
    extraFigSubtitle: "基于 PlotSpec 毫米尺寸协议渲染真矢量出版图（Arial TrueType 嵌入，点击图片可放大）",
    extraFigEmptyHint: "请先点击右上角「一键运行流水线」生成该模块图表。",
    // PangenomePanel
    panTitle: "泛基因家族 PAV / CNV / Heaps 开放度分析",
    panBenchmarkPrefix: "内置基准：",
    panManifestLabel: "清单",
    panAccessionsUnit: "品系",
    panStagedPrefix: "本机已就绪",
    panStagedSuffix: "份组装",
    panModeAssemblies: "裸 DNA 组装直扫 (tblastn，零 GFF 依赖)",
    panModeProteomes: "多品系蛋白库批量 (pyhmmer + BLASTP)",
    panDirPlaceholder: "包含多品系 .fna 或 .faa 的本地目录路径",
    panPickDirTitle: "选择本地多品系基因组目录",
    panRunBtn: "运行泛基因家族扫描",
    panRunningBtn: "跨品系扫描中...",
    panCoreLabel: "Core 核心",
    panDispensableLabel: "Dispensable 可变",
    panPrivateLabel: "Private 私有",
    panStopLabel: "移码/内部终止候选",
    panHeatmapTitle: "跨品系 PAV / 拷贝数热图",
    panHoverHint: "悬浮色块查看品系拷贝数与移码风险",
    panInternalStopTag: " (含内部终止/疑似假基因)",
    panAccessionsShort: "份品系",
  },
  en: {
    toggleLeftSidebar: "Toggle navigation sidebar",
    toggleRightSidebar: "Toggle AI copilot drawer",
    backendUrlTitle: "Click to inspect built-in engine status or switch compute node",
    engineBundledReady: "Built-in Engine Ready",
    engineLocalReady: "Local Engine Ready",
    engineRemoteReady: "Remote Server",
    engineStarting: "Starting Engine...",
    engineOffline: "Engine Offline",
    computeNodeTitle: "Compute Engine Settings (Advanced)",
    computeNodeDesc: "Runs offline via the bundled local engine by default. Switch to a lab Linux/HPC server for massive genomes.",
    applyEndpointBtn: "Connect",
    resetLocalEngineBtn: "Use Built-in Engine",
    viewEngineDetailsBtn: "View Underlying Engines & Licenses",
    closeBtn: "Close",
    startingBannerTitle: "Starting built-in bioinformatics engine...",
    startingBannerDesc: "Cold start takes ~2–4 seconds to initialize the bundled Python runtime and tools. No setup required.",
    runAllBtn: "Run Pipeline",
    runningBtn: "Running...",
    workspaceTitle: "Workspaces",
    customBtn: "+ New",
    demoBtn: "WRKY Demo",
    deleteProjectTitle: "Remove project from workspace list",
    confirmDeleteBtn: "Remove",
    cancelBtn: "Cancel",
    inputScopeLabel: "Genome Scope",
    singleGenomeMode: "Single Genome",
    multiGenomeMode: "Multi-Genome / Pan-Genome",
    pangenomeDirPlaceholder: "Multi-accession genome folder (.fna/.faa — auto-enables pan-genome)",
    pickFolderTitle: "Choose local folder",
    projectNamePlaceholder: "Project name",
    speciesPlaceholder: "Species Latin name",
    familyPlaceholder: "Gene family",
    proteinFastaPlaceholder: "Reference protein FASTA (required)",
    gff3Placeholder: "GFF3 annotation (optional)",
    hmmPlaceholder: "Pfam HMM profile (optional)",
    cdsPlaceholder: "CDS FASTA (optional for M7)",
    promoterPlaceholder: "2 kb promoters (optional for M8)",
    exprPlaceholder: "TPM expression matrix (optional for M9)",
    pickFileTitle: "Choose local file",
    createAndLoadBtn: "Create & Load Project",
    emptyProjectsHint: "Click 'WRKY Demo' to explore the 72-gene Arabidopsis benchmark, or click '+ New' to import your own dataset.",
    dagTitle: "Analysis Modules",
    panModuleTitle: "Pan-Genome (PAV/CNV)",
    deliverSidebarBtn: "Export & Manuscript",
    singleGenomeBadge: "Single Genome",
    multiGenomeBadge: "Multi-Genome",
    enablePangenomeBtn: "Add Multi-Genome Folder (Enable Pan-Genome)",
    backendDisconnectedTitle: "Not connected to GeneKin backend",
    backendDisconnectedHint: "Wait for the bundled engine to finish starting, or configure a remote endpoint in the top bar.",
    welcomeTitle: "Welcome to GeneKin — Gene Family Workbench",
    welcomeDesc: "Zero-config bundled bioinformatics engines + dedicated publication figures & searchable tables for every module + grounded AI interpretation. Load the public Arabidopsis TAIR10 WRKY (72 genes) benchmark to try it now.",
    loadDemoBtn: "Load Arabidopsis WRKY Demo Project",
    statusLabel: "status",
    suggestionPrefix: "Action: ",
    wsStreamTitle: "Live Pipeline Event Stream",
    wsWaiting: "Waiting for pipeline events...",
    m1NotRunHint: "Click 'Run Pipeline' in the top bar to execute the full gene family analysis.",
    // Figures & Tables per module
    figM3Title: "Chromosomal Counts & Protein Physicochemical Profile",
    figPhyloTitle: "Maximum-Likelihood Phylogeny & Subfamily Composition",
    figSyntenyTitle: "Intraspecific Synteny & Gene Duplication Atlas (TBtools Style)",
    syntenyStyleCircos: "TBtools Circos",
    syntenyStyleLinear: "TBtools Linear",
    figKaksTitle: "Ka vs. Ks Saturation Check & Selection Pressure Distribution",
    figPromoterTitle: "Promoter Cis-Element Categories & Top 10 Enriched Motifs",
    m2TableTitle: "M2 Confirmed Family Members Table",
    m3TableTitle: "M3 Full Protein Physicochemical Properties Table",
    m6TableTitle: "M6 Homologous Pairs & Duplication Modes Table",
    m7TableTitle: "M7 Paralog Ka/Ks & Selection Pressure Table",
    m8TableTitle: "M8 Upstream 2 kb Promoter Cis-Elements Table",
    m9TableTitle: "M9 Expression Specificity & Paralog Divergence Table",
    m9MissingTitle: "No TPM / FPKM Expression Matrix Attached",
    m9MissingDesc: "M9 expression profiling is optional. You can attach a local TPM/FPKM table (TSV/CSV, gene IDs in column 1) to this project right now to compute Yanai Tau and paralog divergence.",
    attachExprBtn: "Import TPM Expression Matrix",
    runningM9Btn: "Running M9...",
    zoomFigureBtn: "Zoom",
    figurePreviewLoadingError: "Figure preview is not ready yet; please run the pipeline first.",
    tableFilterPlaceholder: "Filter genes or terms...",
    tableShowAllBtn: "Show All",
    tablePaginateBtn: "Paginate",
    tablePrevBtn: "Prev",
    tableNextBtn: "Next",
    // Deliver & Manuscript
    deliverTitle: "One-Click Research Delivery Bundle",
    deliverDesc: "All reports, multi-sheet workbooks, and provenance manifests are generated locally for review and journal submission.",
    downloadHtmlBtn: "Download Apple HIG Offline HTML Report",
    downloadExcelBtn: "Download Multi-Sheet Excel Workbook",
    downloadPptxDeckBtn: "Download Editable Vector PPT (.pptx)",
    downloadRoCrateBtn: "Download RO-Crate v1.1 Provenance",
    manuscriptTitle: "Multi-Subsection Materials & Methods / Results Draft",
    manuscriptDesc: "Strictly anchored to verified backend metrics and live tool versions (Sections 2.1–2.5+ & 3.1–3.6+); automatically polishes via your saved AI key when configured.",
    draftLangZh: "Chinese Draft (中文)",
    draftLangEn: "English Draft",
    generateDraftBtn: "Generate Full Draft",
    generatingBtn: "Generating...",
    copyBtn: "Copy",
    copiedBtn: "Copied",
    exportWordBtn: "Export Word (.docx)",
    exportMdBtn: "Markdown (.md)",
    exportTexBtn: "LaTeX (.tex)",
    exportHtmlDraftBtn: "HTML (.html)",
    exportBibBtn: "BibTeX (.bib)",
    includeFiguresLabel: "Include Figures",
    // Settings Modal
    settingsBtn: "Settings",
    settingsModalTitle: "AI Providers & Global Settings",
    settingsModalDesc: "API keys and preferences are stored locally in ~/.genekin/genekin.sqlite3 once—reused across all projects and restarts, never exported.",
    settingsCatChina: "China Providers",
    settingsCatGlobal: "Global Providers",
    settingsCatLocal: "Local Models",
    settingsCatCustom: "Custom Relay",
    settingsSavedBadge: "Key Saved",
    settingsActiveBadge: "Active",
    settingsApiKeyLabel: "API Key",
    settingsKeyKeepHint: "Key saved locally (leave blank to keep existing key, or enter a new one)",
    settingsClearKeyBtn: "Clear Key",
    settingsBaseUrlLabel: "API Base URL",
    settingsResetUrlBtn: "Reset Default",
    settingsModelLabel: "Default Model",
    settingsFetchModelsBtn: "Fetch Models",
    settingsFetchingModelsBtn: "Fetching...",
    settingsModelSearchPlaceholder: "Filter fetched models...",
    settingsSelectDefaultModel: "Choose default model from fetched list",
    settingsCustomModelPlaceholder: "Or enter a custom model ID directly",
    settingsModelsLiveBadge: "Live API",
    settingsModelsCatalogBadge: "Catalog",
    settingsModelsPresetBadge: "Presets",
    settingsProtocolLabel: "API Protocol",
    settingsPrivacyLabel: "Privacy Policy",
    settingsPrivacyStrict: "Strict Summary (stats & IDs only; raw sequences blocked)",
    settingsPrivacyMeta: "Standard Metadata (gene descriptions allowed; sequences still blocked)",
    settingsTempLabel: "Temperature",
    settingsTestBtn: "Test Connection",
    settingsTestingBtn: "Testing...",
    settingsSaveBtn: "Save & Activate",
    settingsSavingBtn: "Saving...",
    settingsSavedToast: "AI settings saved permanently—no need to re-enter next time.",
    // AI Copilot & Q&A
    aiTabChat: "Q&A Chat",
    aiTabBrief: "Module Brief",
    aiConfigureBtn: "AI Settings",
    aiLocalModeLabel: "Local Grounded Engine (Zero-Hallucination)",
    aiChatPlaceholder: "Ask about your analysis results, e.g. How many WRKY genes?",
    aiSendBtn: "Ask",
    aiSendingBtn: "Thinking...",
    aiClearChatBtn: "Clear",
    aiRefreshBriefBtn: "Refresh Module Brief",
    aiChatWelcomeTitle: "Grounded Q&A Over Your Analysis Results",
    aiChatWelcomeDesc: "Ask about member counts, chromosomal distribution, specific genes, duplication modes, Ka/Ks selection, or promoter motifs—backed directly by verified tables.",
    aiLiveBadge: "Live LLM · Grounded",
    aiLocalBadge: "Local Engine · Grounded",
    // Engine details modal
    toolsPanelTitle: "Underlying Bioinformatics Engines & 3-Tier License Isolation",
    badgeBundled: "Bundled",
    badgeSystem: "System",
    toolNotDetected: "Not detected",
    toolReady: "Ready",
    toolFallback: "Built-in Fallback",
    // AI Copilot
    aiTitle: "Grounded AI Interpretation",
    privacyBadge: "Privacy Masking On",
    aiCurrentScopeLabel: "Active scope",
    providerLabel: "OpenAI-Compatible Provider",
    providerQwen: "Qwen (DashScope)",
    providerSiliconflow: "SiliconFlow",
    providerOllama: "Local Ollama (/v1)",
    modelPlaceholder: "Model name",
    apiKeyPlaceholder: "API Key (leave blank for offline deterministic mode)",
    aiQuestionPlaceholder: "Ask about this module or request a plot tweak...",
    interpretBtn: "Interpret",
    interpretingBtn: "Analyzing...",
    aiSummaryTitle: "Key Takeaway",
    aiFindingsTitle: "Grounded Findings (Source-Anchored)",
    aiCandidatesTitle: "Priority Candidate Genes",
    aiLimitationsTitle: "Methodological Boundaries & Limitations",
    aiEmptyHint: "After running the pipeline, AI generates traceable interpretations strictly from structured statistical JSON—never inventing numbers or uploading raw sequences.",
    // CompositeFigureCanvas
    singleColBtn: "Single 85mm",
    doubleColBtn: "Double 175mm",
    bootstrapLabel: "Bootstrap ≥",
    membersUnit: "members",
    proteinLabel: "Protein",
    domainLabel: "Domains",
    domainUnit: "",
    exonLabel: "Exons",
    compositeEmptyHint: "Click 'Run Pipeline' above to compute M2/M4/M5 and render the interactive multi-track composite figure here.",
    // ExtraFigurePanel
    extraFigSubtitle: "True-vector publication figure rendered from PlotSpec millimeter layout (Arial TrueType embedded; click image to zoom)",
    extraFigEmptyHint: "Click 'Run Pipeline' above to generate this module's figure.",
    // PangenomePanel
    panTitle: "Pan-Genome Gene Family PAV / CNV / Heaps Openness",
    panBenchmarkPrefix: "Built-in Benchmark: ",
    panManifestLabel: "Manifest",
    panAccessionsUnit: "accessions",
    panStagedPrefix: "Staged locally:",
    panStagedSuffix: "assemblies",
    panModeAssemblies: "Raw DNA Assemblies (tblastn, zero GFF3 needed)",
    panModeProteomes: "Multi-Accession Proteomes (pyhmmer + BLASTP)",
    panDirPlaceholder: "Local directory containing multi-accession .fna or .faa files",
    panPickDirTitle: "Select local multi-accession genome folder",
    panRunBtn: "Run Pan-Genome Scan",
    panRunningBtn: "Scanning accessions...",
    panCoreLabel: "Core",
    panDispensableLabel: "Dispensable",
    panPrivateLabel: "Private",
    panStopLabel: "Frameshift / Internal Stop",
    panHeatmapTitle: "Cross-Accession PAV / Copy-Number Matrix",
    panHoverHint: "Hover a cell to inspect copy number and internal-stop risk",
    panInternalStopTag: " (internal stop / putative pseudogene)",
    panAccessionsShort: "accessions",
  },
} as const;

export type I18nDict = (typeof DICT)[UiLang];

export function getDict(lang: UiLang): I18nDict {
  return DICT[lang];
}

/** 将后端持久化在 SQLite 中的护栏报告实时本地化为英文（保留中文原样），兼容已有历史项目。 */
export function localizeGuardrail(
  g: {
    guardrail_id: string;
    title: string;
    level: string;
    summary: string;
    metrics?: Record<string, unknown>;
    actionable_hint?: string | null;
  },
  lang: UiLang
): { title: string; summary: string; actionable_hint: string | null } {
  if (lang === "zh") {
    return { title: g.title, summary: g.summary, actionable_hint: g.actionable_hint ?? null };
  }
  const m = (g.metrics ?? {}) as Record<string, unknown>;
  const num = (k: string, fb = 0): number => {
    const v = m[k];
    return typeof v === "number" && Number.isFinite(v) ? v : fb;
  };
  const str = (k: string, fb = ""): string => (m[k] !== undefined && m[k] !== null ? String(m[k]) : fb);

  switch (g.guardrail_id) {
    case "G1": {
      if (m.input_sequences === 0) {
        return {
          title: "FASTA Sanitization & Isoform Deduplication",
          summary: "No protein FASTA input detected; only workspace initialization checks completed.",
          actionable_hint: "Drop a protein FASTA file in the input panel or load the built-in Arabidopsis WRKY demo.",
        };
      }
      const raw = num("raw_sequences");
      const can = num("canonical_sequences");
      const dedup = num("isoforms_deduplicated");
      const stops = num("internal_stop_quarantined");
      return {
        title: "FASTA Sanitization & Canonical Isoform Deduplication",
        summary: `Processed ${raw} input proteins: retained ${can} canonical longest-isoform sequences, deduplicated ${dedup} redundant splice isoforms, and quarantined ${stops} sequences with internal stop codons.`,
        actionable_hint:
          stops > 0
            ? "Putative pseudogenes or internal-stop sequences were quarantined automatically without affecting phylogeny."
            : "All sequences passed sanitization and isoform deduplication, preventing spurious Ks = 0 duplication spikes.",
      };
    }
    case "G2": {
      const rawHits = num("raw_hmm_hits");
      const confirmed = num("confirmed_count");
      const multi = num("multi_domain_count");
      const quar = num("quarantined_count");
      const mode = str("threshold_mode", "cut_ga");
      return {
        title: "pyhmmer Domain Integrity Confirmation",
        summary: `Detected ${rawHits} HMM hits under ${mode}: confirmed ${confirmed} full-length members (${multi} multi-domain) passing domain coverage filtering and quarantined ${quar} truncated fragments.`,
        actionable_hint:
          quar > 0
            ? `${quar} partial-domain fragments were moved to quarantine_fragments.tsv for optional manual review.`
            : "All confirmed hits carry intact domain boundaries and are ready for multiple sequence alignment and phylogeny.",
      };
    }
    case "G3": {
      if ("aligned_leaves" in m || "matched_gene_structures" in m) {
        const leaves = num("aligned_leaves");
        const matched = num("matched_gene_structures");
        const minEx = num("min_exons");
        const maxEx = num("max_exons");
        return {
          title: "Multi-Track Composite ID Alignment Audit",
          summary: `All ${leaves} phylogenetic tree leaves aligned cleanly with Pfam domains; ${matched}/${leaves} members matched GFF3 exon/CDS gene models (${minEx}–${maxEx} exons).`,
          actionable_hint:
            matched === leaves
              ? "Tree leaves, conserved domains, and exon–intron tracks are 100% synchronized via id_map.tsv."
              : "Some members lack GFF3 gene coordinates; verify sequence ID consistency between FASTA and GFF3.",
        };
      }
      const pfx = str("prefix", "Gene");
      const cdist = (m.chrom_distribution ?? {}) as Record<string, number>;
      const total = Object.values(cdist).reduce((a, b) => a + (typeof b === "number" ? b : 0), 0);
      return {
        title: "Global ID Consistency Anchor & Chromosomal Ordering",
        summary: `Ordered and renamed confirmed members chronologically along chromosomes (${pfx}1–${pfx}${total || "N"}) and generated authoritative id_map.tsv.`,
        actionable_hint: "All downstream M3–M9 modules and multi-track figures index strictly through id_map.tsv to prevent leaf/domain mismatch.",
      };
    }
    case "G4": {
      const rawCols = num("raw_columns");
      const trimCols = num("trimmed_columns");
      const seqCnt = num("sequence_count");
      const eng = str("tree_engine", "FastTree 2");
      const sup = num("high_support_nodes_pct");
      return {
        title: "MSA Trimming & ML Phylogeny Quality Control",
        summary: `MAFFT alignment (${rawCols} columns) trimmed to ${trimCols} conserved sites; inferred a ${seqCnt}-leaf ML tree via ${eng} (${sup}% internal nodes with support >= 70%).`,
        actionable_hint: "Tree is midpoint-rooted and grouped into subfamilies for downstream composite visualization.",
      };
    }
    case "G5-pre": {
      const pairs = (m.pair_type_counts ?? {}) as Record<string, number>;
      const modes = (m.member_mode_counts ?? {}) as Record<string, number>;
      const totalPairs = Object.values(pairs).reduce((a, b) => a + (typeof b === "number" ? b : 0), 0);
      const totalMem = Object.values(modes).reduce((a, b) => a + (typeof b === "number" ? b : 0), 0);
      const dom = Object.entries(modes).sort((a, b) => b[1] - a[1])[0];
      return {
        title: "Syntenic Anchor Separation & Duplication Modes",
        summary: `Identified ${totalPairs} high-confidence homologous pairs (WGD/Seg: ${pairs.WGD_Segmental ?? 0}, TD: ${pairs.TD ?? 0}, PD: ${pairs.PD ?? 0}, DSD: ${pairs.DSD ?? 0}); dominant expansion mode is ${dom ? `${dom[0]} (${dom[1]}/${totalMem} members)` : "N/A"}.`,
        actionable_hint: "WGD/Segmental anchors are isolated from dispersed/tandem pairs for accurate downstream Ks dating.",
      };
    }
    case "G5": {
      const evalN = num("evaluated_pairs");
      if (evalN === 0) {
        return {
          title: "Selection Pressure & WGD Ks Dating Guardrail",
          summary: "No CDS FASTA input detected; Ka/Ks selection analysis was skipped.",
          actionable_hint: "Provide a matching CDS FASTA file to run pure-Python codon back-translation and Nei-Gojobori Ka/Ks.",
        };
      }
      const validN = num("valid_non_saturated_pairs");
      const satN = num("saturated_ks_gt_2_pairs");
      const purN = num("purifying_pairs");
      const posN = num("positive_pairs");
      const medW = m.kaks_median ?? "N/A";
      const medKs = m.wgd_anchor_ks_median ?? "N/A";
      return {
        title: "WGD Syntenic Ks Purification & Saturation Gating",
        summary: `Evaluated ${evalN} homologous pairs: flagged ${satN} saturated pairs (Ks > 2.0); among ${validN} unsaturated pairs, ${purN} show purifying selection (Ka/Ks < 1) and ${posN} show positive selection (Ka/Ks > 1; median Ka/Ks = ${medW}, WGD-anchor median Ks = ${medKs}).`,
        actionable_hint:
          satN > 0
            ? "Saturated pairs (Ks > 2.0) were automatically excluded from WGD paleopolyploidy dating to prevent distortion."
            : "All evaluated pairs fall within the unsaturated Ks <= 2.0 regime.",
      };
    }
    case "G6": {
      const scanned = num("promoters_scanned");
      if (scanned === 0) {
        return {
          title: "Promoter Masking & Species GC Background Calibration",
          summary: "No upstream 2 kb promoter FASTA input detected; cis-regulatory scanning was skipped.",
          actionable_hint: "Provide 2,000 bp upstream promoter FASTA (or whole-genome DNA) to run calibrated cis-element analysis.",
        };
      }
      const gc = num("gc_content_pct");
      const masked = num("masked_pct");
      const cats = (m.category_totals ?? {}) as Record<string, number>;
      const totalSites = Object.values(cats).reduce((a, b) => a + (typeof b === "number" ? b : 0), 0);
      return {
        title: "Promoter Repeat Masking & Empirical GC Calibration",
        summary: `Scanned ${scanned} upstream 2 kb promoters (empirical GC = ${gc}%, low-complexity/SSR masked = ${masked}%): detected ${totalSites} core cis-elements (Light: ${cats.Light ?? 0}, Hormone: ${cats.Hormone ?? 0}, Stress: ${cats.Stress ?? 0}, Development: ${cats.Development ?? 0}).`,
        actionable_hint: "Cis-element predictions are sequence-based; validate candidate regulatory hubs with RNA-seq co-expression or ChIP/Y1H.",
      };
    }
    case "G7": {
      if (m.expression_available === false) {
        return {
          title: "RO-Crate Provenance & Optional Expression Matrix Check",
          summary: "No expression matrix uploaded (M9 is optional); upload any TPM/FPKM TSV or CSV to activate expression heatmaps and paralog divergence classification.",
          actionable_hint: "Drop a multi-tissue or stress TPM table (gene ID in column 1, samples in subsequent columns) and re-run M9.",
        };
      }
      const matched = num("matched_genes");
      const samples = num("sample_count");
      const reg = (m.regime_counts ?? {}) as Record<string, number>;
      return {
        title: "Expression Matrix Alignment & Paralog Divergence Complete",
        summary: `Aligned expression profiles for ${matched} family members across ${samples} samples (Balanced: ${reg.Balanced ?? 0}, Dominance: ${reg.Dominance ?? 0}, Specialized: ${reg.Specialized ?? 0}, Diverged: ${reg.Diverged ?? 0}).`,
        actionable_hint: "All provenance checksums and software versions are recorded for RO-Crate v1.1 export.",
      };
    }
    case "G-PAN": {
      const nAcc = num("n_accessions");
      const core = num("core_count");
      const soft = num("soft_core_count");
      const disp = num("dispensable_count");
      const priv = num("private_count");
      const alpha = m.heaps_alpha ?? "N/A";
      const stops = num("internal_stop_alleles");
      return {
        title: "Pan-Genome PAV/CNV & Frameshift/Stop Triage",
        summary: `Scanned ${nAcc} accessions: Core ${core}, Soft-core ${soft}, Dispensable ${disp}, Private ${priv}; Heaps' law openness alpha = ${alpha}; flagged ${stops} candidate internal-stop/pseudogene HSPs.`,
        actionable_hint: "Interpret DNA tblastn internal-stop flags as structural/pseudogene triage candidates requiring RNA-seq confirmation.",
      };
    }
    default:
      return { title: g.title, summary: g.summary, actionable_hint: g.actionable_hint ?? null };
  }
}
