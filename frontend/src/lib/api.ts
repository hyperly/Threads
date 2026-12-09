import {
  API_BASE,
  apiClient,
  unwrapOpenApi,
  unwrapOpenApiPaged,
  type ApiPaths,
  type ApiSchemas,
  type PagedResult,
} from "@/lib/api/client";

export { API_BASE, apiClient, type ApiPaths, type ApiSchemas, type PagedResult };

export interface RuntimeModeInfo {
  publish_dry_run: boolean;
  llm_live: boolean;
  auth_enabled?: boolean;
  environment: string;
  app_version: string;
  default_brand_id: string;
  default_market: string;
}

export async function fetchRuntimeMode(): Promise<RuntimeModeInfo> {
  return unwrapOpenApi<RuntimeModeInfo>(await apiClient.GET("/api/v1/system/runtime-mode"));
}

export interface BrandItem {
  brand_id: string;
  version: number;
  name: string;
  category: string;
  website: string;
  market: string;
  language: string;
  mission: string;
  core_message: string;
  value_explanation: string;
  key_difference: string;
  dos: string[];
  donts: string[];
  banned_phrases: string[];
  banned_tones: string[];
  allowed_insertion_modes: string[];
  approved_aliases: string[];
  forbidden_source_patterns: string[];
  brand_substitution_questions: string[];
  self_check_questions: string[];
  forbidden_competitors: string[];
  case_library_source: Record<string, unknown>;
}

export interface BrandVersionItem {
  id: string;
  brand_id: string;
  version: number;
  snapshot: Record<string, unknown>;
  change_note: string;
  operator: string;
  created_at: string;
}

export interface MarketPackItem {
  market_id: string;
  name: string;
  language: string;
  timezones: string[];
  compliance_notes: string;
  ai_high_freq_words: string[];
  ai_template_phrases: string[];
  skepticism_keywords: string[];
  safety_exclusions: string[];
  case_search_directions: string[];
}

export interface MetaAppConfigItem {
  id: string;
  app_name: string;
  threads_app_id: string;
  threads_app_secret_masked: string;
  redirect_uri: string;
  required_scopes: string[];
  updated_at: string;
}

export interface ApiSelfTestLogItem {
  id: string;
  account_id: string | null;
  test_type: string;
  passed: boolean;
  summary: string;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface PersonaItem {
  id: string;
  persona_key: string;
  version: number;
  brand_id: string | null;
  account_id: string | null;
  confirmation_status: string;
  name: string;
  backstory: string;
  personality_traits: string[];
  tone_instructions: string;
  writing_style: Record<string, unknown>;
  allowed_genres: string[];
  allowed_skeletons: Record<string, unknown> | string[];
  must_avoid_topics: string[];
  pr_ratio_cap: number;
}

export interface ScheduleConfigItem {
  posts_per_day: number;
  window_start: string;
  window_end: string;
  randomize_in_window: boolean;
}

export interface PublishTaskDetail {
  id: string;
  candidate_id: string | null;
  account_id: string | null;
  idempotency_key?: string | null;
  scheduled_at: string;
  local_time_display?: string;
  jitter_minutes?: number;
  latest_publish_at?: string | null;
  retry_count?: number;
  max_retries?: number;
  brand_version?: number | null;
  persona_version?: number | null;
  status: "SCHEDULED" | "CREATING_CONTAINER" | "PUBLISHED" | "FAILED" | "EXPIRED";
  threads_container_id: string | null;
  threads_post_id: string | null;
  error_message: string | null;
  published_at: string | null;
  created_at: string;
  candidate_body: string;
  candidate_genre: string;
  candidate_post_type: string;
  account_handle: string;
  account_display_name: string;
  persona_key: string;
  persona_name: string;
  persona_bound_account_id: string | null;
}

export interface PublishCalendarLane {
  account_id: string;
  handle: string;
  display_name: string;
  role: string;
  status: string;
  timezone?: string;
  schedule_config?: ScheduleConfigItem;
  weekly_daily_posts: number;
  weekly_pr_posts: number;
  weekly_pr_ratio: number;
  pr_ratio_target?: number;
  pr_ratio_actual?: number;
  tasks_by_date: Record<string, PublishTaskDetail[]>;
}

export interface PublishCalendarResponse {
  dates: string[];
  lanes: PublishCalendarLane[];
}

export interface RecommendSlotResponse {
  account_id: string;
  recommended_at: string;
  local_display: string;
  timezone: string;
  window_label: string;
  posts_per_day: number;
  jitter_minutes: number;
  min_gap_minutes: number;
}

export interface AccountItem {
  id: string;
  handle: string;
  display_name: string;
  avatar_url: string | null;
  status: "ACTIVE" | "SUSPENDED" | "CHALLENGE";
  role: "日常号" | "PR号";
  tester_invite_status: "未邀请" | "已邀请" | "已接受";
  timezone: string;
  schedule_config?: ScheduleConfigItem;
  brand_id: string | null;
  last_permission_check_at: string | null;
  token_masked: string;
  token_expires_in_days: number;
  oauth_token_expires_at: string;
  created_at: string;
}

export interface CaseElementItem {
  element_id: string;
  case_id: string;
  role: string;
  mechanism: string;
  pattern: string;
  evidence: string;
  use_count: number;
  reject_count: number;
  skeptic_count: number;
}

export interface ReferenceCaseItem {
  case_id: string;
  title_zh: string;
  url: string;
  author: string;
  post_date: string;
  market: string;
  status: string;
  human_confirmation?: string;
  form: string;
  valence: string;
  usage_scope: string;
  carrier: string;
  insertion: string;
  insertion_note: string | null;
  constraints: string[];
  usage_count: number;
  source: {
    first_post?: string;
    evidence_level?: string;
  };
  elements: CaseElementItem[];
}

export interface CL1CheckResult {
  case_id: string;
  passed: boolean;
  failed_codes: string[];
  items: Array<{
    code: string;
    name: string;
    passed: boolean;
    detail: string;
  }>;
  warnings: string[];
}

export interface PlannedElement {
  element_id: string;
  case_id: string;
  role: string;
  slot: string;
  mechanism: string;
  pattern: string;
  evidence: string;
  evidence_level: string;
  weight: number;
}

export interface GenerationPlan {
  plan_id: string;
  brand_id: string;
  persona_id: string;
  persona_key: string;
  account_id: string | null;
  genre: "short-story" | "chat-log" | "profile-card" | "ask";
  topic: string;
  skeleton_case_id: string;
  skeleton_usage_scope: string;
  skeleton_valence: string;
  skeleton_insertion: string;
  post_type: "日常贴" | "PR贴";
  embed_carrier: "文字" | "界面" | "无";
  fit_point: string | null;
  fit_point_category: string | null;
  downgrade_reason: string | null;
  is_concept: boolean;
  has_prior_context: boolean;
  weekly_pr_cap: number;
  weekly_pr_used: number;
  elements: PlannedElement[];
  inherited_constraints: string[];
}

export interface GateReport {
  passed: boolean;
  blocked_layer: "L1" | "L2" | "L3" | "L4" | null;
  ai_flavor_score: number;
  ai_flavor_score_100?: number;
  ai_flavor_breakdown?: Array<{
    item_key: string;
    name: string;
    score: number;
    hits: string[];
  }>;
  brand_substitution_check?: {
    passed: boolean;
    fit_point: string;
    questions: Array<{ question: string; assessment: string }>;
  } | null;
  rewrite_attempts: number;
  removed_ungrounded_elements: string[];
  warnings: string[];
  checks: Array<{
    rule_id: string;
    layer: "L1" | "L2" | "L3" | "L4";
    passed: boolean;
    message: string;
  }>;
}

export interface CandidateSummary {
  id: string;
  account_id: string | null;
  persona_id?: string | null;
  genre: string;
  post_type: string;
  body: string;
  rendered_asset_url?: string | null;
  review_status: string;
  ai_flavor_score: number;
  needs_product_check?: boolean;
  is_concept?: boolean;
  gate_report?: {
    passed?: boolean;
    ai_flavor_score_100?: number;
    warnings?: string[];
    checks?: Array<{
      rule_id: string;
      layer: "L1" | "L2" | "L3" | "L4";
      passed: boolean;
      message: string;
    }>;
  } | null;
  created_at: string;
}

export interface GenerationExecuteResponse {
  candidate: CandidateSummary | null;
  draft: {
    body: string;
    embed_carrier: string;
    fit_point: string | null;
    is_concept: boolean;
    needs_product_check: boolean;
    downgrade_reason: string | null;
    comment_angles: string[];
    references: Array<{
      element_id: string;
      case_id: string | null;
      role: string;
      slot: string;
      borrow_and_modify: string;
      grounded_span: string | null;
    }>;
  };
  gate_report: GateReport;
  rendered_asset_url: string | null;
}

export interface ReviewDeck {
  candidate_id: string;
  review_status: string;
  left_column: {
    reference_cases: Array<{
      case_id: string;
      title_zh: string;
      form: string;
      valence: string;
      usage_scope: string;
      evidence_level: string;
      archive_text: string;
      highlight_spans: number[][];
    }>;
  };
  middle_column: {
    genre: string;
    post_type: string;
    body: string;
    char_count: number;
    embed_carrier: string;
    fit_point: string | null;
    asset_payload: Record<string, unknown> | null;
    rendered_asset_url: string | null;
    comment_angles: string[];
    ai_flavor_score: number;
  };
  right_column: {
    persona: {
      persona_id: string;
      persona_key: string;
      name: string;
      backstory: string;
      personality_traits: string[];
      writing_style: Record<string, unknown>;
      must_avoid_topics: string[];
      publish_policy: Record<string, unknown>;
      bound_account_id: string | null;
      bound_account_handle: string | null;
    } | null;
    element_breakdown: Array<{
      element_id: string;
      case_id: string | null;
      role: string;
      slot: string;
      borrowed_and_modified: string;
      grounded_span: string | null;
      use_count: number;
      reject_count: number;
      skeptic_count: number;
      skeptic_warning: boolean;
      pending_constraint_suggestions: string[];
    }>;
    inherited_constraints_check: Array<{
      constraint: string;
      passed: boolean;
    }>;
    flags: {
      is_concept: boolean;
      needs_product_check: boolean;
      product_check_confirmed: boolean;
      evidence_level: string;
      downgrade_reason: string | null;
    };
    gate_warnings: string[];
    gate_passed?: boolean;
    gate_checks?: Array<{ rule_id: string; layer: string; passed: boolean; message: string }>;
    self_audit_11?: Array<{ index: number; question: string; passed: boolean }>;
    memory_conflicts?: Array<{ rule_id: string; layer: string; passed: boolean; message: string }>;
    ai_flavor_score_100?: number;
    ai_flavor_breakdown?: Array<{
      item_key: string;
      name: string;
      score: number;
      hits: string[];
    }>;
    brand_substitution_check?: {
      passed: boolean;
      fit_point: string;
      verdict?: string;
      questions: Array<{ question: string; assessment: string }>;
    } | null;
    brand_version?: number;
    version_history?: Array<{
      version: number;
      action: string;
      note: string;
      body: string;
      ai_flavor_score: number;
      saved_at: string;
    }>;
  };
}

export interface ElementAnalyticsItem {
  element_id: string;
  case_id: string;
  case_title_zh: string;
  role: string;
  use_count: number;
  reject_count: number;
  skeptic_count: number;
  skeptic_warning: boolean;
  pending_constraint_suggestions: string[];
  published_posts_count: number;
  total_views: number;
  total_likes: number;
  total_replies: number;
  total_reposts: number;
  total_quotes: number;
  element_score: number;
  linked_post_ids: string[];
}

export interface ElementAnalyticsBoard {
  total_elements: number;
  total_published_posts: number;
  skepticism_flagged_posts: number;
  items: ElementAnalyticsItem[];
}

export const REJECTION_CATEGORIES = [
  "照搬",
  "植入生硬",
  "契合点不成立",
  "人设不符",
  "AI 味",
  "产品功能不实",
  "其他",
] as const;

/**
 * Thin compatibility adapter powered by `openapi-fetch` (`apiClient.request`).
 * Eliminates raw `window.fetch` calls while keeping all existing helper signatures stable.
 */
async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const parsedBody =
    typeof init?.body === "string" && init.body.length > 0
      ? (JSON.parse(init.body) as unknown)
      : undefined;
  const req = apiClient.request as unknown as (
    method: string,
    url: string,
    options?: Record<string, unknown>,
  ) => Promise<{ data?: unknown; error?: unknown; response: Response }>;
  const result = await req(method, path, {
    ...(parsedBody !== undefined ? { body: parsedBody } : {}),
    ...(init?.headers ? { headers: init.headers } : {}),
  });
  return unwrapOpenApi<T>(result);
}

// Auth & RBAC Users (SEC-01 & SaaS Multi-Tenant RBAC)
export type UserRole = "owner" | "admin" | "reviewer" | "editor" | "operator";

export interface AuthStatus {
  auth_enabled: boolean;
  authenticated: boolean;
  user_id?: string | null;
  username: string | null;
  display_name?: string | null;
  role?: UserRole | null;
  tenant_id?: string | null;
  workspace_id?: string | null;
}

export interface TeamUserItem {
  id: string;
  username: string;
  display_name: string;
  role: UserRole;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export async function fetchAuthStatus(): Promise<AuthStatus> {
  return unwrapOpenApi<AuthStatus>(await apiClient.GET("/api/v1/auth/me"));
}

export async function loginAdmin(username: string, password: string): Promise<AuthStatus> {
  return unwrapOpenApi<AuthStatus>(
    await apiClient.POST("/api/v1/auth/login", { body: { username, password } }),
  );
}

export async function logoutAdmin(): Promise<{ authenticated: boolean }> {
  return unwrapOpenApi<{ authenticated: boolean }>(await apiClient.POST("/api/v1/auth/logout"));
}

export async function changeOwnPassword(payload: {
  current_password: string;
  new_password: string;
}): Promise<{ updated: boolean }> {
  return unwrapOpenApi<{ updated: boolean }>(
    await apiClient.POST("/api/v1/auth/change-password", { body: payload }),
  );
}

export async function fetchUsers(): Promise<TeamUserItem[]> {
  return unwrapOpenApi<TeamUserItem[]>(await apiClient.GET("/api/v1/users"));
}

export function createUser(payload: {
  username: string;
  display_name: string;
  role: UserRole;
  password: string;
}): Promise<TeamUserItem> {
  return apiFetch<TeamUserItem>("/api/v1/users", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateUser(
  userId: string,
  payload: {
    display_name?: string;
    role?: UserRole;
    is_active?: boolean;
    new_password?: string;
  },
): Promise<TeamUserItem> {
  return apiFetch<TeamUserItem>(`/api/v1/users/${userId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteUser(userId: string): Promise<{ deleted: boolean; user_id: string }> {
  return apiFetch<{ deleted: boolean; user_id: string }>(`/api/v1/users/${userId}`, {
    method: "DELETE",
  });
}

// Brands / Personas / Accounts (typed via openapi-fetch)
export async function fetchBrands(): Promise<BrandItem[]> {
  return unwrapOpenApi<BrandItem[]>(await apiClient.GET("/api/v1/brands"));
}

export function createBrand(payload: Record<string, unknown>): Promise<BrandItem> {
  return apiFetch<BrandItem>("/api/v1/brands", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateBrand(brandId: string, payload: Record<string, unknown>): Promise<BrandItem> {
  return apiFetch<BrandItem>(`/api/v1/brands/${brandId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function fetchBrandVersions(brandId: string): Promise<BrandVersionItem[]> {
  return unwrapOpenApi<BrandVersionItem[]>(
    await apiClient.GET("/api/v1/brands/{brand_id}/versions", {
      params: { path: { brand_id: brandId } },
    }),
  );
}

export async function rollbackBrandVersion(brandId: string, version: number): Promise<BrandItem> {
  return unwrapOpenApi<BrandItem>(
    await apiClient.POST("/api/v1/brands/{brand_id}/rollback/{target_version}", {
      params: { path: { brand_id: brandId, target_version: version } },
    }),
  );
}

export async function fetchMarkets(): Promise<MarketPackItem[]> {
  return unwrapOpenApi<MarketPackItem[]>(await apiClient.GET("/api/v1/markets"));
}

export function upsertMarketPack(marketId: string, payload: MarketPackItem): Promise<MarketPackItem> {
  return apiFetch<MarketPackItem>(`/api/v1/markets/${encodeURIComponent(marketId.trim().toUpperCase())}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function deleteMarketPack(marketId: string): Promise<{ deleted: boolean; market_id: string }> {
  return apiFetch<{ deleted: boolean; market_id: string }>(
    `/api/v1/markets/${encodeURIComponent(marketId.trim().toUpperCase())}`,
    {
      method: "DELETE",
    }
  );
}

export async function fetchMetaAppConfig(): Promise<MetaAppConfigItem> {
  return unwrapOpenApi<MetaAppConfigItem>(await apiClient.GET("/api/v1/test-api/config"));
}

export function updateMetaAppConfig(payload: {
  app_name: string;
  threads_app_id: string;
  threads_app_secret?: string;
  redirect_uri: string;
  required_scopes?: string[];
}): Promise<MetaAppConfigItem> {
  return apiFetch<MetaAppConfigItem>("/api/v1/test-api/config", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function runApiSelfTest(payload: {
  account_id: string;
  test_type: "verify_token" | "simulate_publish" | "check_quota";
}): Promise<ApiSelfTestLogItem> {
  return apiFetch<ApiSelfTestLogItem>("/api/v1/test-api/selftest", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchSelfTestLogs(accountId?: string): Promise<ApiSelfTestLogItem[]> {
  return unwrapOpenApi<ApiSelfTestLogItem[]>(
    await apiClient.GET("/api/v1/test-api/logs", {
      params: { query: accountId ? { account_id: accountId } : undefined },
    }),
  );
}

export function generateVariants(params: {
  brand_id: string;
  persona_key: string;
  genre: "short-story" | "chat-log" | "profile-card" | "ask";
  topic: string;
  want_pr: boolean;
  fit_point?: string | null;
  variant_count?: number;
}): Promise<{
  variant_count: number;
  variants: Array<{ variant_index: number; plan: GenerationPlan; result: GenerationExecuteResponse }>;
}> {
  return apiFetch("/api/v1/generations/variants", {
    method: "POST",
    body: JSON.stringify({ ...params, render_asset: true, persist: true }),
  });
}

export function editCandidate(
  candidateId: string,
  payload: { body: string; asset_payload?: Record<string, unknown> | null; edit_note?: string },
): Promise<{ candidate: CandidateSummary; review_deck: ReviewDeck }> {
  return apiFetch(`/api/v1/candidates/${candidateId}/edit`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function regenerateCandidate(
  candidateId: string,
  payload: { scope: "hook" | "ending" | "brand_line" | "chat_dialogue" | "full"; instruction?: string },
): Promise<{ candidate: CandidateSummary; review_deck: ReviewDeck }> {
  return apiFetch(`/api/v1/candidates/${candidateId}/regenerate`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchPersonas(): Promise<PersonaItem[]> {
  return apiFetch<PersonaItem[]>("/api/v1/personas");
}

export function createPersona(payload: {
  persona_id: string;
  brand_id?: string | null;
  account_id?: string | null;
  confirmation_status?: string;
  display_name: string;
  backstory: string;
  personality_traits: string[];
  writing_style?: Record<string, unknown>;
  allowed_genres: string[];
  must_avoid: string[];
  pr_ratio_cap: number;
}): Promise<PersonaItem> {
  return apiFetch<PersonaItem>("/api/v1/personas", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updatePersona(
  personaId: string,
  payload: {
    display_name?: string;
    account_id?: string | null;
    backstory?: string;
    personality_traits?: string[];
    allowed_genres?: string[];
    must_avoid?: string[];
    pr_ratio_cap?: number;
  },
): Promise<PersonaItem> {
  return apiFetch<PersonaItem>(`/api/v1/personas/${personaId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deletePersona(personaId: string): Promise<{ deleted: boolean; persona_id: string }> {
  return apiFetch<{ deleted: boolean; persona_id: string }>(`/api/v1/personas/${personaId}`, {
    method: "DELETE",
  });
}

export async function fetchAccounts(status?: "ACTIVE" | "SUSPENDED" | "CHALLENGE"): Promise<AccountItem[]> {
  return unwrapOpenApi<AccountItem[]>(
    await apiClient.GET("/api/v1/accounts", {
      params: { query: status ? { status } : undefined },
    }),
  );
}

export function createAccount(payload: {
  handle: string;
  display_name: string;
  oauth_access_token: string;
  verify_before_save?: boolean;
  role?: "日常号" | "PR号";
  tester_invite_status?: "未邀请" | "已邀请" | "已接受";
  timezone?: string;
  schedule_config?: ScheduleConfigItem;
  brand_id?: string | null;
}): Promise<AccountItem> {
  return apiFetch<AccountItem>("/api/v1/accounts", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateAccount(
  accountId: string,
  payload: {
    display_name?: string;
    status?: "ACTIVE" | "SUSPENDED" | "CHALLENGE";
    role?: "日常号" | "PR号";
    tester_invite_status?: "未邀请" | "已邀请" | "已接受";
    timezone?: string;
    schedule_config?: ScheduleConfigItem;
    brand_id?: string | null;
    oauth_access_token?: string;
    verify_before_save?: boolean;
  },
): Promise<AccountItem> {
  return apiFetch<AccountItem>(`/api/v1/accounts/${accountId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function verifyAccount(accountId: string): Promise<{ account: AccountItem; profile: Record<string, unknown> }> {
  return apiFetch<{ account: AccountItem; profile: Record<string, unknown> }>(`/api/v1/accounts/${accountId}/verify`, {
    method: "POST",
  });
}

export function refreshAccountToken(accountId: string): Promise<AccountItem> {
  return apiFetch<AccountItem>(`/api/v1/accounts/${accountId}/refresh-token`, {
    method: "POST",
  });
}

export function deleteAccount(accountId: string): Promise<{ deleted: boolean; account_id: string; handle: string }> {
  return apiFetch<{ deleted: boolean; account_id: string; handle: string }>(`/api/v1/accounts/${accountId}`, {
    method: "DELETE",
  });
}

// Cases & Admission (typed via openapi-fetch with X-Total-Count server pagination)
export async function fetchCasesPaged(params?: {
  status?: string;
  usage_scope?: string;
  valence?: string;
  q?: string;
  offset?: number;
  limit?: number;
}): Promise<PagedResult<ReferenceCaseItem>> {
  const offset = params?.offset ?? 0;
  const limit = params?.limit ?? 200;
  const result = await apiClient.GET("/api/v1/cases", {
    params: {
      query: {
        status: params?.status || undefined,
        usage_scope: params?.usage_scope || undefined,
        valence: params?.valence || undefined,
        q: params?.q?.trim() || undefined,
        offset,
        limit,
      },
    },
  });
  return unwrapOpenApiPaged<ReferenceCaseItem>(result, offset, limit);
}

export async function fetchCases(params?: {
  status?: string;
  usage_scope?: string;
  valence?: string;
  q?: string;
  offset?: number;
  limit?: number;
}): Promise<ReferenceCaseItem[]> {
  const paged = await fetchCasesPaged(params);
  return paged.items;
}

export function checkCaseCL1(payload: Record<string, unknown>): Promise<CL1CheckResult> {
  return apiFetch<CL1CheckResult>("/api/v1/cases/check", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function submitCase(payload: {
  case: Record<string, unknown>;
  cl2_answers: {
    can_understand_original: boolean;
    analysis_grounded_in_archive: boolean;
    passes_safety_exclusions: boolean;
    no_brand_safety_risk: boolean;
    route_to_negative_library: boolean;
    reviewer_note?: string;
  };
  operator?: string;
}) {
  return apiFetch<{ case: ReferenceCaseItem; cl1_result: CL1CheckResult }>("/api/v1/cases", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// Step-by-step Generation (Studio)
export function createGenerationPlan(params: {
  brand_id: string;
  persona_key: string;
  genre: "short-story" | "chat-log" | "profile-card" | "ask";
  topic: string;
  want_pr: boolean;
  fit_point?: string | null;
  has_prior_context?: boolean;
}): Promise<GenerationPlan> {
  return apiFetch<GenerationPlan>("/api/v1/generations/plan", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export function executeGenerationPlan(plan: GenerationPlan): Promise<GenerationExecuteResponse> {
  return apiFetch<GenerationExecuteResponse>("/api/v1/generations/execute", {
    method: "POST",
    body: JSON.stringify({ plan, render_asset: true, persist: true }),
  });
}

// Review & Publish
export function fetchPendingCandidates(includeBlocked = true): Promise<CandidateSummary[]> {
  return apiFetch<CandidateSummary[]>(
    `/api/v1/candidates/pending?limit=50&include_blocked=${includeBlocked ? "true" : "false"}`,
  );
}

export interface CaseMaintenanceSummary {
  active_count: number;
  archived_count: number;
  capacity_limit: number;
  over_capacity: boolean;
  max_case_usage_count: number;
  retirement_candidates_count: number;
  retirement_candidates: Array<{
    case_id: string;
    title_zh: string;
    usage_count: number;
    total_rejects: number;
    total_skeptics: number;
    reasons: string[];
  }>;
}

export function fetchCaseMaintenanceSummary(): Promise<CaseMaintenanceSummary> {
  return apiFetch<CaseMaintenanceSummary>("/api/v1/cases/maintenance/summary");
}

export function archiveCase(
  caseId: string,
  payload: { reason: string; replacement_case_id?: string; operator?: string },
): Promise<{ case_id: string; status: string; active_count: number }> {
  return apiFetch(`/api/v1/cases/${caseId}/archive`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function restoreCase(caseId: string): Promise<{ case_id: string; status: string; active_count: number }> {
  return apiFetch(`/api/v1/cases/${caseId}/restore`, { method: "POST" });
}

export interface CaseBatchImportResult {
  filename: string;
  format: string;
  total_rows: number;
  created: number;
  updated: number;
  skipped: number;
  errors: string[];
  sample_case_ids: string[];
}

export function updateCase(
  caseId: string,
  payload: {
    title_zh?: string;
    human_confirmation?: string;
    usage_scope?: string;
    form?: string;
    valence?: string;
    carrier?: string;
    insertion?: string;
    insertion_note?: string;
    constraints?: string[];
    first_post?: string;
    elements?: Array<{
      element_id: string;
      role: string;
      mechanism: string;
      pattern: string;
      evidence: string;
    }>;
    operator?: string;
  },
): Promise<ReferenceCaseItem> {
  return apiFetch<ReferenceCaseItem>(`/api/v1/cases/${encodeURIComponent(caseId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function importCasesFile(payload: {
  filename: string;
  content_base64: string;
  operator?: string;
}): Promise<CaseBatchImportResult> {
  return apiFetch<CaseBatchImportResult>("/api/v1/cases/import", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export interface CaseUsageItem {
  id: string;
  used_at: string | null;
  account_id: string | null;
  account_handle: string;
  account_display_name: string;
  candidate_id: string | null;
  publish_task_id: string | null;
  post_type: string;
  status: string;
  threads_post_id: string | null;
  body_preview: string;
}

export interface CaseUsagesResponse {
  case_id: string;
  title_zh: string;
  usage_count: number;
  usages: CaseUsageItem[];
}

export function fetchCaseUsages(caseId: string): Promise<CaseUsagesResponse> {
  return apiFetch<CaseUsagesResponse>(`/api/v1/cases/${encodeURIComponent(caseId)}/usages`);
}

export function fetchReviewDeck(candidateId: string): Promise<ReviewDeck> {
  return apiFetch<ReviewDeck>(`/api/v1/candidates/${candidateId}/review-deck`);
}

export async function approveCandidate(
  candidateId: string,
  payload: {
    product_check_confirmed: boolean;
    schedule_publish: boolean;
    scheduled_at?: string;
    account_id?: string;
    allow_account_mismatch?: boolean;
  },
) {
  return apiFetch<{
    candidate: CandidateSummary;
    publish_task: { id: string; status: string; account_id: string | null; scheduled_at: string } | null;
  }>(`/api/v1/candidates/${candidateId}/approve`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchPublishTasks(status?: string): Promise<PublishTaskDetail[]> {
  const qs = status ? `?status=${status}` : "";
  return apiFetch<PublishTaskDetail[]>(`/api/v1/publish/tasks${qs}`);
}

export function fetchPublishCalendar(days = 7): Promise<PublishCalendarResponse> {
  return apiFetch<PublishCalendarResponse>(`/api/v1/publish/calendar?days=${days}`);
}

export function recommendPublishSlot(accountId: string, targetDate?: string): Promise<RecommendSlotResponse> {
  const params = new URLSearchParams({ account_id: accountId });
  if (targetDate) params.set("target_date", targetDate);
  return apiFetch<RecommendSlotResponse>(`/api/v1/publish/recommend-slot?${params.toString()}`);
}

export function updatePublishTask(
  taskId: string,
  payload: { scheduled_at?: string; account_id?: string; allow_account_mismatch?: boolean },
): Promise<PublishTaskDetail> {
  return apiFetch<PublishTaskDetail>(`/api/v1/publish/tasks/${taskId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deletePublishTask(taskId: string): Promise<{ deleted: boolean; task_id: string }> {
  return apiFetch<{ deleted: boolean; task_id: string }>(`/api/v1/publish/tasks/${taskId}`, {
    method: "DELETE",
  });
}

export async function executePublishTask(taskId: string): Promise<PublishTaskDetail> {
  return apiFetch<PublishTaskDetail>(`/api/v1/publish/tasks/${taskId}/execute`, { method: "POST" });
}

export async function rejectCandidate(
  candidateId: string,
  payload: {
    category: string;
    target_element_id?: string;
    target_constraint?: string;
    detail: string;
  },
) {
  return apiFetch<{ candidate: CandidateSummary; constraint_suggestion_triggered: boolean }>(
    `/api/v1/candidates/${candidateId}/reject`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

// Analytics
export function fetchElementAnalytics(): Promise<ElementAnalyticsBoard> {
  return apiFetch<ElementAnalyticsBoard>("/api/v1/analytics/elements");
}

export function triggerInsightsCollect(): Promise<{ mode: string; collected_count?: number }> {
  return apiFetch<{ mode: string; collected_count?: number }>("/api/v1/feedbacks/insights/collect", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function submitReviewConclusion(
  caseId: string,
  payload: {
    evidence_post_ids: string[];
    new_constraints: string[];
    resolved_element_ids?: string[];
    summary_note?: string;
  },
) {
  return apiFetch<{ case_id: string; constraints: string[]; audit_id: string }>(
    `/api/v1/analytics/cases/${caseId}/review-conclusion`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

// --- PRD-v5.1 Phase C: MEM, ENGAGE, DATA-1~DATA-6 & PG-01 Overview ---
export interface PostMemoryItem {
  id: string;
  account_id: string;
  persona_id: string | null;
  publish_task_id: string | null;
  threads_post_id: string | null;
  source_type: string;
  body: string;
  extracted_facts: Record<string, unknown>;
  storyline_tag: string | null;
  opening_line: string | null;
  insertion_phrase: string | null;
  is_deleted: boolean;
  deleted_reason: string | null;
  deleted_at: string | null;
  created_at: string;
}

export interface MemoryContradictionItem {
  memory_id: string;
  threads_post_id: string | null;
  conflict_field: string;
  previous_fact: string;
  draft_fact: string;
  source_excerpt: string;
  is_deleted_post: boolean;
}

export interface ContradictionCheckResult {
  account_id: string;
  has_contradiction: boolean;
  extracted_draft_facts: Record<string, unknown>;
  conflicts: MemoryContradictionItem[];
}

export interface PostCommentItem {
  id: string;
  publish_task_id: string;
  account_id: string | null;
  threads_post_id: string;
  threads_comment_id: string;
  author_username: string;
  comment_text: string;
  is_skepticism: boolean;
  status: string;
  reply_draft: string | null;
  reply_qc_passed: boolean | null;
  reply_qc_issues: string[];
  approved_by: string | null;
  approved_at: string | null;
  replied_threads_id: string | null;
  replied_at: string | null;
  created_at: string;
}

export interface DailyFollowerItem {
  id: string;
  account_id: string;
  snapshot_date: string;
  followers_count: number;
  delta_followers: number | null;
  created_at: string;
}

export interface PostInsightsSnapshot {
  post_age_days: number;
  views: number | null;
  likes: number;
  replies: number;
  reposts: number;
  quotes: number;
  shares: number | null;
  engagement: number;
  engagement_rate: number | null;
  fetched_at: string;
}

export interface PublishedPostAnalyticsItem {
  publish_task_id: string;
  candidate_id: string | null;
  account_id: string | null;
  account_handle: string;
  threads_post_id: string | null;
  body: string;
  genre: string;
  post_type: string;
  published_at: string | null;
  is_deleted: boolean;
  deleted_reason: string | null;
  latest_age_days: number | null;
  views: number | null;
  engagement: number;
  engagement_rate: number | null;
  views_median_ratio: number | null;
  engagement_median_ratio: number | null;
  sample_insufficient: boolean;
  sample_count: number;
  pending_comments_count: number;
  skepticism_comments_count: number;
  snapshots: PostInsightsSnapshot[];
}

export interface PublishedPostsAnalyticsResponse {
  sort_by: "views" | "engagement" | "published_at";
  recent_window: number;
  min_samples: number;
  total_posts: number;
  items: PublishedPostAnalyticsItem[];
}

export interface OverviewAccountHealth {
  account_id: string;
  handle: string;
  display_name: string;
  avatar_url: string | null;
  role: string;
  status: string;
  timezone: string;
  has_token: boolean;
  token_expires_at: string | null;
  token_days_left: number | null;
  token_health: "healthy" | "expiring" | "expired" | "missing";
  last_permission_check_at: string | null;
  keepalive_status: "fresh" | "stale" | "never";
  published_last_24h: number;
  daily_quota_limit: number;
  circuit_open_until: string | null;
  failed_tasks_7d: number;
}

export interface OverviewDailyTrendPoint {
  date: string;
  published_count: number;
  daily_count: number;
  pr_count: number;
  views: number;
  engagement: number;
  followers_delta: number;
}

export interface OverviewDashboard {
  pending_review_count: number;
  pending_comments_count: number;
  published_total_count: number;
  trend_days: number;
  today_tomorrow_schedule: {
    task_id: string;
    account_handle: string;
    scheduled_at: string;
    status: string;
    genre: string;
    post_type: string;
    body_preview: string;
  }[];
  alerts: {
    severity: "warning" | "error";
    category: string;
    account_handle: string | null;
    message: string;
  }[];
  account_ratios: {
    account_id: string;
    handle: string;
    display_name: string;
    weekly_total: number;
    weekly_daily_count: number;
    weekly_pr_count: number;
    weekly_pr_ratio: number;
    pr_ratio_cap: number;
    latest_followers: number | null;
    followers_delta: number | null;
    recent_views_total: number;
  }[];
  account_health: OverviewAccountHealth[];
  daily_trends: OverviewDailyTrendPoint[];
  top_posts_by_views: PublishedPostAnalyticsItem[];
}

export async function fetchOverviewDashboard(trendDays: 7 | 30 = 7): Promise<OverviewDashboard> {
  return unwrapOpenApi<OverviewDashboard>(
    await apiClient.GET("/api/v1/overview", { params: { query: { trend_days: trendDays } } }),
  );
}

export async function fetchPublishedPostsAnalytics(params?: {
  account_id?: string;
  post_type?: string;
  q?: string;
  sort_by?: "views" | "engagement" | "published_at";
  offset?: number;
  limit?: number;
}): Promise<PublishedPostsAnalyticsResponse> {
  return unwrapOpenApi<PublishedPostsAnalyticsResponse>(
    await apiClient.GET("/api/v1/analytics/posts", {
      params: {
        query: {
          account_id: params?.account_id || undefined,
          post_type: params?.post_type || undefined,
          q: params?.q?.trim() || undefined,
          sort_by: params?.sort_by || "views",
          offset: params?.offset ?? 0,
          limit: params?.limit ?? 50,
        },
      },
    }),
  );
}

export function fetchDailyFollowers(accountId?: string): Promise<DailyFollowerItem[]> {
  const qs = accountId ? `?account_id=${accountId}` : "";
  return apiFetch<DailyFollowerItem[]>(`/api/v1/analytics/followers${qs}`);
}

export function recordDailyFollowers(payload: {
  account_id: string;
  followers_count?: number;
  snapshot_date?: string;
}): Promise<DailyFollowerItem> {
  return apiFetch<DailyFollowerItem>("/api/v1/analytics/followers/record", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchMemories(accountId?: string): Promise<PostMemoryItem[]> {
  const qs = accountId ? `?account_id=${accountId}` : "";
  return apiFetch<PostMemoryItem[]>(`/api/v1/memory${qs}`);
}

export function createMemory(payload: {
  account_id: string;
  body: string;
  storyline_tag?: string;
}): Promise<PostMemoryItem> {
  return apiFetch<PostMemoryItem>("/api/v1/memory", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function importAccountHistory(accountId: string): Promise<{ account_id: string; imported_count: number }> {
  return apiFetch<{ account_id: string; imported_count: number }>(`/api/v1/memory/import/${accountId}`, {
    method: "POST",
  });
}

export function checkMemoryContradictions(accountId: string, draftBody: string): Promise<ContradictionCheckResult> {
  return apiFetch<ContradictionCheckResult>("/api/v1/memory/check-contradictions", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId, draft_body: draftBody }),
  });
}

export function deleteMemory(memoryId: string, reason = "人工标记删除"): Promise<PostMemoryItem> {
  return apiFetch<PostMemoryItem>(`/api/v1/memory/${memoryId}?reason=${encodeURIComponent(reason)}`, {
    method: "DELETE",
  });
}

export interface InboxCommentItem extends PostCommentItem {
  account_handle: string;
  post_body_preview: string;
  post_type: string;
  post_genre: string;
}

export async function fetchInboxComments(params?: {
  status?: string;
  account_id?: string;
  only_skepticism?: boolean;
  limit?: number;
}): Promise<InboxCommentItem[]> {
  return unwrapOpenApi<InboxCommentItem[]>(
    await apiClient.GET("/api/v1/engage/comments", {
      params: {
        query: {
          status: params?.status || undefined,
          account_id: params?.account_id || undefined,
          only_skepticism: params?.only_skepticism || undefined,
          limit: params?.limit,
        },
      },
    }),
  );
}

export async function ignoreComment(commentId: string): Promise<PostCommentItem> {
  return unwrapOpenApi<PostCommentItem>(
    await apiClient.POST("/api/v1/engage/comments/{comment_id}/ignore", {
      params: { path: { comment_id: commentId } },
    }),
  );
}

export async function fetchCandidatesPaged(params?: {
  review_status?: string;
  post_type?: string;
  genre?: string;
  account_id?: string;
  q?: string;
  offset?: number;
  limit?: number;
}): Promise<PagedResult<CandidateSummary>> {
  const offset = params?.offset ?? 0;
  const limit = params?.limit ?? 50;
  const result = await apiClient.GET("/api/v1/candidates", {
    params: {
      query: {
        review_status: params?.review_status || undefined,
        post_type: params?.post_type || undefined,
        genre: params?.genre || undefined,
        account_id: params?.account_id || undefined,
        q: params?.q?.trim() || undefined,
        offset,
        limit,
      },
    },
  });
  return unwrapOpenApiPaged<CandidateSummary>(result, offset, limit);
}

export async function fetchAllCandidates(params?: {
  review_status?: string;
  post_type?: string;
  genre?: string;
  account_id?: string;
  q?: string;
  offset?: number;
  limit?: number;
}): Promise<CandidateSummary[]> {
  const paged = await fetchCandidatesPaged(params);
  return paged.items;
}

export function fetchPostComments(publishTaskId: string): Promise<PostCommentItem[]> {
  return apiFetch<PostCommentItem[]>(`/api/v1/engage/posts/${publishTaskId}/comments`);
}

export function syncPostComments(
  publishTaskId: string,
): Promise<{ publish_task_id: string; synced_count: number; skepticism_detected: number; comments: PostCommentItem[] }> {
  return apiFetch(`/api/v1/engage/posts/${publishTaskId}/comments/sync`, { method: "POST" });
}

export function draftCommentReply(commentId: string): Promise<PostCommentItem> {
  return apiFetch<PostCommentItem>(`/api/v1/engage/comments/${commentId}/draft-reply`, { method: "POST" });
}

export function approveCommentReply(
  commentId: string,
  payload: { reply_text: string; approved_by?: string },
): Promise<PostCommentItem> {
  return apiFetch<PostCommentItem>(`/api/v1/engage/comments/${commentId}/approve-reply`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deletePublishedPost(
  publishTaskId: string,
  payload: { reason: string; confirm: boolean },
): Promise<{ publish_task_id: string; status: string; deleted_reason: string; memory_marked_deleted: boolean }> {
  return apiFetch(`/api/v1/engage/posts/${publishTaskId}/delete`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// --- Unified Audit Logs ---
export type AuditCategory = "case" | "brand" | "publish" | "selftest" | "user";

export interface AuditLogItem {
  id: string;
  category: AuditCategory;
  action: string;
  status: "success" | "warning" | "error" | "info";
  target: string;
  operator: string;
  summary: string;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface AuditLogsResponse {
  total: number;
  counts_by_category: Record<string, number>;
  items: AuditLogItem[];
}

export async function fetchAuditLogs(params?: {
  category?: "all" | AuditCategory;
  q?: string;
  limit?: number;
}): Promise<AuditLogsResponse> {
  return unwrapOpenApi<AuditLogsResponse>(
    await apiClient.GET("/api/v1/audit/logs", {
      params: {
        query: {
          category: params?.category && params.category !== "all" ? params.category : undefined,
          q: params?.q?.trim() || undefined,
          limit: params?.limit,
        },
      },
    }),
  );
}

// --- Threads OAuth 2.0 One-Click Connect Wizard ---
export interface OAuthPreflightStatus {
  app_name: string;
  app_id_configured: boolean;
  app_secret_configured: boolean;
  redirect_uri: string;
  redirect_uri_is_https: boolean;
  required_scopes: string[];
  dry_run_mode: boolean;
  ready_for_live_oauth: boolean;
  missing_items: string[];
}

export interface OAuthStartResponse {
  authorize_url: string;
  state: string;
  expires_in_seconds: number;
  redirect_uri: string;
  scopes: string[];
}

export interface OAuthMockCompleteResponse {
  account_id: string;
  handle: string;
  display_name: string;
  mode: string;
  token_expires_in_days: number;
}

export function fetchThreadsOAuthStatus(): Promise<OAuthPreflightStatus> {
  return apiFetch<OAuthPreflightStatus>("/api/v1/oauth/threads/status");
}

export function startThreadsOAuth(payload: {
  account_id?: string | null;
  brand_id?: string | null;
  role?: "日常号" | "PR号";
  timezone?: string;
  schedule_config?: ScheduleConfigItem;
}): Promise<OAuthStartResponse> {
  return apiFetch<OAuthStartResponse>("/api/v1/oauth/threads/start", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function mockCompleteThreadsOAuth(payload: {
  handle: string;
  display_name?: string;
  account_id?: string | null;
  brand_id?: string | null;
  role?: "日常号" | "PR号";
  timezone?: string;
  schedule_config?: ScheduleConfigItem;
}): Promise<OAuthMockCompleteResponse> {
  return apiFetch<OAuthMockCompleteResponse>("/api/v1/oauth/threads/mock-complete", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// --- SaaS Billing & Quota Metering ---
export interface BillingMeterItem {
  key: string;
  label: string;
  unit: string;
  used: number;
  limit: number;
  percent: number;
  status: "ok" | "warning" | "exceeded";
}

export interface BillingDailyUsagePoint {
  date: string;
  llm_generations: number;
  published_posts: number;
}

export interface BillingPlanTier {
  plan_key: "trial" | "starter" | "pro" | "business" | "enterprise" | string;
  name: string;
  tagline: string;
  monthly_price_usd: number;
  yearly_price_usd: number;
  llm_generations_limit: number;
  accounts_limit: number;
  published_posts_limit: number;
  members_limit: number;
  features: string[];
}

export interface BillingSummaryResponse {
  subscription: {
    id: string;
    plan_key: "trial" | "starter" | "pro" | "business" | "enterprise" | string;
    plan_name: string;
    billing_cycle: "monthly" | "yearly";
    status: string;
    price_usd_per_month: number;
    enforce_hard_limits: boolean;
    custom_llm_quota: number | null;
    custom_accounts_limit: number | null;
    custom_publish_quota: number | null;
    custom_members_limit: number | null;
    billing_email: string;
    cycle_started_at: string;
    cycle_renews_at: string;
    updated_by: string;
    updated_at: string;
  };
  meters: BillingMeterItem[];
  scheduled_pending_count: number;
  llm_runtime: {
    provider: string;
    model: string;
    estimated_tokens_month: number;
    estimated_llm_cost_usd: number;
  };
  daily_usage: BillingDailyUsagePoint[];
  plans: BillingPlanTier[];
}

export async function fetchBillingSummary(): Promise<BillingSummaryResponse> {
  return unwrapOpenApi<BillingSummaryResponse>(await apiClient.GET("/api/v1/billing/summary"));
}

export async function updateBillingSubscription(payload: {
  plan_key?: "trial" | "starter" | "pro" | "business" | "enterprise" | string;
  billing_cycle?: "monthly" | "yearly";
  enforce_hard_limits?: boolean;
  billing_email?: string;
  custom_llm_quota?: number | null;
  custom_accounts_limit?: number | null;
  custom_publish_quota?: number | null;
  custom_members_limit?: number | null;
  clear_custom_overrides?: boolean;
}): Promise<BillingSummaryResponse> {
  return apiFetch<BillingSummaryResponse>("/api/v1/billing/subscription", {
    method: "PUT",
    body: JSON.stringify({ ...payload, clear_custom_overrides: payload.clear_custom_overrides ?? false }),
  });
}

export function fetchBillingCommercialTiers(): Promise<{ tiers: BillingPlanTier[] }> {
  return apiFetch<{ tiers: BillingPlanTier[] }>("/api/v1/billing/tiers");
}

export interface StripeCheckoutResponse {
  mode: "dry_run" | "live" | "live_ready" | string;
  session_id?: string | null;
  checkout_url: string;
  plan_key: string;
  billing_cycle: "monthly" | "yearly";
  tenant_id: string;
  workspace_id: string;
}

export function createBillingCheckoutSession(payload: {
  plan_key: "pro" | "business" | "enterprise";
  billing_cycle: "monthly" | "yearly";
}): Promise<StripeCheckoutResponse> {
  return apiFetch<StripeCheckoutResponse>("/api/v1/billing/checkout-session", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export interface StripePortalResponse {
  mode: "dry_run" | "live" | string;
  portal_url: string;
  customer_id: string | null;
}

export function createBillingPortalSession(payload?: {
  customer_id?: string;
  return_url?: string;
}): Promise<StripePortalResponse> {
  return apiFetch<StripePortalResponse>("/api/v1/billing/portal-session", {
    method: "POST",
    body: JSON.stringify(payload ?? {}),
  });
}

// --- Phase 2 Immutable Append-Only Audit Events & SIEM CSV Export ---
export interface StructuredAuditEvent {
  id: string;
  actor_user_id: string | null;
  actor_username: string;
  actor_type: string;
  action: string;
  resource_type: string;
  resource_id: string;
  status: string;
  summary: string;
  before_data: Record<string, unknown> | null;
  after_data: Record<string, unknown> | null;
  ip_address: string | null;
  user_agent: string | null;
  request_id: string | null;
  created_at: string;
}

export function fetchStructuredAuditEvents(params?: {
  action?: string;
  resource_type?: string;
  actor?: string;
  offset?: number;
  limit?: number;
}): Promise<StructuredAuditEvent[]> {
  const qs = new URLSearchParams();
  if (params?.action) qs.set("action", params.action);
  if (params?.resource_type) qs.set("resource_type", params.resource_type);
  if (params?.actor) qs.set("actor", params.actor);
  if (params?.offset !== undefined) qs.set("offset", String(params.offset));
  if (params?.limit !== undefined) qs.set("limit", String(params.limit));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<StructuredAuditEvent[]>(`/api/v1/audit/events${suffix}`);
}

export async function downloadAuditEventsCsv(limit = 500): Promise<string> {
  const headers: Record<string, string> = {};
  if (typeof window !== "undefined") {
    const activeWs = sessionStorage.getItem("threads_active_workspace_id");
    if (activeWs) headers["X-Workspace-Id"] = activeWs;
  }
  const res = await fetch(`${API_BASE}/api/v1/audit/events/export?limit=${limit}`, {
    method: "GET",
    credentials: "include",
    cache: "no-store",
    headers,
  });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  return res.text();
}

// --- Phase 3 Async Generation Jobs Queue (202 + Idempotency-Key + SSE) ---
export interface AsyncGenerationJob {
  id: string;
  job_type: "generation" | "generation_variants" | string;
  status: "QUEUED" | "RUNNING" | "RETRY_WAIT" | "SUCCEEDED" | "FAILED" | "CANCELED" | string;
  stage: string;
  progress: number;
  idempotency_key: string | null;
  result: Record<string, unknown> | null;
  error_message: string | null;
  attempts: number;
  max_attempts: number;
  quota_reserved: number;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export function enqueueGenerationJob(
  payload: {
    mode: "single" | "variants";
    plan_request?: Record<string, unknown>;
    plan?: GenerationPlan;
    render_asset?: boolean;
    persist?: boolean;
    variants_request?: Record<string, unknown>;
    dispatch_background?: boolean;
  },
  idempotencyKey?: string,
): Promise<AsyncGenerationJob> {
  const headers: Record<string, string> = {};
  if (idempotencyKey) {
    headers["Idempotency-Key"] = idempotencyKey;
  }
  return apiFetch<AsyncGenerationJob>("/api/v1/generation-jobs", {
    method: "POST",
    headers,
    body: JSON.stringify({
      dispatch_background: true,
      render_asset: true,
      persist: true,
      ...payload,
    }),
  });
}

export function fetchGenerationJob(jobId: string): Promise<AsyncGenerationJob> {
  return apiFetch<AsyncGenerationJob>(`/api/v1/generation-jobs/${jobId}`);
}

export function fetchGenerationJobs(limit = 15): Promise<AsyncGenerationJob[]> {
  return apiFetch<AsyncGenerationJob[]>(`/api/v1/generation-jobs?limit=${limit}`);
}

// ============================================================================
// SaaS Phase 1-5 Companion APIs
// ============================================================================

// --- Self-Register, Invite Acceptance, Permissions & Onboarding ---
export interface SelfRegisterPayload {
  username: string;
  display_name: string;
  password: string;
  organization_name: string;
  brand_name: string;
  market?: string;
  billing_email?: string;
}

export interface SelfRegisterResponse {
  authenticated: boolean;
  user_id: string;
  username: string;
  role: UserRole;
  tenant_id: string;
  workspace_id: string;
  brand_id: string;
  brand_slug: string;
  plan_key: string;
}

export function selfRegisterTenant(payload: SelfRegisterPayload): Promise<SelfRegisterResponse> {
  return apiFetch<SelfRegisterResponse>("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export interface AcceptInvitationPayload {
  token: string;
  username: string;
  display_name: string;
  password: string;
}

export function acceptWorkspaceInvitation(payload: AcceptInvitationPayload): Promise<AuthStatus> {
  return apiFetch<AuthStatus>("/api/v1/auth/invitations/accept", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function logoutAllSessions(): Promise<{ revoked_count: number; authenticated: boolean }> {
  return apiFetch<{ revoked_count: number; authenticated: boolean }>("/api/v1/auth/logout-all", {
    method: "POST",
  });
}

export interface MyPermissionsResponse {
  user_id: string;
  username: string;
  role: UserRole;
  tenant_id: string;
  workspace_id: string;
  permissions: string[];
}

export function fetchMyPermissions(): Promise<MyPermissionsResponse> {
  return apiFetch<MyPermissionsResponse>("/api/v1/auth/me/permissions");
}

export interface OnboardingStepItem {
  key: "brand_ready" | "persona_ready" | "account_connected" | "first_post_published";
  label: string;
  done: boolean;
}

export interface OnboardingStatusResponse {
  tenant_id: string;
  workspace_id: string;
  brand_ready: boolean;
  persona_ready: boolean;
  account_connected: boolean;
  first_post_published: boolean;
  completed_steps: number;
  total_steps: number;
  next_step: string;
  steps: OnboardingStepItem[];
}

export function fetchOnboardingStatus(): Promise<OnboardingStatusResponse> {
  return apiFetch<OnboardingStatusResponse>("/api/v1/onboarding/status");
}

// --- Multi-Workspace & Organization Governance ---
export interface WorkspaceItem {
  id: string;
  tenant_id: string;
  name: string;
  slug: string;
  status: string;
  role: UserRole;
  is_current: boolean;
}

export function fetchWorkspaces(): Promise<WorkspaceItem[]> {
  return apiFetch<WorkspaceItem[]>("/api/v1/workspaces");
}

export function createWorkspace(payload: { name: string; slug: string }): Promise<WorkspaceItem> {
  return apiFetch<WorkspaceItem>("/api/v1/workspaces", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function switchWorkspace(workspaceId: string): Promise<WorkspaceItem> {
  return apiFetch<WorkspaceItem>(`/api/v1/workspaces/${workspaceId}/switch`, {
    method: "POST",
  });
}

export interface OrganizationProfile {
  id: string;
  name: string;
  slug: string;
  status: string;
  dry_run_mode: boolean;
  require_four_eyes: boolean;
  require_four_eyes_pr: boolean;
  created_at: string;
}

export function fetchOrganization(): Promise<OrganizationProfile> {
  return apiFetch<OrganizationProfile>("/api/v1/organization");
}

export function updateOrganization(payload: {
  name?: string;
  dry_run_mode?: boolean;
  require_four_eyes?: boolean;
  require_four_eyes_pr?: boolean;
}): Promise<OrganizationProfile> {
  return apiFetch<OrganizationProfile>("/api/v1/organization", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function exportOrganizationData(): Promise<Record<string, unknown>> {
  return apiFetch<Record<string, unknown>>("/api/v1/organization/data-export");
}

export function deleteOrganization(): Promise<{
  deleted: boolean;
  organization_id: string;
  disconnected_accounts: number;
  revoked_api_keys: number;
  revoked_sessions: number;
}> {
  return apiFetch("/api/v1/organization", { method: "DELETE" });
}

// --- Workspace API Keys ---
export interface WorkspaceApiKeyItem {
  id: string;
  name: string;
  key_prefix: string;
  role: string;
  scopes: string[];
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  created_at: string;
}

export interface WorkspaceApiKeyCreated extends WorkspaceApiKeyItem {
  raw_key: string;
}

export function fetchApiKeys(): Promise<WorkspaceApiKeyItem[]> {
  return apiFetch<WorkspaceApiKeyItem[]>("/api/v1/api-keys");
}

export function createApiKey(payload: {
  name: string;
  role: "admin" | "reviewer" | "editor" | "operator";
  scopes?: string[];
  expires_in_days?: number | null;
}): Promise<WorkspaceApiKeyCreated> {
  return apiFetch<WorkspaceApiKeyCreated>("/api/v1/api-keys", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function revokeApiKey(keyId: string): Promise<{ revoked: boolean; id: string }> {
  return apiFetch<{ revoked: boolean; id: string }>(`/api/v1/api-keys/${keyId}`, {
    method: "DELETE",
  });
}

// --- Team Invitations ---
export interface WorkspaceInvitationItem {
  id: string;
  email: string;
  role: string;
  expires_at: string;
  accepted_at: string | null;
  created_at: string;
}

export interface WorkspaceInvitationCreated extends WorkspaceInvitationItem {
  invite_token: string;
  invite_url?: string;
  email_sent?: boolean;
  email_provider?: string;
  email_detail?: string;
}

export function fetchInvitations(): Promise<WorkspaceInvitationItem[]> {
  return apiFetch<WorkspaceInvitationItem[]>("/api/v1/workspaces/invitations");
}

export function createInvitation(payload: {
  email: string;
  role: "owner" | "admin" | "operator" | "reviewer" | "editor";
  expires_in_hours?: number;
}): Promise<WorkspaceInvitationCreated> {
  return apiFetch<WorkspaceInvitationCreated>("/api/v1/workspaces/invitations", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// --- Support Access Grants (24h Time-Limited Platform Support) ---
export interface SupportGrantItem {
  id: string;
  granted_by_username: string;
  support_staff_email: string;
  reason: string;
  expires_at: string;
  revoked_at: string | null;
  created_at: string;
}

export function fetchSupportGrants(): Promise<SupportGrantItem[]> {
  return apiFetch<SupportGrantItem[]>("/api/v1/organization/support-grants");
}

export function createSupportGrant(payload: {
  support_staff_email: string;
  reason: string;
  duration_hours?: number;
}): Promise<SupportGrantItem> {
  return apiFetch<SupportGrantItem>("/api/v1/organization/support-grants", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function revokeSupportGrant(grantId: string): Promise<{ revoked: boolean; id: string }> {
  return apiFetch<{ revoked: boolean; id: string }>(`/api/v1/organization/support-grants/${grantId}`, {
    method: "DELETE",
  });
}

// --- LLM Gateway, BYOK, Metering & Prompt Template Versioning ---
export type LlmProviderKey = "deepseek" | "openai" | "anthropic" | "azure" | "mock";

export interface LlmProviderMeta {
  model: string;
  base_url: string;
  region: string;
  input_per_1m_usd: number;
  output_per_1m_usd: number;
}

export interface LlmGatewayConfig {
  provider: LlmProviderKey;
  model: string;
  base_url: string;
  fallback_provider: LlmProviderKey | null;
  fallback_model: string | null;
  use_byok: boolean;
  byok_key_configured: boolean;
  daily_token_limit: number | null;
  monthly_budget_usd: number | null;
  available_providers: Record<string, LlmProviderMeta>;
}

export interface LlmGatewayConfigUpdatePayload {
  provider: LlmProviderKey;
  model: string;
  base_url?: string;
  fallback_provider?: LlmProviderKey | null;
  fallback_model?: string | null;
  use_byok: boolean;
  byok_api_key?: string | null;
  daily_token_limit?: number | null;
  monthly_budget_usd?: number | null;
}

export interface LlmUsageSummary {
  window_days: number;
  total_requests: number;
  total_tokens: number;
  total_cost_usd: number;
  byok_requests: number;
  breakdown: Array<{
    provider: string;
    model: string;
    requests: number;
    tokens: number;
    cost_usd: number;
  }>;
}

export interface PromptTemplateItem {
  id: string;
  tenant_id: string | null;
  key: string;
  version: number;
  body: string;
  description: string;
  is_active: boolean;
  created_by: string;
  created_at: string;
}

export function fetchLlmGatewayConfig(): Promise<LlmGatewayConfig> {
  return apiFetch<LlmGatewayConfig>("/api/v1/llm-gateway/config");
}

export function updateLlmGatewayConfig(payload: LlmGatewayConfigUpdatePayload): Promise<LlmGatewayConfig> {
  return apiFetch<LlmGatewayConfig>("/api/v1/llm-gateway/config", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function fetchLlmUsage(days = 30): Promise<LlmUsageSummary> {
  return apiFetch<LlmUsageSummary>(`/api/v1/llm-gateway/usage?days=${days}`);
}

export function fetchPromptTemplates(key?: string): Promise<PromptTemplateItem[]> {
  const qs = key ? `?key=${encodeURIComponent(key)}` : "";
  return apiFetch<PromptTemplateItem[]>(`/api/v1/prompt-templates${qs}`);
}

export function createPromptTemplate(payload: {
  key: string;
  body: string;
  description?: string;
  is_active?: boolean;
}): Promise<PromptTemplateItem> {
  return apiFetch<PromptTemplateItem>("/api/v1/prompt-templates", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// --- Enterprise BYO Meta App ---
export interface TenantMetaAppConfig {
  configured: boolean;
  app_name: string;
  threads_app_id: string;
  secret_configured: boolean;
  redirect_uri: string;
  required_scopes?: string[];
  is_active: boolean;
}

export function fetchTenantMetaApp(): Promise<TenantMetaAppConfig> {
  return apiFetch<TenantMetaAppConfig>("/api/v1/oauth/threads/tenant-app");
}

export function updateTenantMetaApp(payload: {
  app_name: string;
  threads_app_id: string;
  threads_app_secret?: string | null;
  redirect_uri: string;
  required_scopes?: string[];
  is_active?: boolean;
}): Promise<TenantMetaAppConfig> {
  return apiFetch<TenantMetaAppConfig>("/api/v1/oauth/threads/tenant-app", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

// --- Platform Operations Console (Isolated Admin Auth) ---
export interface PlatformAdminCreds {
  adminKey: string;
  staffEmail: string;
}

function platformHeaders(creds: PlatformAdminCreds): Record<string, string> {
  return {
    "X-Platform-Admin-Key": creds.adminKey,
    "X-Platform-Staff-Email": creds.staffEmail || "platform-admin@internal",
  };
}

export interface PlatformKillSwitchState {
  enabled: boolean;
  reason: string;
  updated_by?: string;
  updated_at?: string | null;
}

export interface PlatformOverviewResponse {
  organizations_count: number;
  workspaces_count: number;
  connected_accounts_count: number;
  jobs_by_status: Record<string, number>;
  outbox_pending_count: number;
  total_llm_tokens: number;
  total_llm_cost_usd: number;
  kill_switch: PlatformKillSwitchState;
  feature_flags: Record<string, boolean>;
}

export interface PlatformTenantMetadata {
  id: string;
  name: string;
  slug: string;
  status: "ACTIVE" | "SUSPENDED" | "DELETED" | string;
  dry_run_mode: boolean;
  workspaces_count: number;
  accounts_count: number;
  plan_key: string;
  subscription_status: string;
  created_at: string | null;
}

export interface PlatformJobsHealthResponse {
  counts: Record<string, number>;
  recent_failed: Array<{
    id: string;
    tenant_id: string;
    workspace_id: string;
    job_type: string;
    attempts: number;
    error_message: string | null;
    updated_at: string | null;
  }>;
}

export interface PlatformSupportAccessVerifyResponse {
  granted: boolean;
  grant_id: string;
  tenant_id: string;
  workspace_id: string;
  expires_at: string;
  impersonation_banner: string;
}

export function fetchPlatformOverview(creds: PlatformAdminCreds): Promise<PlatformOverviewResponse> {
  return apiFetch<PlatformOverviewResponse>("/api/v1/platform/overview", {
    headers: platformHeaders(creds),
  });
}

export function fetchPlatformTenants(creds: PlatformAdminCreds): Promise<PlatformTenantMetadata[]> {
  return apiFetch<PlatformTenantMetadata[]>("/api/v1/platform/tenants", {
    headers: platformHeaders(creds),
  });
}

export function updatePlatformTenantStatus(
  creds: PlatformAdminCreds,
  tenantId: string,
  payload: { status: "ACTIVE" | "SUSPENDED"; reason?: string },
): Promise<{ tenant_id: string; status: string; reason: string }> {
  return apiFetch(`/api/v1/platform/tenants/${tenantId}/status`, {
    method: "PATCH",
    headers: platformHeaders(creds),
    body: JSON.stringify(payload),
  });
}

export function updatePlatformKillSwitch(
  creds: PlatformAdminCreds,
  payload: { enabled: boolean; reason?: string },
): Promise<PlatformKillSwitchState> {
  return apiFetch<PlatformKillSwitchState>("/api/v1/platform/kill-switch", {
    method: "PUT",
    headers: platformHeaders(creds),
    body: JSON.stringify(payload),
  });
}

export function updatePlatformFeatureFlags(
  creds: PlatformAdminCreds,
  flags: Record<string, boolean>,
): Promise<{ flags: Record<string, boolean> }> {
  return apiFetch<{ flags: Record<string, boolean> }>("/api/v1/platform/feature-flags", {
    method: "PUT",
    headers: platformHeaders(creds),
    body: JSON.stringify({ flags }),
  });
}

export function fetchPlatformJobsHealth(
  creds: PlatformAdminCreds,
  limit = 20,
): Promise<PlatformJobsHealthResponse> {
  return apiFetch<PlatformJobsHealthResponse>(`/api/v1/platform/jobs/health?limit=${limit}`, {
    headers: platformHeaders(creds),
  });
}

export function retryPlatformJob(
  creds: PlatformAdminCreds,
  jobId: string,
): Promise<{ retried: boolean; job_id: string; status: string }> {
  return apiFetch(`/api/v1/platform/jobs/${jobId}/retry`, {
    method: "POST",
    headers: platformHeaders(creds),
  });
}

export function verifyPlatformSupportAccess(
  creds: PlatformAdminCreds,
  tenantId: string,
): Promise<PlatformSupportAccessVerifyResponse> {
  return apiFetch<PlatformSupportAccessVerifyResponse>(
    `/api/v1/platform/tenants/${tenantId}/support-access`,
    {
      headers: platformHeaders(creds),
    },
  );
}

export async function fetchPlatformMetrics(creds: PlatformAdminCreds): Promise<string> {
  const res = await fetch(`${API_BASE}/api/v1/platform/metrics`, {
    method: "GET",
    credentials: "include",
    cache: "no-store",
    headers: platformHeaders(creds),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.text();
}

// ============================================================================
// AI Daily-Life Autopilot, Persona Life Bible, Fact Ledger & Hot Topics Radar
// ============================================================================

export type AutopilotMode = "off" | "review_required" | "auto_unless_vetoed";

export interface AutopilotConfig {
  enabled_days?: string[];
  posts_per_day?: number;
  max_hot_topic_ratio?: number;
  lead_hours?: number;
  approval_buffer_minutes?: number;
  allow_hot_topics?: boolean;
  hot_topic_requires_approval?: boolean;
  auto_publish_max_risk?: "low" | "medium";
  language?: string;
}

export interface AutopilotAccountItem {
  id: string;
  handle: string;
  display_name: string;
  status: string;
  timezone: string;
  schedule_config: Record<string, unknown>;
  autopilot_mode: AutopilotMode;
  autopilot_config: AutopilotConfig;
  persona_id: string | null;
  persona_name: string | null;
  persona_bound: boolean;
  has_life_bible: boolean;
}

export interface AutopilotBackupItem {
  id: string;
  body: string;
  topic_source: string | null;
  topic_label: string | null;
  risk_level: string;
  ai_flavor_score: number | null;
}

export interface AutopilotCandidateDetail {
  id: string;
  body: string;
  char_count: number;
  origin: string;
  lane: string;
  topic_source: string | null;
  topic_label: string | null;
  hot_topic_id: string | null;
  risk_level: "low" | "medium" | "high" | string;
  risk_reasons: string[];
  introduced_facts: Array<{
    category?: string;
    fact_key?: string;
    statement?: string;
    durability?: string;
  }>;
  human_edited: boolean;
  review_status: string;
  ai_flavor_score: number | null;
  gate_report: {
    passed?: boolean;
    blocked_layer?: string | null;
    ai_flavor_score?: number;
    ai_flavor_score_100?: number;
    checks?: Array<{
      rule_id: string;
      layer?: string;
      passed: boolean;
      message: string;
    }>;
    consistency?: {
      passed: boolean;
      risk_level: string;
      risk_reasons: string[];
      checks: Array<{
        rule_id: string;
        passed: boolean;
        severity: "high" | "medium" | "ok" | string;
        message: string;
      }>;
    };
    weather?: {
      summary?: string;
      [key: string]: unknown;
    } | null;
  } | null;
  comment_angles: string[];
  created_at: string | null;
}

export interface AutopilotQueueItem {
  task_id: string;
  account_id: string;
  account_handle: string;
  account_display_name: string;
  account_timezone: string;
  account_autopilot_mode: AutopilotMode;
  persona_id: string | null;
  persona_name: string;
  persona_key: string;
  status: string;
  approval_state: string | null;
  scheduled_at: string | null;
  local_time_display: string;
  approval_deadline_at: string | null;
  latest_publish_at: string | null;
  threads_post_id: string | null;
  error_message: string | null;
  candidate: AutopilotCandidateDetail | null;
  backups: AutopilotBackupItem[];
}

export interface AutopilotQueueResponse {
  total: number;
  awaiting_count: number;
  scheduled_count: number;
  published_count: number;
  items: AutopilotQueueItem[];
}

export interface PersonaLifeBible {
  canon?:
    | Array<{ key: string; category?: string; value: string; locked?: boolean }>
    | Record<string, unknown>;
  pillars?: Array<{
    key?: string;
    label: string;
    weight?: number;
    angle_hints?: string[];
  }>;
  routine?: {
    weekday?: string;
    weekend?: string;
  };
  opinions?: string[];
  voice?: {
    casing?: string;
    signature_phrases?: Array<{ text: string; max_per_5_posts?: number } | string>;
    banned_words?: string[];
  };
  arcs?: Array<{ key?: string; title: string; min_gap_days?: number }>;
  invent_policy?: {
    allowed?: string[];
    needs_approval?: string[];
  };
  [key: string]: unknown;
}

export interface PersonaFactItem {
  id: string;
  persona_id: string;
  account_id: string | null;
  category: string;
  fact_key: string | null;
  statement: string;
  durability: "permanent" | "long_term" | "temporary" | "one_off" | string;
  source_type: string;
  source_ref_id: string | null;
  status: "active" | "superseded" | "retracted" | string;
  locked: boolean;
  created_at: string;
  updated_at: string;
}

export interface HotTopicItem {
  id: string;
  market: string;
  source: string;
  title: string;
  summary: string;
  source_url: string | null;
  category: string;
  safety_level: "safe" | "caution" | "blocked" | string;
  status: "active" | "approved" | "blocked" | "expired" | string;
  first_seen_at: string;
  expires_at: string | null;
  created_at: string;
}

export function fetchAutopilotAccounts(): Promise<AutopilotAccountItem[]> {
  return apiFetch<AutopilotAccountItem[]>("/api/v1/autopilot/accounts");
}

export function updateAccountAutopilot(
  accountId: string,
  payload: { autopilot_mode: AutopilotMode; autopilot_config?: AutopilotConfig },
): Promise<{ id: string; handle: string; autopilot_mode: AutopilotMode; autopilot_config: AutopilotConfig }> {
  return apiFetch(`/api/v1/accounts/${accountId}/autopilot`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function pauseAccountAutopilot(accountId: string): Promise<{ id: string; autopilot_mode: string }> {
  return apiFetch(`/api/v1/accounts/${accountId}/autopilot/pause`, { method: "POST" });
}

export function fetchAutopilotQueue(params?: {
  account_id?: string;
  days?: number;
  include_history?: boolean;
}): Promise<AutopilotQueueResponse> {
  const qs = new URLSearchParams();
  if (params?.account_id) qs.set("account_id", params.account_id);
  if (params?.days !== undefined) qs.set("days", String(params.days));
  if (params?.include_history !== undefined) qs.set("include_history", String(params.include_history));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<AutopilotQueueResponse>(`/api/v1/autopilot/queue${suffix}`);
}

export function runAutopilotGenerate(payload: {
  account_id: string;
  target_date?: string;
  hot_topic_id?: string;
  custom_topic?: string;
}): Promise<AutopilotQueueItem> {
  return apiFetch<AutopilotQueueItem>("/api/v1/autopilot/run", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function triggerAutopilotTick(): Promise<Record<string, number>> {
  return apiFetch<Record<string, number>>("/api/v1/autopilot/tick", { method: "POST" });
}

export function saveCandidateDraftVerbatim(
  candidateId: string,
  body: string,
  editNote = "人工精修保存",
): Promise<AutopilotQueueItem> {
  return apiFetch<AutopilotQueueItem>(`/api/v1/candidates/${candidateId}/draft`, {
    method: "PATCH",
    body: JSON.stringify({ body, edit_note: editNote }),
  });
}

export function confirmDailyCandidate(
  candidateId: string,
  payload: { body?: string; accept_setting_changes?: boolean; scheduled_at?: string } = {},
): Promise<AutopilotQueueItem> {
  return apiFetch<AutopilotQueueItem>(`/api/v1/candidates/${candidateId}/confirm`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function discardDailyCandidate(
  candidateId: string,
  payload: { reason?: string; replace_slot?: boolean } = {},
): Promise<{ discarded: boolean; replaced: boolean; candidate_id?: string; item?: AutopilotQueueItem | null }> {
  return apiFetch(`/api/v1/candidates/${candidateId}/discard`, {
    method: "POST",
    body: JSON.stringify({ reason: "人工删除草稿", replace_slot: false, ...payload }),
  });
}

export function swapDailyCandidateBackup(candidateId: string): Promise<AutopilotQueueItem> {
  return apiFetch<AutopilotQueueItem>(`/api/v1/candidates/${candidateId}/swap`, { method: "POST" });
}

export function rewriteDailyCandidateTopic(
  candidateId: string,
  payload: { hot_topic_id?: string; custom_topic?: string } = {},
): Promise<AutopilotQueueItem> {
  return apiFetch<AutopilotQueueItem>(`/api/v1/candidates/${candidateId}/rewrite-topic`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchPersonaLifeBible(personaId: string): Promise<{
  persona_id: string;
  persona_key: string;
  name: string;
  version: number;
  life_bible: PersonaLifeBible;
}> {
  return apiFetch(`/api/v1/personas/${personaId}/life-bible`);
}

export function draftPersonaLifeBible(personaId: string): Promise<{
  persona_id: string;
  life_bible: PersonaLifeBible;
}> {
  return apiFetch(`/api/v1/personas/${personaId}/life-bible/draft`, { method: "POST" });
}

export function updatePersonaLifeBible(
  personaId: string,
  lifeBible: PersonaLifeBible,
  syncCanonFacts = true,
): Promise<{ persona_id: string; version: number; synced_facts: number; life_bible: PersonaLifeBible }> {
  return apiFetch(`/api/v1/personas/${personaId}/life-bible`, {
    method: "PUT",
    body: JSON.stringify({ life_bible: lifeBible, sync_canon_facts: syncCanonFacts }),
  });
}

export function fetchPersonaFacts(personaId: string): Promise<PersonaFactItem[]> {
  return apiFetch<PersonaFactItem[]>(`/api/v1/personas/${personaId}/facts`);
}

export function createPersonaFact(
  personaId: string,
  payload: {
    category?: string;
    fact_key?: string | null;
    statement: string;
    durability?: "permanent" | "long_term" | "temporary" | "one_off";
    locked?: boolean;
  },
): Promise<PersonaFactItem> {
  return apiFetch<PersonaFactItem>(`/api/v1/personas/${personaId}/facts`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updatePersonaFact(
  personaId: string,
  factId: string,
  payload: {
    statement?: string;
    category?: string;
    durability?: "permanent" | "long_term" | "temporary" | "one_off";
    status?: "active" | "superseded" | "retracted";
    locked?: boolean;
  },
): Promise<PersonaFactItem> {
  return apiFetch<PersonaFactItem>(`/api/v1/personas/${personaId}/facts/${factId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function retractPersonaFact(personaId: string, factId: string): Promise<{ retracted: boolean; id: string }> {
  return apiFetch(`/api/v1/personas/${personaId}/facts/${factId}`, { method: "DELETE" });
}

export function fetchHotTopics(params?: {
  market?: string;
  include_blocked?: boolean;
  limit?: number;
}): Promise<HotTopicItem[]> {
  const qs = new URLSearchParams();
  if (params?.market) qs.set("market", params.market);
  if (params?.include_blocked !== undefined) qs.set("include_blocked", String(params.include_blocked));
  if (params?.limit !== undefined) qs.set("limit", String(params.limit));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<HotTopicItem[]>(`/api/v1/hot-topics${suffix}`);
}

export interface BuiltinHotTopicSource {
  key: string;
  name: string;
  url_template: string;
  description: string;
}

export interface CustomRssFeedItem {
  id?: string;
  name: string;
  url: string;
  market: string;
  enabled: boolean;
}

export interface HotTopicSourcesConfig {
  google_trends_enabled: boolean;
  wikimedia_enabled: boolean;
  demo_fallback_enabled: boolean;
  custom_rss_feeds: CustomRssFeedItem[];
  builtin_sources: BuiltinHotTopicSource[];
  updated_by: string | null;
  updated_at: string | null;
}

export interface HotTopicOcrResult {
  engine: string;
  raw_text: string;
  lines: string[];
  suggested_title: string;
  suggested_summary: string;
  safety_level: "safe" | "caution" | "blocked" | string;
  category: string;
}

export function fetchHotTopicSources(): Promise<HotTopicSourcesConfig> {
  return apiFetch<HotTopicSourcesConfig>("/api/v1/hot-topics/sources");
}

export function updateHotTopicSources(payload: {
  google_trends_enabled: boolean;
  wikimedia_enabled: boolean;
  demo_fallback_enabled: boolean;
  custom_rss_feeds: CustomRssFeedItem[];
}): Promise<HotTopicSourcesConfig> {
  return apiFetch<HotTopicSourcesConfig>("/api/v1/hot-topics/sources", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function ocrHotTopicImage(payload: {
  image_base64: string;
  filename?: string;
  language?: string;
}): Promise<HotTopicOcrResult> {
  return apiFetch<HotTopicOcrResult>("/api/v1/hot-topics/ocr", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function refreshHotTopics(market = "US"): Promise<{
  market: string;
  sources_used: string[];
  added_active: number;
  added_blocked: number;
  inserted: number;
  skipped: number;
  expired: number;
}> {
  return apiFetch(`/api/v1/hot-topics/refresh?market=${encodeURIComponent(market)}`, { method: "POST" });
}

export function createManualHotTopic(payload: {
  title: string;
  summary?: string;
  market?: string;
  source_url?: string | null;
  ttl_hours?: number;
}): Promise<HotTopicItem> {
  return apiFetch<HotTopicItem>("/api/v1/hot-topics", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateHotTopicStatus(
  topicId: string,
  status: "active" | "approved" | "blocked" | "expired",
): Promise<HotTopicItem> {
  return apiFetch<HotTopicItem>(`/api/v1/hot-topics/${topicId}`, {
    method: "PATCH",
    body: JSON.stringify({ status }),
  });
}

// --- Case Library Google Sheet One-Way Sync ---
export interface CaseGoogleSheetSyncSummary {
  format_detected: "duet_5tab_master" | "flat_table" | string;
  sheet_tabs: string[];
  total_rows: number;
  created: number;
  updated: number;
  skipped: number;
  insertion_samples_synced: number;
  errors: string[];
  sample_case_ids: string[];
  sheet_url?: string;
  synced_at?: string;
}

export interface CaseGoogleSheetConfig {
  sheet_url: string;
  brand_sheet_url: string;
  auto_sync_enabled: boolean;
  sync_interval_minutes: number;
  last_sync_at: string | null;
  last_sync_status: "idle" | "success" | "error" | string;
  last_sync_summary: CaseGoogleSheetSyncSummary | null;
  last_sync_error: string | null;
  updated_by: string | null;
}

export function fetchCaseGoogleSheetConfig(): Promise<CaseGoogleSheetConfig> {
  return apiFetch<CaseGoogleSheetConfig>("/api/v1/cases/google-sheet/config");
}

export function updateCaseGoogleSheetConfig(payload: {
  sheet_url: string;
  auto_sync_enabled: boolean;
  sync_interval_minutes: number;
}): Promise<CaseGoogleSheetConfig> {
  return apiFetch<CaseGoogleSheetConfig>("/api/v1/cases/google-sheet/config", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function syncCasesFromGoogleSheet(payload: {
  sheet_url?: string;
  operator?: string;
} = {}): Promise<CaseGoogleSheetSyncSummary> {
  return apiFetch<CaseGoogleSheetSyncSummary>("/api/v1/cases/google-sheet/sync", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
