import {
  AlertTriangle,
  Archive,
  Ban,
  CalendarClock,
  CheckCircle2,
  Clock,
  Loader2,
  Send,
  ShieldAlert,
  Sparkles,
  Trash2,
  Undo2,
  XCircle,
  type LucideIcon,
} from "lucide-react";

export type StatusTone = "default" | "info" | "success" | "warning" | "danger" | "muted" | "pr";

export interface StatusMeta {
  label: string;
  labelEn?: string;
  tone: StatusTone;
  icon: LucideIcon;
  tooltip?: string;
  tooltipEn?: string;
}

export const CANDIDATE_STATUS: Record<string, StatusMeta> = {
  PENDING_REVIEW: { label: "待审核", labelEn: "Pending Review", tone: "info", icon: Clock },
  GATE_BLOCKED: {
    label: "需修改（检测未通过）",
    labelEn: "Needs Revision (Blocked)",
    tone: "danger",
    icon: ShieldAlert,
    tooltip: "未通过发布前自动质检，修改并复检通过后方可放行",
    tooltipEn: "Blocked by pre-publish automated QC; edit and re-check before approving",
  },
  APPROVED: { label: "已通过", labelEn: "Approved", tone: "success", icon: CheckCircle2 },
  REJECTED: { label: "已打回", labelEn: "Rejected", tone: "muted", icon: Undo2 },
};

export const PUBLISH_STATUS: Record<string, StatusMeta> = {
  SCHEDULED: { label: "已排期", labelEn: "Scheduled", tone: "info", icon: CalendarClock },
  CREATING_CONTAINER: { label: "发布中", labelEn: "Publishing", tone: "info", icon: Loader2 },
  PUBLISHED: { label: "已发布", labelEn: "Published", tone: "success", icon: Send },
  FAILED: { label: "发布失败", labelEn: "Failed", tone: "danger", icon: XCircle },
  EXPIRED: { label: "已过期未发", labelEn: "Expired", tone: "warning", icon: Ban },
  DELETED: { label: "已删帖", labelEn: "Deleted", tone: "muted", icon: Trash2 },
};

export const ACCOUNT_STATUS: Record<string, StatusMeta> = {
  ACTIVE: { label: "正常", labelEn: "Active", tone: "success", icon: CheckCircle2 },
  SUSPENDED: { label: "已停用", labelEn: "Suspended", tone: "muted", icon: Ban },
  CHALLENGE: { label: "需处理风控", labelEn: "Challenge", tone: "warning", icon: AlertTriangle },
};

export const CASE_STATUS: Record<string, StatusMeta> = {
  ADMITTED: { label: "活跃可用", labelEn: "Active", tone: "success", icon: CheckCircle2 },
  ARCHIVED: { label: "已归档", labelEn: "Archived", tone: "muted", icon: Archive },
  NEGATIVE: { label: "负例库", labelEn: "Negative", tone: "danger", icon: Ban },
  CANDIDATE: { label: "待准入", labelEn: "Candidate", tone: "info", icon: Clock },
};

export const POST_TYPE_META: Record<string, StatusMeta> = {
  PR贴: {
    label: "PR 贴",
    labelEn: "PR Post",
    tone: "pr",
    icon: Sparkles,
    tooltip: "包含品牌自然植入的推广帖",
    tooltipEn: "Post with natural brand mention or UI insertion",
  },
  日常贴: {
    label: "日常贴",
    labelEn: "Daily Post",
    tone: "muted",
    icon: Clock,
    tooltip: "纯人设日常分享，不含品牌植入",
    tooltipEn: "Pure persona daily post without brand mention",
  },
};

export function getStatusMeta(
  dict: Record<string, StatusMeta>,
  key: string | null | undefined,
): StatusMeta {
  if (key && dict[key]) return dict[key];
  return { label: key || "未知", labelEn: key || "Unknown", tone: "muted", icon: Clock };
}
