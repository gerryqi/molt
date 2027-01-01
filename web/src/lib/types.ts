export interface SummaryMeta {
  active_version: string;
  previous_version: string;
  pending_version: string;
  deploy_failed: string;
  halted: boolean;
  halt_reason: string;
  halt_since: string;
}

export interface RoleActivity {
  phase: string;
  doing: string;
  detail: string;
  age: number | null;
}

export interface RoleInfo {
  online: boolean;
  heartbeat_age: number | null;
  activity: RoleActivity;
}

export interface SummaryEvent {
  id: number;
  ts: string;
  actor: string;
  action: string;
  entity: string;
  summary: string;
}

export type RoleName = "scout" | "steward" | "artisan";

export interface BudgetLlm {
  calls: number;
  max_calls: number;
  remaining: number | null;
  unlimited?: boolean;
  tokens_used?: number;
  tokens_cap?: number;
  by_purpose?: Record<string, { calls: number; tokens: number }>;
  exhausted: boolean;
  end_reason: string;
}

export interface BudgetSource {
  calls: number;
  limit: number;
  remaining: number | null;
  errors: number;
  throttled: number;
  cooldown_remaining: number;
  exhausted: boolean;
  cooling_down: boolean;
}

export interface SummaryBudget {
  llm: BudgetLlm;
  sources: {
    sources: Record<string, BudgetSource>;
    any_cooldown: boolean;
    any_exhausted: boolean;
  };
  failure_classes: Record<string, number>;
  gates: Record<string, GateStat>;
}

export interface GateStat {
  ran: number;
  rejected: number;
}

export interface TaskGateItem {
  ts: string;
  action: string;
  ok: boolean | null;
  summary: string;
  details: Record<string, unknown>;
}

export interface Summary {
  schema_version: number;
  product_version: string;
  ledger_schema_version: number;
  generated_at: string;
  server_time: number;
  audit_valid: boolean;
  meta: SummaryMeta;
  counts: {
    requirements: Record<string, number>;
    tasks: Record<string, number>;
    knowledge: number;
  };
  roles: Record<RoleName, RoleInfo>;
  recent_events: SummaryEvent[];
  budget: SummaryBudget;
}

export const API_SCHEMA_VERSION = 1;
export const ROLE_NAMES: RoleName[] = ["scout", "steward", "artisan"];

export interface StatusCount {
  status?: string;
  count: number;
}

export interface RequirementItem {
  id: number;
  req_id: string;
  title: string;
  status: string;
  priority: string;
  source: string;
  source_url: string;
  node_id: string;
  created_at: string;
  updated_at: string;
  acceptance_count: number;
  change_points_count: number;
}

export interface RequirementsResponse {
  schema_version: number;
  total: number;
  limit: number;
  offset: number;
  statuses: { status: string; count: number }[];
  items: RequirementItem[];
}

export interface TaskRef {
  id: number;
  title: string;
  status: string;
  assignee: string;
  attempts: number;
  branch: string;
  failure_class: string;
  updated_at: string;
}

export interface EventItem {
  id: number;
  ts: string;
  actor: string;
  action: string;
  entity: string;
  details: string;
}

export interface RequirementDetailResponse {
  schema_version: number;
  requirement: RequirementItem & {
    md_path: string;
    motivation: string;
    acceptance: string[];
    change_points: string[];
  };
  markdown: string;
  markdown_truncated: boolean;
  markdown_bytes: number;
  tasks: TaskRef[];
  events: EventItem[];
}

export interface TaskItem {
  id: number;
  requirement_id: number;
  req_id: string;
  req_title: string;
  title: string;
  status: string;
  assignee: string;
  attempts: number;
  branch: string;
  failure_class: string;
  result_summary: string;
  verdict: string;
  artifact_count: number;
  created_at: string;
  updated_at: string;
}

export interface TasksResponse {
  schema_version: number;
  total: number;
  limit: number;
  offset: number;
  statuses: { status: string; count: number }[];
  items: TaskItem[];
}

export interface TaskDetailResponse {
  schema_version: number;
  task: {
    id: number;
    requirement_id: number;
    title: string;
    status: string;
    assignee: string;
    attempts: number;
    branch: string;
    worktree: string;
    artifact_path: string;
    verdict: string;
    failure_class: string;
    lease_expires_at: string;
    created_at: string;
    updated_at: string;
    instructions: string;
    result_summary: string;
  };
  requirement: { req_id: string; title: string; status: string };
  artifacts: {
    id: number;
    kind: string;
    name: string;
    path: string;
    sha256: string;
    summary: string;
    created_at: string;
    exists: boolean;
  }[];
  events: EventItem[];
  gates: TaskGateItem[];
}

export interface ArtifactResponse {
  schema_version: number;
  task_id: number;
  name: string;
  kind: string;
  path: string;
  sha256: string;
  content: string;
  truncated: boolean;
  bytes: number;
}

export interface EventsResponse {
  schema_version: number;
  latest_id: number;
  has_more: boolean;
  next_before_id: number | null;
  actors: { actor: string; count: number }[];
  items: EventItem[];
}

export interface FeatureItem {
  id: string;
  parent: string;
  title: string;
  status: string;
  deps: string[];
  acceptance: string[];
  depth: number;
  requirements: string[];
}

export interface FeaturesResponse {
  schema_version: number;
  items: FeatureItem[];
}

export interface SeedResponse {
  schema_version: number;
  present: boolean;
  version: number;
  sha256: string;
  mode: string;
  workspace: string;
  updated: string;
  goal: string;
  content: string;
  success_criteria: string[];
  red_lines: string[];
  versions: {
    version: number;
    sha256: string;
    path: string;
    mode: string;
    workspace: string;
    created_at: string;
  }[];
}

export interface VersionItem {
  name: string;
  created_at: string;
  released_at: string;
  has_src: boolean;
  bytes: number;
  active: boolean;
  previous: boolean;
  pending: boolean;
  deploy_failed: boolean;
}

export interface GitCommit {
  hash: string;
  date: string;
  subject: string;
}

export interface GitTag {
  name: string;
  created_at: string;
}

export interface VersionsResponse {
  schema_version: number;
  meta: {
    active_version: string;
    previous_version: string;
    pending_version: string;
    deploy_failed: string;
  };
  items: VersionItem[];
  git_commits?: GitCommit[];
  git_tags?: GitTag[];
}

export interface VersionChangelogResponse {
  schema_version: number;
  version: string;
  title: string;
  found: boolean;
  source: string;
  markdown: string;
  truncated: boolean;
}

export interface KnowledgeItem {
  id: number;
  kind: string;
  content: string;
  refs: string;
  trust: string;
  source: string;
  sha256: string;
  expires_at: string;
  prompt_safe: boolean;
  layer?: string;
  decay_state?: string;
  evidence_count?: number;
  conflict_open?: number;
  created_at: string;
}

export interface KnowledgeResponse {
  schema_version: number;
  total: number;
  limit: number;
  offset: number;
  kinds: { kind: string; count: number }[];
  items: KnowledgeItem[];
}

export interface SourcesResponse {
  schema_version: number;
  workspace?: string;
  github_watchlist?: string[];
  arxiv_queries?: string[];
  sources: { name: string; count: number; errors: number }[];
  seen_count: number;
  cursors: Record<string, string>;
  cursors_updated_at: string;
  latest_cycle_ts: string;
  cycles: {
    id: number;
    ts: string;
    action: string;
    fetched: number | null;
    fresh: number | null;
    written: number | null;
    llm_called: boolean | null;
    dropped_by_rules: number | null;
    dropped_duplicates: number | null;
    per_source: Record<string, { count?: number; errors?: number }>;
    error: string;
  }[];
  injection_scan_enabled: boolean;
  injection_events: InjectionEvent[];
}

export interface InjectionEvent {
  id: number;
  ts: string;
  actor: string;
  entity: string;
  count: number;
  items: { idx: number | null; source: string }[];
  patterns: string[];
}

export interface OpsCheck {
  name: string;
  ok: boolean;
  required: boolean;
  detail: string;
}

export interface OpsResponse {
  schema_version: number;
  ready: boolean;
  failed: string[];
  warnings: string[];
  product_version: string;
  checks: OpsCheck[];
}


export interface MenuItem {
  id: number;
  key: string;
  route: string;
  label_zh: string;
  label_en: string;
  sort_order: number;
  enabled: boolean;
}

export interface User {
  id: number;
  username: string;
  role: string;
  display_name: string;
  created_at: string;
  updated_at: string;
}

export interface AuthMeResponse {
  schema_version: number;
  user: User;
  menus: MenuItem[];
}

export interface UsersResponse {
  schema_version: number;
  items: User[];
}

export interface MenusResponse {
  schema_version: number;
  items: MenuItem[];
}

export interface ChatMessage {
  id: number;
  ts: string;
  role: string;
  username: string;
  content: string;
  req_id: string;
}

export interface ChatResponse {
  schema_version: number;
  messages: ChatMessage[];
}

export interface ChatSendResponse {
  schema_version: number;
  ok: boolean;
  reply: string;
  req_id: string;
  messages: ChatMessage[];
}

export interface SeedSaveResponse {
  schema_version: number;
  ok: boolean;
  seed_version: number;
  sha256: string;
  changed_sections: string[];
  card: { action: string; req_id: string; title: string; status?: string } | null;
  task: { id: number; req_id: string; status: string } | null;
  message: string;
}

export interface FeedResponse {
  ok: boolean;
  external_id: string;
  queue_depth: number;
  title: string;
  warning?: string;
}

export interface ControlResponse {
  schema_version: number;
  ok: boolean;
  action: string;
  halted: boolean;
  reason: string;
  since: string;
}

export interface RollbackResponse {
  schema_version: number;
  ok: boolean;
  pending_version: string;
  previous_version: string;
  snapshot: string;
}


export interface SettingsItem {
  key: string;
  kind: "int" | "bool" | "string";
  value: boolean | number | string;
  default: boolean | number | string;
  env_value: number | string | boolean | null;
  source: "console" | "env" | "default" | string;
  min: number | null;
  max: number | null;
  module: string;
  label_zh: string;
  label_en: string;
  desc_zh: string;
  desc_en: string;
  updated_by: string;
  updated_at: string;
}

export interface SettingsGroup {
  id: string;
  label_zh: string;
  label_en: string;
  items: SettingsItem[];
}

export interface SettingsResponse {
  schema_version: number;
  groups: SettingsGroup[];
  role?: string;
  ok?: boolean;
  changed?: { key: string; old: unknown; new: unknown }[];
}

/* role detail page + llm trace (2026-12-29 Phase A/B) */
export interface RoleActivityInfo {
  doing?: string;
  detail?: string;
  phase?: string;
  task_id?: number | null;
  req_id?: string;
  since?: string;
  age?: number | null;
}

export interface RoleDetailResponse {
  schema_version: number;
  role: RoleName;
  pid: number | null;
  online: boolean;
  heartbeat_age: number | null;
  heartbeat_threshold: number;
  activity: RoleActivityInfo | null;
  restarts: number;
  extras: {
    halted: boolean;
    halt_reason: string;
    idle_streak?: number;
    last_fresh_ts?: string;
  };
  active_tasks: {
    id: number;
    req_id: string;
    req_title: string;
    title: string;
    status: string;
    assignee: string;
    updated_at: string;
  }[];
  last_event: { id: number; ts: string; actor: string; action: string; entity: string; details_json: string } | null;
  llm_today: { calls: number; tokens: number };
}

export interface RoleLogResponse {
  schema_version: number;
  role: RoleName;
  size: number;
  text: string;
  shown: number;
  truncated: boolean;
}

export interface TraceItem {
  id: number;
  ts: string;
  kind: "llm" | "system";
  role: string;
  task_id: number | null;
  entity: string | null;
  purpose: string;
  model: string;
  tokens: number;
  elapsed_s: number;
  ok: boolean;
  error: string;
  in_chars: number;
  out_chars: number;
  preview_in: string;
  preview_out: string;
}

export interface RoleTraceResponse {
  schema_version: number;
  role: RoleName;
  items: TraceItem[];
  tasks: { id: number; calls: number }[];
}

export interface TaskTraceResponse {
  schema_version: number;
  task_id: number;
  task: { id: number; status: string; assignee: string; attempts: number };
  requirement: { req_id: string; title: string; status: string };
  items: TraceItem[];
}

export interface NovaInstance {
  profile_id: string;
  name: string;
  mode: string;
  status: string;
  root: string;
  pkg: string;
  goal: string;
  created_at: string;
  created_by: string;
  requirements: Record<string, number>;
  open_tasks: number;
  head: string;
  heartbeats: Record<string, number | null>;
  last_event: string;
  today_llm?: number;
  llm_quota?: number;
  breaker?: string;
}

export interface NovaListResponse {
  schema_version: number;
  enabled: boolean;
  items: NovaInstance[];
}

export interface NovaSeedResponse {
  schema_version: number;
  ok: boolean;
  profile_id: string;
  root: string;
  head: string;
  files: string[];
}

export interface NovaActionResponse {
  schema_version: number;
  ok: boolean;
  profile_id: string;
  status?: string;
  stop?: boolean;
  tag?: string;
  acceptance_tail?: string;
}

export interface WorkspaceItem {
  profile_id: string;
  name: string;
  mode: string;
  status: string;
  root: string;
  pkg: string;
  goal: string;
  created_at: string;
  created_by: string;
  head: string;
  heartbeats: Record<string, number | null>;
  last_event: string;
  today_llm?: number;
  llm_quota?: number;
  requirements: Record<string, number>;
  open_tasks: number;
  breaker?: string;
  alive?: boolean;
}

export interface WorkspaceListResponse {
  schema_version: number;
  items: WorkspaceItem[];
  nova_enabled?: boolean;
  mutex: {
    self_running: boolean;
    self_alive?: boolean;
    incubating_registered: string[];
    alive_incubating: string[];
    max_incubating: number;
  };
  budget?: {
    global_max: number;
    used: number;
    remaining: number | null;
    alive_incubating: string[];
    per_instance_share: number;
  };
}

export interface WorkspaceActionResponse {
  schema_version: number;
  ok: boolean;
  workspace?: string;
  status?: string;
  paused?: string[];
  stopped_self?: boolean;
}
