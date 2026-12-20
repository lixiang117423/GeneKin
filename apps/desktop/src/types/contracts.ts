/** 与后端 Pydantic 四大契约 1:1 对应的 TypeScript 类型定义。 */

export type StepId = "M1" | "M2" | "M3" | "M4" | "M5" | "M6" | "M7" | "M8" | "M9";

export type StepStatus =
  | "pending"
  | "running"
  | "needs_review"
  | "completed"
  | "failed"
  | "skipped";

export interface StepSpec {
  step_id: StepId;
  title: string;
  title_en: string;
  description: string;
  depends_on: StepId[];
  guardrails: string[];
  optional: boolean;
}

export interface GuardrailReport {
  guardrail_id: string;
  title: string;
  level: "pass" | "warn" | "block";
  summary: string;
  metrics: Record<string, unknown>;
  actionable_hint: string;
}

export interface StepRunRecord {
  step_id: StepId;
  status: StepStatus;
  cache_key: string;
  duration_sec: number | null;
  artifacts: string[];
  summary: Record<string, unknown>;
  guardrails: GuardrailReport[];
  error_message: string | null;
}

export interface DAGRunStatus {
  project_id: string;
  overall_status: StepStatus;
  steps: StepRunRecord[];
}

export interface ProjectSummary {
  project_id: string;
  name: string;
  species_name: string;
  family_name: string;
  mode: "plant" | "animal" | "microbial";
  completed_steps: number;
  total_steps: number;
  updated_at: string;
}

export interface ProjectMetadata {
  project_id: string;
  name: string;
  species_name: string;
  family_name: string;
  pfam_ids: string[];
  mode: "plant" | "animal" | "microbial";
  workspace_dir: string;
  assets: Array<{ role: string; path: string }>;
  created_at: string;
  updated_at: string;
}

export interface ToolInfo {
  tool_id: string;
  display_name: string;
  license_zone: "green" | "yellow" | "red_byob";
  spdx_license: string;
  invocation_mode: string;
  available: boolean;
  executable: string | null;
  version: string | null;
  fallback_note: string;
  source?: "bundled" | "system" | "missing";
}

export type PlotExportFormat = "pdf" | "svg" | "png" | "pptx";
export type ManuscriptExportFormat = "docx" | "md" | "tex" | "html" | "bib";
export type ProviderProtocol = "openai_compatible" | "anthropic" | "gemini";

export interface PlotSpec {
  figure_id: string;
  figure_type: string;
  title: string;
  palette_name: string;
  group_colors: Record<string, string>;
  canvas: {
    preset: string;
    width_mm: number;
    height_mm: number;
    dpi: number;
    background: string;
  };
  typography: {
    latin_font: string;
    italic_font: string;
    cjk_font: string;
    title_pt: number;
    label_pt: number;
    tick_pt: number;
  };
  bootstrap_threshold: number;
  legend_position: string;
  extra?: Record<string, unknown>;
}

export interface EvidenceCitation {
  ref_id: string;
  step_id: string;
  label: string;
  value: unknown;
}

export interface AIProviderConfig {
  provider_name: string;
  protocol?: ProviderProtocol;
  base_url: string;
  model: string;
  api_key: string;
  temperature: number;
  privacy_policy: "strict_summary" | "standard_metadata";
}

export interface AIProviderPreset {
  provider_id: string;
  display_name: string;
  display_name_zh: string;
  category: "china" | "global" | "local" | "custom";
  protocol: ProviderProtocol;
  base_url: string;
  default_model: string;
  recommended_models: string[];
  requires_api_key: boolean;
  key_placeholder: string;
  docs_hint: string;
}

export interface SavedProviderPublicView {
  provider_name: string;
  protocol: ProviderProtocol;
  base_url: string;
  model: string;
  has_api_key: boolean;
  masked_api_key: string;
}

export interface AISettingsPublicView {
  active_provider: string;
  temperature: number;
  privacy_policy: "strict_summary" | "standard_metadata";
  configured: boolean;
  active_model: string;
  active_base_url: string;
  active_protocol: ProviderProtocol;
  providers: Record<string, SavedProviderPublicView>;
  updated_at: string;
}

export interface AISettingsUpdatePayload {
  active_provider?: string;
  temperature?: number;
  privacy_policy?: "strict_summary" | "standard_metadata";
  providers?: Record<
    string,
    {
      protocol?: ProviderProtocol;
      base_url?: string;
      model?: string;
      api_key?: string;
      clear_api_key?: boolean;
    }
  >;
}

export interface AITestConnectionResponse {
  ok: boolean;
  provider_name: string;
  protocol: string;
  model: string;
  latency_ms: number;
  message: string;
  reply_preview: string;
}

export interface AIModelOption {
  id: string;
  name: string;
  release_date?: string;
}

export interface AIModelListResponse {
  ok: boolean;
  provider_name: string;
  protocol: string;
  source: "live_api" | "catalog_sync" | "preset_fallback";
  models: string[];
  model_items?: AIModelOption[];
  default_model: string;
  message: string;
}

export interface AIChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface AIChatResponse {
  answer: string;
  mode: "live_llm" | "local_grounded_qa";
  provider_used: string;
  model_used: string;
  citations: EvidenceCitation[];
  matched_genes: Array<Record<string, unknown>>;
  suggested_questions: string[];
  tool_actions?: Array<Record<string, unknown>>;
  warning?: string | null;
}

export interface CompositeDomainHit {
  hmm_name: string;
  hmm_acc: string;
  env_from: number;
  env_to: number;
  score: number;
  coverage: number;
}

export interface CompositeGeneRow {
  row_index: number;
  renamed_id: string;
  raw_gene_id: string;
  chrom: string;
  group: string;
  protein_length: number;
  domains: CompositeDomainHit[];
  gene_length: number;
  strand: string;
  exon_count: number;
  cds: Array<{ start: number; end: number }>;
  utr: Array<{ start: number; end: number }>;
}

export interface CompositePlotData {
  ready: boolean;
  species_name?: string;
  family_name?: string;
  row_count?: number;
  max_protein_length?: number;
  max_gene_length?: number;
  tree_layout?: {
    leaf_count: number;
    edges: Array<{ x1: number; y1: number; x2: number; y2: number; group: string }>;
    internal_nodes: Array<{ x: number; y: number; support: number; group: string }>;
  };
  rows?: CompositeGeneRow[];
}

export interface AIInterpretResponse {
  scope: string;
  mode: "live_llm" | "offline_deterministic_fallback";
  summary: string;
  key_findings: string[];
  candidate_genes: Array<{ gene_id: string; reason: string }>;
  limitations: string[];
  citations: EvidenceCitation[];
  tool_actions?: Array<Record<string, unknown>>;
}

export interface PipelineEvent {
  event_type: string;
  project_id: string;
  step_id: StepId | null;
  message: string;
  timestamp: string;
}
