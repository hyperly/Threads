"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import {
  AlertTriangle,
  Bell,
  CalendarClock,
  CheckCircle2,
  CheckSquare,
  Inbox,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { fetchOverviewDashboard } from "@/lib/api";
import { useLocale } from "@/lib/i18n/locale";

export function NotificationCenter() {
  const { t } = useLocale();

  const { data } = useQuery({
    queryKey: ["overview", 7],
    queryFn: () => fetchOverviewDashboard(7),
    staleTime: 30_000,
    retry: false,
  });

  const alerts = data?.alerts ?? [];
  const pendingReview = data?.pending_review_count ?? 0;
  const pendingComments = data?.pending_comments_count ?? 0;
  const upcomingCount = data?.today_tomorrow_schedule?.length ?? 0;
  const urgentCount = alerts.length;
  const hasAnyBadge = urgentCount > 0 || pendingReview > 0 || pendingComments > 0;

  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          aria-label={t("打开通知中心", "Open notifications")}
          title={t("通知与待办提醒", "Notifications & alerts")}
          className="relative inline-flex items-center justify-center rounded-md border border-border bg-white p-1.5 text-muted-foreground transition hover:bg-muted hover:text-foreground"
        >
          <Bell className="h-3.5 w-3.5" aria-hidden="true" />
          {urgentCount > 0 ? (
            <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-danger px-1 font-mono text-[10px] font-bold text-white">
              {urgentCount > 9 ? "9+" : urgentCount}
            </span>
          ) : hasAnyBadge ? (
            <span className="absolute right-1 top-1 h-2 w-2 rounded-full bg-primary" />
          ) : null}
        </button>
      </DropdownMenu.Trigger>

      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={6}
          className="z-50 w-80 max-w-[92vw] rounded-lg border border-border bg-white p-2 shadow-md"
        >
          <div className="flex items-center justify-between border-b border-border px-2.5 pb-2 pt-1">
            <span className="text-xs font-bold text-foreground">
              {t("通知与待办中心", "Notifications")}
            </span>
            {urgentCount > 0 ? (
              <Badge tone="danger">{urgentCount} 项告警</Badge>
            ) : (
              <Badge tone="success">运行平稳</Badge>
            )}
          </div>

          {/* Alerts Section */}
          <div className="max-h-56 space-y-1.5 overflow-y-auto py-2">
            {alerts.length === 0 ? (
              <div className="flex items-center gap-2 rounded-md bg-emerald-50/70 px-2.5 py-2 text-xs text-emerald-800">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
                <span>{t("当前无账号授权或发布异常告警", "No active system alerts")}</span>
              </div>
            ) : (
              alerts.slice(0, 5).map((a, idx) => (
                <DropdownMenu.Item key={idx} asChild>
                  <Link
                    href={a.category === "TOKEN_EXPIRING" ? "/settings/accounts" : "/schedule"}
                    className="flex items-start gap-2 rounded-md border border-rose-200/70 bg-rose-50/60 p-2 text-xs text-rose-900 outline-none hover:bg-rose-50"
                  >
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-600" aria-hidden="true" />
                    <span className="line-clamp-2">{a.message}</span>
                  </Link>
                </DropdownMenu.Item>
              ))
            )}
          </div>

          {/* Actionable To-do Counters */}
          <DropdownMenu.Separator className="my-1 h-px bg-border" />
          <div className="space-y-1 py-1 text-xs">
            <DropdownMenu.Item asChild>
              <Link
                href="/review"
                className="flex items-center justify-between rounded-md px-2.5 py-2 outline-none hover:bg-muted"
              >
                <span className="flex items-center gap-2 text-foreground">
                  <CheckSquare className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                  {t("待审核候选稿件", "Pending reviews")}
                </span>
                <span className="font-mono font-bold text-primary">{pendingReview}</span>
              </Link>
            </DropdownMenu.Item>

            <DropdownMenu.Item asChild>
              <Link
                href="/inbox"
                className="flex items-center justify-between rounded-md px-2.5 py-2 outline-none hover:bg-muted"
              >
                <span className="flex items-center gap-2 text-foreground">
                  <Inbox className="h-3.5 w-3.5 text-amber-600" aria-hidden="true" />
                  {t("待回复读者评论", "Pending comments")}
                </span>
                <span className="font-mono font-bold text-amber-600">{pendingComments}</span>
              </Link>
            </DropdownMenu.Item>

            <DropdownMenu.Item asChild>
              <Link
                href="/schedule"
                className="flex items-center justify-between rounded-md px-2.5 py-2 outline-none hover:bg-muted"
              >
                <span className="flex items-center gap-2 text-foreground">
                  <CalendarClock className="h-3.5 w-3.5 text-sky-600" aria-hidden="true" />
                  {t("今明待发排期", "Upcoming schedule")}
                </span>
                <span className="font-mono font-bold text-foreground">{upcomingCount}</span>
              </Link>
            </DropdownMenu.Item>
          </div>

          <DropdownMenu.Separator className="my-1 h-px bg-border" />
          <DropdownMenu.Item asChild>
            <Link
              href="/"
              className="block rounded-md px-2.5 py-1.5 text-center text-xs font-semibold text-primary outline-none hover:bg-muted"
            >
              {t("查看今日概览 →", "View Today Overview →")}
            </Link>
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
