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

// Auth & RBAC Users (SEC-01)
export type UserRole = "admin" | "reviewer" | "operator";

export interface AuthStatus {
  auth_enabled: boolean;
  authenticated: boolean;
  user_id?: string | null;
  username: string | null;
  display_name?: string | null;
  role?: UserRole | null;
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
  plan_key: "starter" | "pro" | "enterprise";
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
    plan_key: "starter" | "pro" | "enterprise";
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
  plan_key?: "starter" | "pro" | "enterprise";
  billing_cycle?: "monthly" | "yearly";
  enforce_hard_limits?: boolean;
  billing_email?: string;
  custom_llm_quota?: number | null;
  custom_accounts_limit?: number | null;
  custom_publish_quota?: number | null;
  custom_members_limit?: number | null;
  clear_custom_overrides?: boolean;
}): Promise<BillingSummaryResponse> {
  return unwrapOpenApi<BillingSummaryResponse>(
    await apiClient.PUT("/api/v1/billing/subscription", {
      body: { ...payload, clear_custom_overrides: payload.clear_custom_overrides ?? false },
    }),
  );
}
