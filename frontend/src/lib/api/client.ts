import createClient from "openapi-fetch";
import type { components, paths } from "@/lib/api/schema";
import { fromParsedError } from "@/lib/api/errors";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://localhost:8000";

function readBrowserCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

/**
 * Fully-typed OpenAPI HTTP client generated from FastAPI `/openapi.json` (`schema.d.ts`).
 * Always attaches HttpOnly session cookies (`credentials: "include"`) and forwards CSRF token on mutations.
 */
export const apiClient = createClient<paths>({
  baseUrl: API_BASE,
  credentials: "include",
  cache: "no-store",
  headers: {
    "Content-Type": "application/json",
  },
});

export const ACTIVE_WORKSPACE_STORAGE_KEY = "threads_active_workspace_id";

export function setClientActiveWorkspaceId(workspaceId: string | null): void {
  if (typeof window === "undefined") return;
  if (workspaceId && workspaceId.trim()) {
    sessionStorage.setItem(ACTIVE_WORKSPACE_STORAGE_KEY, workspaceId.trim());
  } else {
    sessionStorage.removeItem(ACTIVE_WORKSPACE_STORAGE_KEY);
  }
}

apiClient.use({
  onRequest({ request }) {
    const method = request.method.toUpperCase();
    if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
      const csrf = readBrowserCookie("threads_csrf");
      if (csrf && !request.headers.has("X-CSRF-Token")) {
        request.headers.set("X-CSRF-Token", csrf);
      }
    }
    if (typeof window !== "undefined" && !request.headers.has("X-Workspace-Id")) {
      const activeWs = sessionStorage.getItem(ACTIVE_WORKSPACE_STORAGE_KEY);
      if (activeWs) {
        request.headers.set("X-Workspace-Id", activeWs);
      }
    }
    return request;
  },
});

export type ApiPaths = paths;
export type ApiSchemas = components["schemas"];

export interface PagedResult<T> {
  items: T[];
  total: number;
  offset: number;
  limit: number;
}

interface OpenApiResult<TData = unknown, TError = unknown> {
  data?: TData;
  error?: TError;
  response: Response;
}

/**
 * Unwrap an `openapi-fetch` call result, throwing a normalized `ApiError` on failure.
 */
export function unwrapOpenApi<T>(result: OpenApiResult): T {
  if (result.error !== undefined || !result.response.ok) {
    throw fromParsedError(result.response.status, result.error);
  }
  return result.data as T;
}

/**
 * Unwrap a paginated list response from `openapi-fetch`, reading `X-Total-Count` header.
 */
export function unwrapOpenApiPaged<T>(
  result: OpenApiResult,
  offset = 0,
  limit = 50,
): PagedResult<T> {
  const items = unwrapOpenApi<T[]>(result);
  const rawTotal = result.response.headers.get("X-Total-Count");
  const parsed = rawTotal !== null ? Number(rawTotal) : NaN;
  const total = Number.isFinite(parsed) && parsed >= 0 ? parsed : items.length;
  return { items, total, offset, limit };
}
