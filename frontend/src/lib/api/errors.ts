export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public fieldErrors: Record<string, string> = {},
    public raw?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** 把已解析的 FastAPI 错误体（字符串 / 校验错误数组 / 对象）归一为 ApiError。 */
export function fromParsedError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && detail.trim()) return new ApiError(status, detail, {}, body);
  if (Array.isArray(detail)) {
    const fieldErrors = Object.fromEntries(
      detail.map((d: { loc?: unknown[]; msg?: string }) => [
        String(d.loc?.slice(-1)[0] ?? "form"),
        (d.msg ?? "格式不正确").replace(/^Value error, /, ""),
      ]),
    );
    const first = Object.values(fieldErrors)[0];
    return new ApiError(status, first ? `提交内容有误：${first}` : "提交内容有误，请检查标红字段", fieldErrors, body);
  }
  if (detail && typeof detail === "object" && "message" in detail) {
    return new ApiError(status, String((detail as { message: unknown }).message), {}, body);
  }
  if (typeof body === "string" && body.trim()) {
    return new ApiError(status, body.trim(), {}, body);
  }
  return new ApiError(
    status,
    status >= 500 ? "服务暂时不可用，请稍后重试" : `请求失败（${status}）`,
    {},
    body,
  );
}

/** 把 FastAPI 的三种 detail 形态（字符串 / 校验错误数组 / 对象）统一归一为 { message, fieldErrors }。 */
export async function toApiError(res: Response): Promise<ApiError> {
  let body: unknown = null;
  let text = "";
  try {
    text = await res.text();
    body = text ? JSON.parse(text) : null;
  } catch {
    body = text || null;
  }
  return fromParsedError(res.status, body);
}

/** 把任意异常转成用户可读文案 */
export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof TypeError && /fetch/i.test(err.message)) return "无法连接后端服务，请确认后端已启动";
  if (err instanceof Error) return err.message;
  return String(err);
}
