"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  Flame,
  HeartPulse,
  KeyRound,
  MessageSquareText,
  PenLine,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
} from "lucide-react";
import {
  Area,
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { OnboardingBanner } from "@/components/biz/OnboardingBanner";
import { StatusBadge } from "@/components/biz/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  fetchOverviewDashboard,
  OverviewAccountHealth,
  OverviewDailyTrendPoint,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { PUBLISH_STATUS } from "@/lib/dictionaries/status";
import { GENRE_LABELS } from "@/lib/dictionaries/terms";
import { useLocale } from "@/lib/i18n/locale";

const ALERT_CATEGORY_LABELS: Record<string, string> = {
  TOKEN_EXPIRING: "授权即将过期",
  PUBLISH_FAILED: "发布失败",
  CIRCUIT_OPEN: "接口熔断保护",
};

function formatHandle(handle: string) {
  return handle.startsWith("@") ? handle : `@${handle}`;
}

function formatShortDate(isoDate: string) {
  // YYYY-MM-DD -> MM/DD
  const parts = isoDate.split("-");
  if (parts.length === 3) return `${parts[1]}/${parts[2]}`;
  return isoDate;
}

function formatRelativeCheck(isoTs: string | null): string {
  if (!isoTs) return "从未巡检";
  const diffMs = Date.now() - new Date(isoTs).getTime();
  if (diffMs < 0) return "刚刚";
  const mins = Math.floor(diffMs / 60000);
  if (mins < 60) return `${Math.max(1, mins)} 分钟前`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} 小时前`;
  const days = Math.floor(hours / 24);
  return `${days} 天前`;
}

function formatScheduleTime(isoTs: string): string {
  const dt = new Date(isoTs);
  return dt.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function tokenHealthMeta(h: OverviewAccountHealth) {
  switch (h.token_health) {
    case "healthy":
      return {
        label: h.token_days_left !== null ? `有效 · 剩 ${h.token_days_left} 天` : "有效",
        className: "text-emerald-700 bg-emerald-50 border-emerald-200",
        dot: "bg-emerald-500",
      };
    case "expiring":
      return {
        label: `即将过期 · 剩 ${h.token_days_left ?? 0} 天`,
        className: "text-amber-700 bg-amber-50 border-amber-200",
        dot: "bg-amber-500",
      };
    case "expired":
      return {
        label: "已过期",
        className: "text-rose-700 bg-rose-50 border-rose-200",
        dot: "bg-rose-500",
      };
    default:
      return {
        label: "未配置凭证",
        className: "text-slate-600 bg-slate-100 border-slate-200",
        dot: "bg-slate-400",
      };
  }
}

function keepaliveMeta(h: OverviewAccountHealth) {
  switch (h.keepalive_status) {
    case "fresh":
      return {
        label: `正常 (${formatRelativeCheck(h.last_permission_check_at)})`,
        className: "text-emerald-700",
      };
    case "stale":
      return {
        label: `需巡检 (${formatRelativeCheck(h.last_permission_check_at)})`,
        className: "text-amber-700",
      };
    default:
      return {
        label: "从未检查",
        className: "text-slate-500",
      };
  }
}

/** Custom tooltip for Recharts trend chart */
interface CustomTooltipProps {
  active?: boolean;
  label?: string;
  payload?: Array<{
    name?: string;
    value?: number | string;
    color?: string;
  }>;
}

function TrendTooltip({ active, label, payload }: CustomTooltipProps) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="rounded-md border border-border bg-white/95 p-3 text-xs shadow-md backdrop-blur">
      <p className="mb-1.5 font-semibold text-foreground">{label}</p>
      <div className="space-y-1">
        {payload.map((entry, idx) => (
          <div key={idx} className="flex items-center justify-between gap-4">
            <span className="flex items-center gap-1.5 text-muted-foreground">
              <span
                className="inline-block h-2 w-2 rounded-full"
                style={{ backgroundColor: entry.color || "#6366f1" }}
              />
              {entry.name}
            </span>
            <span className="font-mono font-semibold text-foreground">
              {typeof entry.value === "number" ? entry.value.toLocaleString() : entry.value}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Semi-circular SVG Gauge for overall weekly PR ratio */
function PrRatioGauge({
  ratioPct,
  capPct,
  dailyCount,
  prCount,
}: {
  ratioPct: number;
  capPct: number;
  dailyCount: number;
  prCount: number;
}) {
  const clamped = Math.max(0, Math.min(100, ratioPct));
  const clampedCap = Math.max(5, Math.min(95, capPct));
  const radius = 68;
  const stroke = 12;
  const cx = 90;
  const cy = 84;
  const semiCircumference = Math.PI * radius;
  const filledLen = (clamped / 100) * semiCircumference;

  // Cap marker angle: 180 deg (left) -> 0 deg (right)
  const capAngleRad = Math.PI * (1 - clampedCap / 100);
  const capX1 = cx + (radius - 9) * Math.cos(capAngleRad);
  const capY1 = cy - (radius - 9) * Math.sin(capAngleRad);
  const capX2 = cx + (radius + 9) * Math.cos(capAngleRad);
  const capY2 = cy - (radius + 9) * Math.sin(capAngleRad);

  const total = dailyCount + prCount;
  const isOver = total > 0 && ratioPct > capPct + 5;
  const isNear = total > 0 && ratioPct > capPct && !isOver;

  const arcColor = isOver
    ? "hsl(var(--danger))"
    : isNear
      ? "hsl(var(--warning))"
      : "hsl(var(--accent-pr))";

  const statusText =
    total === 0
      ? "本周暂无排期/发布"
      : isOver
        ? "PR 占比偏高，建议增加日常贴"
        : isNear
          ? "接近上限，注意控制节奏"
          : "健康区间（符合人设配比）";

  const statusBadgeClass =
    total === 0
      ? "bg-muted text-muted-foreground"
      : isOver
        ? "bg-rose-50 text-rose-700 border border-rose-200"
        : isNear
          ? "bg-amber-50 text-amber-700 border border-amber-200"
          : "bg-emerald-50 text-emerald-700 border border-emerald-200";

  return (
    <div className="flex flex-col items-center">
      <svg
        viewBox="0 0 180 100"
        className="h-28 w-48 overflow-visible"
        role="img"
        aria-label={`本周 PR 占比 ${ratioPct}%，上限 ${capPct}%`}
      >
        {/* Background track */}
        <path
          d={`M ${cx - radius} ${cy} A ${radius} ${radius} 0 0 1 ${cx + radius} ${cy}`}
          fill="none"
          stroke="hsl(var(--muted))"
          strokeWidth={stroke}
          strokeLinecap="round"
        />
        {/* Active arc */}
        <path
          d={`M ${cx - radius} ${cy} A ${radius} ${radius} 0 0 1 ${cx + radius} ${cy}`}
          fill="none"
          stroke={arcColor}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${filledLen} ${semiCircumference}`}
          className="transition-all duration-500"
        />
        {/* Cap threshold marker */}
        <line
          x1={capX1}
          y1={capY1}
          x2={capX2}
          y2={capY2}
          stroke="hsl(var(--foreground))"
          strokeWidth={2}
          strokeLinecap="round"
        />
        {/* Center KPI */}
        <text
          x={cx}
          y={cy - 14}
          textAnchor="middle"
          className="fill-foreground text-2xl font-bold"
          style={{ fontSize: "26px", fontWeight: 700 }}
        >
          {ratioPct}%
        </text>
        <text
          x={cx}
          y={cy + 3}
          textAnchor="middle"
          className="fill-muted-foreground"
          style={{ fontSize: "11px" }}
        >
          目标上限 ≤ {capPct}%
        </text>
      </svg>

      <div className={`mt-1 rounded-full px-2.5 py-0.5 text-xs font-medium ${statusBadgeClass}`}>
        {statusText}
      </div>

      <div className="mt-3 grid w-full grid-cols-2 gap-2 rounded-md bg-muted/50 p-2.5 text-center text-xs">
        <div>
          <p className="text-muted-foreground">本周日常贴</p>
          <p className="mt-0.5 font-mono text-base font-bold text-foreground">{dailyCount}</p>
        </div>
        <div className="border-l border-border">
          <p className="text-muted-foreground">本周 PR 贴</p>
          <p className="mt-0.5 font-mono text-base font-bold text-accent-pr">{prCount}</p>
        </div>
      </div>
    </div>
  );
}

export default function OverviewView() {
  const { t } = useLocale();
  const [trendDays, setTrendDays] = useState<7 | 30>(7);
  const [chartTab, setChartTab] = useState<"publish_views" | "engage_growth">("publish_views");

  const {
    data,
    isLoading,
    isFetching,
    refetch,
  } = useQuery({
    queryKey: ["overview", trendDays],
    queryFn: async () => {
      try {
        return await fetchOverviewDashboard(trendDays);
      } catch (err) {
        toast.error(`加载今日概览失败：${errorMessage(err)}`);
        throw err;
      }
    },
    staleTime: 30_000,
  });

  const totals = useMemo(() => {
    const ratios = data?.account_ratios ?? [];
    const totalWeekly = ratios.reduce((acc, r) => acc + r.weekly_total, 0);
    const totalDaily = ratios.reduce((acc, r) => acc + r.weekly_daily_count, 0);
    const totalPr = ratios.reduce((acc, r) => acc + r.weekly_pr_count, 0);
    const totalViews = ratios.reduce((acc, r) => acc + r.recent_views_total, 0);
    const avgCap =
      ratios.length > 0
        ? Math.round((ratios.reduce((acc, r) => acc + (r.pr_ratio_cap ?? 0.2), 0) / ratios.length) * 100)
        : 20;
    const ratioPct = totalWeekly > 0 ? Math.round((totalPr / totalWeekly) * 100) : 0;

    const healthList = data?.account_health ?? [];
    const healthyCount = healthList.filter(
      (h) => h.token_health === "healthy" && !h.circuit_open_until,
    ).length;

    return {
      totalWeekly,
      totalDaily,
      totalPr,
      totalViews,
      avgCap,
      ratioPct,
      healthyCount,
      totalAccounts: healthList.length,
    };
  }, [data]);

  const chartData = useMemo(() => {
    return (data?.daily_trends ?? []).map((pt: OverviewDailyTrendPoint) => ({
      ...pt,
      label: formatShortDate(pt.date),
    }));
  }, [data]);

  const trendSummary = useMemo(() => {
    const pts = data?.daily_trends ?? [];
    return {
      published: pts.reduce((s, p) => s + p.published_count, 0),
      views: pts.reduce((s, p) => s + p.views, 0),
      engagement: pts.reduce((s, p) => s + p.engagement, 0),
      followersDelta: pts.reduce((s, p) => s + p.followers_delta, 0),
    };
  }, [data]);

  const nextScheduleTime = data?.today_tomorrow_schedule?.[0]?.scheduled_at
    ? formatScheduleTime(data.today_tomorrow_schedule[0].scheduled_at)
    : null;

  return (
    <main className="mx-auto max-w-[1440px] space-y-6 p-4 sm:p-6">
      {/* Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-foreground">{t("今日概览", "Today's Overview")}</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              `优先处理待审稿件与异常告警，实时追踪账号健康状态、PR 配比与近 ${trendDays} 天表现趋势`,
              `Prioritize pending reviews and alerts; track account health, PR ratio, and ${trendDays}-day performance trends`,
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link href="/studio">
              <PenLine className="h-4 w-4" aria-hidden="true" />
              {t("去创作", "New Draft")}
            </Link>
          </Button>
          <Button size="sm" asChild>
            <Link href="/review">
              <ClipboardCheck className="h-4 w-4" aria-hidden="true" />
              {t("开始审核", "Review Desk")}
              {(data?.pending_review_count ?? 0) > 0 && (
                <span className="ml-1 rounded-full bg-white/20 px-1.5 py-0.2 font-mono text-xs">
                  {data?.pending_review_count}
                </span>
              )}
            </Link>
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void refetch()}
            disabled={isFetching}
          >
            <RefreshCw
              className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            {isFetching ? t("刷新中…", "Refreshing…") : t("刷新", "Refresh")}
          </Button>
        </div>
      </div>

      {/* Onboarding Checklist Banner (auto-hides once all steps complete) */}
      <OnboardingBanner />

      {/* KPI Action Cards */}
      <section aria-label={t("今日核心待办", "Today's KPIs")} className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Link
          href="/review"
          className="group rounded-lg border border-border bg-white p-5 shadow-sm transition hover:border-primary/60 hover:shadow"
        >
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-muted-foreground">{t("待审核稿件", "Pending Review")}</span>
            <span className="rounded-md bg-primary/10 p-2 text-primary">
              <ClipboardCheck className="h-4 w-4" aria-hidden="true" />
            </span>
          </div>
          {isLoading ? (
            <div className="mt-3 h-8 w-16 animate-pulse rounded bg-muted" />
          ) : (
            <p className="mt-2 font-mono text-3xl font-bold text-primary">
              {data?.pending_review_count ?? 0}
            </p>
          )}
          <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
            <span>
              {(data?.pending_review_count ?? 0) > 0
                ? t("有稿件等待确认", "Drafts awaiting decision")
                : t("已全部清空", "All caught up")}
            </span>
            <span className="inline-flex items-center gap-0.5 font-medium text-primary group-hover:translate-x-0.5 transition">
              {t("去处理", "Review")} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
          </div>
        </Link>

        <Link
          href="/schedule"
          className="group rounded-lg border border-border bg-white p-5 shadow-sm transition hover:border-primary/60 hover:shadow"
        >
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-muted-foreground">{t("今明待发排期", "Upcoming Schedule")}</span>
            <span className="rounded-md bg-sky-50 p-2 text-sky-600">
              <CalendarClock className="h-4 w-4" aria-hidden="true" />
            </span>
          </div>
          {isLoading ? (
            <div className="mt-3 h-8 w-16 animate-pulse rounded bg-muted" />
          ) : (
            <p className="mt-2 font-mono text-3xl font-bold text-foreground">
              {data?.today_tomorrow_schedule.length ?? 0}
            </p>
          )}
          <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
            <span>
              {nextScheduleTime ? t(`下一篇 ${nextScheduleTime}`, `Next ${nextScheduleTime}`) : t("今明暂无待发", "None scheduled")}
            </span>
            <span className="inline-flex items-center gap-0.5 font-medium text-primary group-hover:translate-x-0.5 transition">
              {t("看日历", "Calendar")} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
          </div>
        </Link>

        <Link
          href="/inbox"
          className="group rounded-lg border border-border bg-white p-5 shadow-sm transition hover:border-primary/60 hover:shadow"
        >
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-muted-foreground">{t("待回复评论", "Pending Comments")}</span>
            <span className="rounded-md bg-amber-50 p-2 text-amber-600">
              <MessageSquareText className="h-4 w-4" aria-hidden="true" />
            </span>
          </div>
          {isLoading ? (
            <div className="mt-3 h-8 w-16 animate-pulse rounded bg-muted" />
          ) : (
            <p className="mt-2 font-mono text-3xl font-bold text-amber-600">
              {data?.pending_comments_count ?? 0}
            </p>
          )}
          <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
            <span>
              {(data?.pending_comments_count ?? 0) > 0
                ? t("含 AI 回复草稿待确认", "Includes AI reply drafts")
                : t("暂无未回复评论", "Inbox zero")}
            </span>
            <span className="inline-flex items-center gap-0.5 font-medium text-primary group-hover:translate-x-0.5 transition">
              {t("去回复", "Inbox")} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
          </div>
        </Link>

        <Link
          href="/insights/posts"
          className="group rounded-lg border border-border bg-white p-5 shadow-sm transition hover:border-primary/60 hover:shadow"
        >
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-muted-foreground">{t("累计已发布", "Total Published")}</span>
            <span className="rounded-md bg-emerald-50 p-2 text-emerald-600">
              <Send className="h-4 w-4" aria-hidden="true" />
            </span>
          </div>
          {isLoading ? (
            <div className="mt-3 h-8 w-16 animate-pulse rounded bg-muted" />
          ) : (
            <p className="mt-2 font-mono text-3xl font-bold text-emerald-700">
              {data?.published_total_count ?? 0}
            </p>
          )}
          <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
            <span>{t(`累计浏览 ${totals.totalViews.toLocaleString()}`, `${totals.totalViews.toLocaleString()} views`)}</span>
            <span className="inline-flex items-center gap-0.5 font-medium text-primary group-hover:translate-x-0.5 transition">
              {t("看复盘", "Insights")} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
          </div>
        </Link>
      </section>

      {/* High-Priority Alerts */}
      {(data?.alerts.length ?? 0) > 0 && (
        <section
          aria-label="账号与发布告警"
          className="rounded-lg border border-rose-200 bg-rose-50/70 p-4"
        >
          <div className="mb-2.5 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-bold text-rose-900">
              <AlertTriangle className="h-4 w-4 text-rose-600" aria-hidden="true" />
              需要立即处理的异常告警（{data!.alerts.length}）
            </h2>
            <Link
              href="/settings/integrations"
              className="text-xs font-medium text-rose-700 hover:underline"
            >
              前往集成与诊断 →
            </Link>
          </div>
          <ul className="space-y-2">
            {data!.alerts.map((a, idx) => (
              <li
                key={idx}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-rose-200/80 bg-white px-3.5 py-2.5 text-sm text-foreground"
              >
                <div className="flex items-center gap-2.5">
                  <Badge tone={a.severity === "error" ? "danger" : "warning"}>
                    {ALERT_CATEGORY_LABELS[a.category] ?? a.category}
                  </Badge>
                  <span>{a.message}</span>
                </div>
                <Link
                  href={a.category === "TOKEN_EXPIRING" ? "/settings/accounts" : "/schedule"}
                  className="text-xs font-semibold text-primary hover:underline"
                >
                  {a.category === "TOKEN_EXPIRING" ? "更新授权" : "查看排期"}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Account Health Wall */}
      <section
        aria-label="账号健康墙"
        className="rounded-lg border border-border bg-white p-5 shadow-sm"
      >
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-2 text-base font-bold text-foreground">
              <HeartPulse className="h-4 w-4 text-primary" aria-hidden="true" />
              {t("账号健康墙", "Account Health Wall")}
            </h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {t(
                "监控授权有效期、权限保活、24 小时发帖安全配额与 429 限流熔断状态",
                "Monitor OAuth expiry, permission keepalive, 24h publish quota, and 429 circuit breakers",
              )}
            </p>
          </div>
          <div className="flex items-center gap-3 text-xs">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-muted px-3 py-1 font-medium text-foreground">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
              健康 {totals.healthyCount} / {totals.totalAccounts}
            </span>
            <Link
              href="/settings/accounts"
              className="font-medium text-primary hover:underline"
            >
              管理账号 →
            </Link>
          </div>
        </div>

        {isLoading ? (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {[1, 2, 3].map((n) => (
              <div key={n} className="h-44 animate-pulse rounded-lg border border-border bg-muted/40" />
            ))}
          </div>
        ) : (data?.account_health.length ?? 0) === 0 ? (
          <div className="rounded-md border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
            尚未配置 Threads 账号。{" "}
            <Link href="/settings/accounts" className="font-semibold text-primary hover:underline">
              前往添加账号
            </Link>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {data!.account_health.map((acct) => {
              const tMeta = tokenHealthMeta(acct);
              const kMeta = keepaliveMeta(acct);
              const quotaPct = Math.min(
                100,
                Math.round((acct.published_last_24h / Math.max(1, acct.daily_quota_limit)) * 100),
              );
              const isCircuitOpen = Boolean(acct.circuit_open_until);

              return (
                <div
                  key={acct.account_id}
                  className={`rounded-lg border p-4 transition ${
                    isCircuitOpen || acct.token_health === "expired"
                      ? "border-rose-300 bg-rose-50/30"
                      : acct.token_health === "expiring"
                        ? "border-amber-200 bg-amber-50/20"
                        : "border-border bg-slate-50/40"
                  }`}
                >
                  {/* Account identity row */}
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary/10 font-bold text-primary">
                        {acct.display_name.slice(0, 1).toUpperCase()}
                      </div>
                      <div className="min-w-0">
                        <p className="truncate text-sm font-bold text-foreground">
                          {formatHandle(acct.handle)}
                        </p>
                        <p className="truncate text-xs text-muted-foreground">
                          {acct.display_name} · {acct.timezone}
                        </p>
                      </div>
                    </div>
                    <Badge tone={acct.role === "PR号" ? "pr" : "muted"}>
                      {acct.role}
                    </Badge>
                  </div>

                  {/* 4 Health Metrics */}
                  <div className="mt-3.5 grid grid-cols-2 gap-2.5 text-xs">
                    {/* 1. Token validity */}
                    <div className="rounded-md border border-border/70 bg-white p-2.5">
                      <p className="flex items-center gap-1 text-muted-foreground">
                        <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
                        授权凭证
                      </p>
                      <span
                        className={`mt-1.5 inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium ${tMeta.className}`}
                      >
                        <span className={`h-1.5 w-1.5 rounded-full ${tMeta.dot}`} />
                        {tMeta.label}
                      </span>
                    </div>

                    {/* 2. Keepalive / Permission check */}
                    <div className="rounded-md border border-border/70 bg-white p-2.5">
                      <p className="flex items-center gap-1 text-muted-foreground">
                        <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                        保活状态
                      </p>
                      <p className={`mt-1.5 font-medium ${kMeta.className}`}>
                        {kMeta.label}
                      </p>
                    </div>

                    {/* 3. 24h Quota */}
                    <div className="rounded-md border border-border/70 bg-white p-2.5">
                      <div className="flex items-center justify-between text-muted-foreground">
                        <span>24h 配额</span>
                        <span className="font-mono font-semibold text-foreground">
                          {acct.published_last_24h}/{acct.daily_quota_limit}
                        </span>
                      </div>
                      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-muted">
                        <div
                          className={`h-full transition-all ${
                            quotaPct >= 80
                              ? "bg-rose-500"
                              : quotaPct >= 50
                                ? "bg-amber-500"
                                : "bg-primary"
                          }`}
                          style={{ width: `${Math.max(quotaPct, acct.published_last_24h > 0 ? 6 : 0)}%` }}
                        />
                      </div>
                    </div>

                    {/* 4. Circuit breaker & 7d failures */}
                    <div className="rounded-md border border-border/70 bg-white p-2.5">
                      <p className="flex items-center gap-1 text-muted-foreground">
                        {isCircuitOpen ? (
                          <ShieldAlert className="h-3.5 w-3.5 text-rose-600" aria-hidden="true" />
                        ) : (
                          <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
                        )}
                        熔断保护
                      </p>
                      {isCircuitOpen ? (
                        <p className="mt-1.5 font-semibold text-rose-700">
                          熔断中 · 至 {formatScheduleTime(acct.circuit_open_until!)}
                        </p>
                      ) : (
                        <p className="mt-1.5 text-emerald-700 font-medium">
                          正常
                          {acct.failed_tasks_7d > 0 && (
                            <span className="ml-1.5 text-rose-600">
                              （近7日失败 {acct.failed_tasks_7d}）
                            </span>
                          )}
                        </p>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Trends Chart (8 cols) + PR Ratio Gauge (4 cols) */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Recharts 7/30d Trend Panel */}
        <section
          aria-label="内容与互动趋势"
          className="rounded-lg border border-border bg-white p-5 shadow-sm lg:col-span-8"
        >
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-base font-bold text-foreground">
                <TrendingUp className="h-4 w-4 text-primary" aria-hidden="true" />
                {t(`近 ${trendDays} 天运营趋势`, `Last ${trendDays} Days Trends`)}
              </h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                期间已发 <span className="font-mono font-semibold text-foreground">{trendSummary.published}</span> 篇 ·
                累计浏览 <span className="font-mono font-semibold text-foreground">{trendSummary.views.toLocaleString()}</span> ·
                互动 <span className="font-mono font-semibold text-foreground">{trendSummary.engagement.toLocaleString()}</span> ·
                净增粉{" "}
                <span
                  className={`font-mono font-semibold ${
                    trendSummary.followersDelta >= 0 ? "text-emerald-700" : "text-rose-600"
                  }`}
                >
                  {trendSummary.followersDelta >= 0
                    ? `+${trendSummary.followersDelta}`
                    : trendSummary.followersDelta}
                </span>
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {/* Metric switch */}
              <div className="inline-flex rounded-md border border-border bg-muted/60 p-0.5 text-xs">
                <button
                  type="button"
                  onClick={() => setChartTab("publish_views")}
                  className={`rounded px-2.5 py-1 font-medium transition ${
                    chartTab === "publish_views"
                      ? "bg-white text-foreground shadow-sm"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  发布与浏览
                </button>
                <button
                  type="button"
                  onClick={() => setChartTab("engage_growth")}
                  className={`rounded px-2.5 py-1 font-medium transition ${
                    chartTab === "engage_growth"
                      ? "bg-white text-foreground shadow-sm"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  互动与涨粉
                </button>
              </div>

              {/* 7d / 30d toggle */}
              <div className="inline-flex rounded-md border border-border bg-muted/60 p-0.5 text-xs">
                <button
                  type="button"
                  onClick={() => setTrendDays(7)}
                  className={`rounded px-2.5 py-1 font-medium transition ${
                    trendDays === 7
                      ? "bg-primary text-white shadow-sm"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  7 天
                </button>
                <button
                  type="button"
                  onClick={() => setTrendDays(30)}
                  className={`rounded px-2.5 py-1 font-medium transition ${
                    trendDays === 30
                      ? "bg-primary text-white shadow-sm"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  30 天
                </button>
              </div>
            </div>
          </div>

          <div className="h-[290px] w-full">
            {isLoading ? (
              <div className="h-full w-full animate-pulse rounded-md bg-muted/40" />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                {chartTab === "publish_views" ? (
                  <ComposedChart
                    data={chartData}
                    margin={{ top: 8, right: 12, left: 0, bottom: 0 }}
                  >
                    <defs>
                      <linearGradient id="viewsGradient" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.22} />
                        <stop offset="95%" stopColor="#4f46e5" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis
                      dataKey="label"
                      tick={{ fontSize: 12, fill: "#64748b" }}
                      axisLine={{ stroke: "#e2e8f0" }}
                      tickLine={false}
                      interval={trendDays === 30 ? 4 : 0}
                    />
                    <YAxis
                      yAxisId="left"
                      allowDecimals={false}
                      tick={{ fontSize: 12, fill: "#64748b" }}
                      axisLine={false}
                      tickLine={false}
                      width={32}
                    />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      allowDecimals={false}
                      tick={{ fontSize: 12, fill: "#64748b" }}
                      axisLine={false}
                      tickLine={false}
                      width={44}
                    />
                    <Tooltip content={<TrendTooltip />} />
                    <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
                    <Bar
                      yAxisId="left"
                      dataKey="daily_count"
                      name="日常贴"
                      stackId="posts"
                      fill="#10b981"
                      radius={[0, 0, 0, 0]}
                      maxBarSize={22}
                    />
                    <Bar
                      yAxisId="left"
                      dataKey="pr_count"
                      name="PR 贴"
                      stackId="posts"
                      fill="#9333ea"
                      radius={[4, 4, 0, 0]}
                      maxBarSize={22}
                    />
                    <Area
                      yAxisId="right"
                      type="monotone"
                      dataKey="views"
                      name="浏览量"
                      stroke="#4f46e5"
                      strokeWidth={2}
                      fill="url(#viewsGradient)"
                    />
                  </ComposedChart>
                ) : (
                  <ComposedChart
                    data={chartData}
                    margin={{ top: 8, right: 12, left: 0, bottom: 0 }}
                  >
                    <defs>
                      <linearGradient id="engageGradient" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#0ea5e9" stopOpacity={0.25} />
                        <stop offset="95%" stopColor="#0ea5e9" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis
                      dataKey="label"
                      tick={{ fontSize: 12, fill: "#64748b" }}
                      axisLine={{ stroke: "#e2e8f0" }}
                      tickLine={false}
                      interval={trendDays === 30 ? 4 : 0}
                    />
                    <YAxis
                      yAxisId="left"
                      allowDecimals={false}
                      tick={{ fontSize: 12, fill: "#64748b" }}
                      axisLine={false}
                      tickLine={false}
                      width={36}
                    />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      allowDecimals={false}
                      tick={{ fontSize: 12, fill: "#64748b" }}
                      axisLine={false}
                      tickLine={false}
                      width={36}
                    />
                    <Tooltip content={<TrendTooltip />} />
                    <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
                    <Area
                      yAxisId="left"
                      type="monotone"
                      dataKey="engagement"
                      name="总互动量"
                      stroke="#0ea5e9"
                      strokeWidth={2}
                      fill="url(#engageGradient)"
                    />
                    <Bar
                      yAxisId="right"
                      dataKey="followers_delta"
                      name="净增粉丝"
                      fill="#10b981"
                      radius={[4, 4, 0, 0]}
                      maxBarSize={22}
                    />
                  </ComposedChart>
                )}
              </ResponsiveContainer>
            )}
          </div>
        </section>

        {/* PR Ratio Gauge Panel */}
        <section
          aria-label="本周 PR 占比仪表盘"
          className="flex flex-col justify-between rounded-lg border border-border bg-white p-5 shadow-sm lg:col-span-4"
        >
          <div>
            <h2 className="text-base font-bold text-foreground">{t("本周 PR 占比监控", "Weekly PR Ratio")}</h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {t("保持日常内容为主，避免账号被判定为营销号", "Keep daily posts primary to avoid spam signals")}
            </p>
          </div>

          <div className="my-3">
            <PrRatioGauge
              ratioPct={totals.ratioPct}
              capPct={totals.avgCap}
              dailyCount={totals.totalDaily}
              prCount={totals.totalPr}
            />
          </div>

          {/* Per-account compact PR breakdown */}
          <div className="space-y-2.5 border-t border-border pt-3">
            <p className="text-xs font-semibold text-muted-foreground">分账号本周占比</p>
            {(data?.account_ratios ?? []).length === 0 ? (
              <p className="text-xs text-muted-foreground">暂无账号数据</p>
            ) : (
              <div className="max-h-36 space-y-2 overflow-y-auto pr-1">
                {data!.account_ratios.map((acct) => {
                  const pct = Math.round(acct.weekly_pr_ratio * 100);
                  const capPct = Math.round((acct.pr_ratio_cap ?? 0.2) * 100);
                  const overCap = acct.weekly_total > 0 && pct > capPct;
                  return (
                    <div key={acct.account_id} className="space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="truncate font-medium text-foreground">
                          {formatHandle(acct.handle)}
                        </span>
                        <span className="font-mono text-muted-foreground">
                          <span className={overCap ? "font-bold text-rose-600" : "font-semibold text-foreground"}>
                            {pct}%
                          </span>{" "}
                          / 上限 {capPct}% ({acct.weekly_pr_count}/{acct.weekly_total})
                        </span>
                      </div>
                      <div className="relative h-2 w-full overflow-hidden rounded-full bg-muted">
                        <div
                          className={`h-full transition-all ${
                            overCap ? "bg-rose-500" : "bg-accent-pr"
                          }`}
                          style={{ width: `${Math.min(100, pct)}%` }}
                        />
                        <div
                          className="absolute top-0 bottom-0 w-0.5 bg-foreground/70"
                          style={{ left: `${Math.min(98, capPct)}%` }}
                          title={`上限 ${capPct}%`}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </section>
      </div>

      {/* Bottom 2-column: Schedule + Top Posts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="rounded-lg border border-border bg-white p-5 shadow-sm">
          <div className="mb-3.5 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-bold text-foreground">
              <CalendarClock className="h-4 w-4 text-primary" aria-hidden="true" />
              {t("今日与明日待发排期", "Today & Tomorrow Schedule")}
            </h2>
            <Link href="/schedule" className="text-xs font-medium text-primary hover:underline">
              {t("进入排期日历 →", "Open Schedule →")}
            </Link>
          </div>
          {(data?.today_tomorrow_schedule.length ?? 0) === 0 ? (
            <div className="rounded-md border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
              今明两天暂无待发排期。可在{" "}
              <Link href="/review" className="font-semibold text-primary hover:underline">
                待审核
              </Link>{" "}
              中通过稿件并一键排期。
            </div>
          ) : (
            <div className="space-y-2.5">
              {data!.today_tomorrow_schedule.map((item) => (
                <div
                  key={item.task_id}
                  className="rounded-md border border-border bg-slate-50/60 p-3.5 transition hover:border-primary/40"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-foreground">
                        {formatHandle(item.account_handle)}
                      </span>
                      <Badge tone={item.post_type === "PR贴" ? "pr" : "muted"}>
                        {item.post_type || "日常贴"}
                      </Badge>
                      {item.genre && (
                        <span className="text-xs text-muted-foreground">
                          {GENRE_LABELS[item.genre] ?? item.genre}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge dict={PUBLISH_STATUS} value={item.status} />
                      <span className="font-mono text-xs text-muted-foreground">
                        {formatScheduleTime(item.scheduled_at)}
                      </span>
                    </div>
                  </div>
                  <p className="mt-2 line-clamp-2 text-sm text-slate-600">{item.body_preview}</p>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-lg border border-border bg-white p-5 shadow-sm">
          <div className="mb-3.5 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-bold text-foreground">
              <Flame className="h-4 w-4 text-amber-500" aria-hidden="true" />
              {t("近期热门帖子（按浏览量）", "Top Posts by Views")}
            </h2>
            <Link href="/insights/posts" className="text-xs font-medium text-primary hover:underline">
              {t("查看全部复盘 →", "View All Insights →")}
            </Link>
          </div>
          {(data?.top_posts_by_views.length ?? 0) === 0 ? (
            <div className="rounded-md border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
              暂无已发布帖子数据。发布并回收互动指标后，热门帖子将自动出现在此处。
            </div>
          ) : (
            <div className="space-y-2.5">
              {data!.top_posts_by_views.map((p) => (
                <div
                  key={p.publish_task_id}
                  className="rounded-md border border-border bg-slate-50/60 p-3.5 transition hover:border-primary/40"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-foreground">
                        {formatHandle(p.account_handle)}
                      </span>
                      <Badge tone={p.post_type === "PR贴" ? "pr" : "muted"}>
                        {p.post_type || "日常贴"}
                      </Badge>
                    </div>
                    <div className="flex items-center gap-2 font-mono text-xs">
                      <span className="font-bold text-primary">
                        {(p.views ?? 0).toLocaleString()} 浏览
                      </span>
                      <span className="text-muted-foreground">· {p.engagement} 互动</span>
                      {p.views_median_ratio !== null ? (
                        <Badge tone="info">{p.views_median_ratio}x 中位数</Badge>
                      ) : (
                        <Badge tone="muted">样本不足</Badge>
                      )}
                    </div>
                  </div>
                  <p className="mt-2 line-clamp-2 text-sm text-slate-600">{p.body}</p>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
