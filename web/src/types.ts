// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Shared API payload types for the local Video-T-Research server. */

export type JobStatus =
  | "queued"
  | "running"
  | "paused"
  | "cancelling"
  | "cancelled"
  | "failed"
  | "done";

export type ProfileName = "auto" | "lite" | "standard" | "pro" | "max";
export type SlotName = "stt" | "vision" | "reasoning" | "embedding";

export interface JobArtifacts {
  video: boolean;
  script: boolean;
  report: boolean;
  transcript: boolean;
  metadata: boolean;
  frames: boolean;
}

export interface Job {
  job_id: string;
  created_at: string;
  updated_at: string;
  source_name: string;
  source_path: string | null;
  source_url: string | null;
  sha256: string | null;
  size_bytes: number;
  duration: number | null;
  profile: string;
  stage: string;
  status: JobStatus;
  progress: number;
  message: string;
  error: string | null;
  error_hint: string | null;
  warnings: string[];
  cancel_requested: boolean;
  started_at: string | null;
  finished_at: string | null;
  artifacts: JobArtifacts;
}

export interface JobList {
  jobs: Job[];
}

export interface ProgressEvent {
  id: number;
  created_at?: string;
  stage: string;
  fraction: number;
  message: string;
  eta_seconds?: number | null;
  detail?: Record<string, unknown>;
}

export interface Health {
  status: string;
  name: string;
  version: string;
  offline: boolean;
  profile: string;
  data_dir: string;
  fake_providers: boolean;
}

export interface Hardware {
  system: string;
  machine: string;
  cpu_cores: number;
  ram_gb: number;
  gpu_names: string[];
  vram_gb: number | null;
  unified_memory_gb: number | null;
  apple_silicon: boolean;
  recommended_profile: string;
  effective_profile: string;
  reason: string;
  warnings: string[];
  profiles: string[];
}

export interface SlotInfo {
  provider: string;
  model: string | null;
  resolved_provider?: string;
  resolved_model?: string;
  error?: string;
}

export interface ProviderDefaults {
  stt: string;
  vision: string;
  reasoning: string;
  embedding: string;
}

export interface ProviderInfo {
  name: string;
  label: string;
  kind: string;
  base_url: string | null;
  docs_url: string;
  requires_key: boolean | null;
  key_configured: boolean | null;
  supports_multi_image: boolean;
  supports_json_schema: boolean;
  supports_embeddings: boolean;
  supports_vision: boolean;
  default_models: ProviderDefaults;
}

export interface ProfileInfo {
  requested: string;
  recommended: string;
  active: string;
  reason: string;
  warnings: string[];
}

export interface SettingsPayload {
  profile: ProfileName;
  offline: boolean;
  data_dir: string;
  config_file: string;
  host: string;
  port: number;
  allow_private_hosts: string[];
  provider_base_urls: Record<string, string>;
  yt_dlp_cookies_from_browser: string | null;
  yt_dlp_js_runtime: string;
  profile_info: ProfileInfo;
  slots: Record<SlotName, SlotInfo>;
  providers: ProviderInfo[];
  fake_providers: boolean;
}

export interface KeyInfo {
  provider: string;
  label: string;
  configured: boolean;
  requires_key: boolean;
}

export interface KeysPayload {
  keys: KeyInfo[];
}

export interface ProviderTestResult {
  slot: string;
  provider: string;
  model: string;
  ok: boolean;
  detail?: string;
  hint?: string | null;
}

export interface DoctorCheck {
  name: string;
  status: "ok" | "warn" | "fail" | "info";
  detail: string;
  hint: string;
}

export interface DoctorReport {
  version: string;
  python: string;
  platform: string;
  offline: boolean;
  hardware: Record<string, unknown>;
  requested_profile: string;
  recommended_profile: string;
  active_profile: string;
  profile_reason: string;
  checks: DoctorCheck[];
  pull_commands: string[];
  warnings: string[];
  failures: string[];
}

export interface MomentVision {
  description: string;
  on_screen_text: string;
  content_type: string;
  entities: string[];
  numbers: string[];
}

export interface Moment {
  moment_id: string;
  t_start: number;
  t_end: number;
  transcript: string;
  frames: string[];
  vision: MomentVision | null;
}

export interface VideoScript {
  schema_version: number;
  job_id: string;
  source_name: string;
  duration: number;
  language: string | null;
  moments: Moment[];
}

export interface Quote {
  text: string;
  moment_id: string;
}

export interface Claim {
  text: string;
  moment_ids: string[];
  confidence: number;
}

export interface Chapter {
  title: string;
  t_start: number;
  t_end: number;
  summary: string;
  key_points: string[];
  quotes: Quote[];
  frames: string[];
}

export interface ResearchEntity {
  name: string;
  type: string;
  description: string;
  moment_ids: string[];
}

export interface GlossaryTerm {
  term: string;
  definition: string;
}

export interface TimelineEntry {
  label: string;
  t_start: number;
  t_end: number;
  description: string;
}

export interface NumberStat {
  label: string;
  value: string;
  unit: string;
  moment_id: string | null;
}

export interface ActionItem {
  text: string;
  moment_ids: string[];
}

export interface OpenQuestion {
  text: string;
  moment_ids: string[];
}

export interface FAQItem {
  question: string;
  answer: string;
  moment_ids: string[];
}

export interface SaliencePoint {
  t: number;
  moment_id: string;
  score: number;
}

export interface ChapterDuration {
  chapter: string;
  seconds: number;
}

export interface EntityFrequency {
  name: string;
  count: number;
}

export interface ContentTypeShare {
  content_type: string;
  count: number;
}

export interface ChartData {
  salience_by_time: SaliencePoint[];
  chapter_durations: ChapterDuration[];
  entity_frequency: EntityFrequency[];
  content_type_mix: ContentTypeShare[];
}

export interface ResearchDoc {
  schema_version: number;
  job_id: string;
  title: string;
  tldr: string;
  executive_summary: string;
  chapters: Chapter[];
  key_takeaways: string[];
  claims: Claim[];
  entities: ResearchEntity[];
  glossary: GlossaryTerm[];
  timeline: TimelineEntry[];
  numbers_and_stats: NumberStat[];
  action_items: ActionItem[];
  open_questions: OpenQuestion[];
  faq: FAQItem[];
  mind_map: string;
  chart_data: ChartData;
}

export interface Citation {
  moment_id: string;
  t_start: number;
  t_end: number;
  text: string;
  frames: string[];
}

export interface Answer {
  answer: string;
  citations: Citation[];
  workspace_id: string;
}

export interface ConversationTurn {
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  created_at: string;
}

export interface HistoryPayload {
  turns: ConversationTurn[];
}

export interface Workspace {
  workspace_id: string;
  name?: string;
  turns?: number;
  created_at?: string;
  updated_at?: string;
}

export interface WorkspacesPayload {
  workspaces: Workspace[];
}

export interface SearchHit {
  job_id: string;
  moment_id: string;
  t_start: number;
  t_end: number;
  text: string;
  frames: string[];
  content_type: string;
  score: number;
}

export interface SearchPayload {
  query: string;
  results: SearchHit[];
}

export interface EntitiesPayload {
  entities: ResearchEntity[];
  edges: Array<{ source: string; target: string; weight: number }>;
}

export interface FrameInfo {
  index: number;
  timestamp: number;
  path: string;
  dhash: string;
  width: number;
  height: number;
  size_bytes: number;
}

export interface FrameManifest {
  budget: number;
  interval_seconds: number;
  frames: FrameInfo[];
  warnings: string[];
}

export interface UploadStatus {
  upload_id: string;
  filename: string;
  offset: number;
  expected_size?: number | null;
  complete: boolean;
  chunk_size?: number;
}

export interface ChatEvent {
  type: string;
  text?: string;
  message?: string;
  citations?: Citation[];
  answer?: Answer;
}
