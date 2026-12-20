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
}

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
}

export interface EvidenceCitation {
  ref_id: string;
  step_id: string;
  label: string;
  value: unknown;
}

export interface AIProviderConfig {
  provider_name: string;
  base_url: string;
  model: string;
  api_key: string;
  temperature: number;
  privacy_policy: "strict_summary" | "standard_metadata";
}

export interface AIInterpretResponse {
  scope: string;
  mode: "live_llm" | "offline_deterministic_fallback";
  summary: string;
  key_findings: string[];
  candidate_genes: Array<{ gene_id: string; reason: string }>;
  limitations: string[];
  citations: EvidenceCitation[];
}

export interface PipelineEvent {
  event_type: string;
  project_id: string;
  step_id: StepId | null;
  message: string;
  timestamp: string;
}
