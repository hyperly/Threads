import createClient from "openapi-fetch";
import type { components, paths } from "@/lib/api/schema";
import { fromParsedError } from "@/lib/api/errors";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://localhost:8000";

/**
 * Fully-typed OpenAPI HTTP client generated from FastAPI `/openapi.json` (`schema.d.ts`).
 * Always attaches HttpOnly session cookies (`credentials: "include"`) and disables stale cache.
 */
export const apiClient = createClient<paths>({
  baseUrl: API_BASE,
  credentials: "include",
  cache: "no-store",
  headers: {
    "Content-Type": "application/json",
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
