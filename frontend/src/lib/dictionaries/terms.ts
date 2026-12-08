export interface TermEntry {
  label: string;
  hint?: string;
}

/** 统一业务术语字典：界面只呈现运营语言，内部规则编号放进悬浮提示。 */
export const TERMS: Record<string, TermEntry> = {
  fit_point: { label: "契合点", hint: "品牌与故事之间具体的兴趣重合点" },
  embed_carrier: { label: "植入方式", hint: "正文提及 / 截图露出 / 不植入" },
  is_concept: { label: "虚构概念稿", hint: "尚未上线功能或概念设定，发布前需谨慎核对" },
  needs_product_check: { label: "需人工核对产品功能", hint: "规则 RV-3：涉及产品功能描述，需勾选确认后放行" },
  qg7: { label: "人设一致性", hint: "规则 QG-7：大小写习惯、措辞风格与禁忌话题校验" },
  mem4: { label: "历史一致性", hint: "规则 MEM-4：与该账号过往帖子/记忆是否前后矛盾" },
  qc1: { label: "AI 味检测", hint: "规则 QC-1：11 项真人感与去 AI 味综合评分（越低越自然）" },
  qc4: { label: "品牌替换测试", hint: "规则 QC-4：把品牌换成竞品后故事是否仍成立" },
  gen5: { label: "多版本对比生成", hint: "规则 GEN-5：一次生成 2–3 个不同骨架版本供挑选" },
  cl1: { label: "十项自动准入检查", hint: "规则 CL-1：格式、链接、原帖存档与元素完整性检查" },
  cl2: { label: "人工复读四问", hint: "规则 CL-2：入库前人工确认可读性、可溯源与品牌安全" },
  case4: { label: "人工确认状态", hint: "规则 CASE-4：仅人工已确认案例可作为 PR 帖主骨架" },
};

export const EMBED_CARRIER_LABELS: Record<string, string> = {
  文字: "正文提及",
  界面: "截图露出",
  无: "不植入",
};

export const EMBED_CARRIER_LABELS_EN: Record<string, string> = {
  文字: "In-text mention",
  界面: "UI screenshot",
  无: "None",
};

export const GENRE_LABELS: Record<string, string> = {
  "short-story": "短故事",
  "chat-log": "聊天截图",
  "profile-card": "资料卡截图",
  ask: "互动提问",
};

export const GENRE_LABELS_EN: Record<string, string> = {
  "short-story": "Short Story",
  "chat-log": "Chat Log",
  "profile-card": "Profile Card",
  ask: "Ask / Prompt",
};

export function formatEmbedCarrier(raw: string | null | undefined, locale: "zh-CN" | "en-US" = "zh-CN"): string {
  if (!raw) return locale === "en-US" ? "None" : "不植入";
  return locale === "en-US" ? (EMBED_CARRIER_LABELS_EN[raw] ?? raw) : (EMBED_CARRIER_LABELS[raw] ?? raw);
}

export function formatGenre(raw: string | null | undefined, locale: "zh-CN" | "en-US" = "zh-CN"): string {
  if (!raw) return "-";
  return locale === "en-US" ? (GENRE_LABELS_EN[raw] ?? raw) : (GENRE_LABELS[raw] ?? raw);
}
