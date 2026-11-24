export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export interface CandidateSummary {
  id: string;
  genre: string;
  post_type: string;
  body: string;
  review_status: string;
  ai_flavor_score: number;
  created_at: string;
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
  };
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

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export function fetchPendingCandidates(): Promise<CandidateSummary[]> {
  return apiFetch<CandidateSummary[]>("/api/v1/candidates/pending?limit=50");
}

export function fetchReviewDeck(candidateId: string): Promise<ReviewDeck> {
  return apiFetch<ReviewDeck>(`/api/v1/candidates/${candidateId}/review-deck`);
}

export async function generateCandidate(params: {
  genre: "short-story" | "chat-log" | "profile-card" | "ask";
  topic: string;
  want_pr: boolean;
  fit_point?: string;
}) {
  const plan = await apiFetch<Record<string, unknown>>("/api/v1/generations/plan", {
    method: "POST",
    body: JSON.stringify({
      brand_id: "duet-us",
      persona_key: "persona-ny-maya-01",
      genre: params.genre,
      topic: params.topic,
      want_pr: params.want_pr,
      fit_point: params.want_pr ? params.fit_point : null,
    }),
  });
  return apiFetch<{ candidate: CandidateSummary | null; gate_report: { passed: boolean } }>(
    "/api/v1/generations/execute",
    {
      method: "POST",
      body: JSON.stringify({ plan, render_asset: true, persist: true }),
    },
  );
}

export async function approveCandidate(
  candidateId: string,
  payload: { product_check_confirmed: boolean; schedule_publish: boolean },
) {
  return apiFetch<{
    candidate: CandidateSummary;
    publish_task: { id: string; status: string } | null;
  }>(`/api/v1/candidates/${candidateId}/approve`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function executePublishTask(taskId: string) {
  return apiFetch<{ id: string; status: string; threads_post_id: string | null }>(
    `/api/v1/publish/tasks/${taskId}/execute`,
    { method: "POST" },
  );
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
