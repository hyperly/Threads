"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  Plug,
  RefreshCw,
  ScrollText,
  Search,
  Send,
  ShieldAlert,
  Tag,
  Users,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { AuditCategory, AuditLogItem, fetchAuditLogs } from "@/lib/api";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";

type FilterCat = "all" | AuditCategory;

const CATEGORY_META: Record<
  AuditCategory,
  { label: string; icon: typeof BookOpen; tone: "default" | "info" | "success" | "warning" | "danger" | "muted" | "pr" }
> = {
  case: { label: "案例变更", icon: BookOpen, tone: "info" },
  brand: { label: "品牌版本", icon: Tag, tone: "pr" },
  publish: { label: "发布与删帖", icon: Send, tone: "success" },
  selftest: { label: "接口诊断", icon: Plug, tone: "warning" },
  user: { label: "成员与登录", icon: Users, tone: "default" },
};

const STATUS_TONE: Record<AuditLogItem["status"], "success" | "warning" | "danger" | "info"> = {
  success: "success",
  warning: "warning",
  error: "danger",
  info: "info",
};

const STATUS_LABEL: Record<AuditLogItem["status"], string> = {
  success: "成功",
  warning: "注意",
  error: "失败",
  info: "记录",
};

function fmtTs(iso: string) {
  return new Date(iso).toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

export default function AuditView() {
  const { t } = useLocale();
  const [category, setCategory] = useState<FilterCat>("all");
  const [searchText, setSearchText] = useState("");
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const { data, isLoading, isFetching, error, refetch } = useQuery({
    queryKey: ["audit-logs", category, searchText],
    queryFn: () => fetchAuditLogs({ category, q: searchText || undefined, limit: 150 }),
    staleTime: 15_000,
    retry: false,
  });

  const isForbidden = error instanceof ApiError && error.status === 403;
  const counts = data?.counts_by_category ?? {};

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <ScrollText className="h-5 w-5 text-primary" aria-hidden="true" />
            {t("全站审计日志", "Global Audit Logs")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "按时间倒序汇总案例准入修改、品牌版本变更、发帖/删帖结果、接口诊断与成员账号安全事件",
              "Unified chronological audit trail across case edits, brand versions, publish outcomes, diagnostics, and RBAC",
            )}
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void refetch()} disabled={isFetching}>
          <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
          {isFetching ? t("刷新中…", "Refreshing…") : t("刷新日志", "Refresh Logs")}
        </Button>
      </div>

      {isForbidden ? (
        <section className="rounded-lg border border-amber-200 bg-amber-50/70 p-8 text-center">
          <ShieldAlert className="mx-auto mb-2 h-8 w-8 text-amber-600" aria-hidden="true" />
          <h2 className="text-base font-bold text-amber-950">仅管理员可查看全站审计日志</h2>
          <p className="mt-1 text-sm text-amber-800">
            请联系管理员在「成员与权限」中为您分配管理员角色，或切换管理员账号登录。
          </p>
        </section>
      ) : (
        <>
          {/* Filter Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-white p-4 shadow-sm">
            <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="审计事件分类">
              {(
                [
                  { key: "all", label: "全部" },
                  { key: "case", label: "案例变更" },
                  { key: "brand", label: "品牌版本" },
                  { key: "publish", label: "发布与删帖" },
                  { key: "selftest", label: "接口诊断" },
                  { key: "user", label: "成员与登录" },
                ] as const
              ).map((tab) => {
                const active = category === tab.key;
                const count = counts[tab.key];
                return (
                  <button
                    key={tab.key}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setCategory(tab.key)}
                    className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                      active
                        ? "bg-primary text-primary-foreground shadow-sm"
                        : "text-muted-foreground hover:bg-muted hover:text-foreground"
                    }`}
                  >
                    <span>{tab.label}</span>
                    {typeof count === "number" && (
                      <span
                        className={`rounded-full px-1.5 font-mono text-xs ${
                          active ? "bg-white/20 text-white" : "bg-muted text-foreground"
                        }`}
                      >
                        {count}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            <div className="relative min-w-[220px] flex-1 max-w-xs">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
              <input
                type="text"
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                placeholder="搜索摘要、对象或操作人…"
                aria-label="搜索审计日志"
                className="h-9 w-full rounded-md border border-border bg-white pl-9 pr-3 text-xs focus:border-primary focus:outline-none"
              />
            </div>
          </div>

          {error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
              加载审计日志失败：{errorMessage(error)}
            </div>
          )}

          {/* Audit Table */}
          <section className="overflow-hidden rounded-lg border border-border bg-white shadow-sm">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-border bg-muted/70 text-xs text-muted-foreground">
                  <tr>
                    <th className="w-8 px-3 py-3" />
                    <th className="px-3 py-3 font-semibold">时间</th>
                    <th className="px-3 py-3 font-semibold">模块</th>
                    <th className="px-3 py-3 font-semibold">结果</th>
                    <th className="px-3 py-3 font-semibold">操作对象</th>
                    <th className="px-3 py-3 font-semibold">事件摘要</th>
                    <th className="px-3 py-3 font-semibold">操作人</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/80">
                  {isLoading ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-10 text-center text-sm text-muted-foreground">
                        正在加载全站审计日志…
                      </td>
                    </tr>
                  ) : (data?.items.length ?? 0) === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-10 text-center text-sm text-muted-foreground">
                        当前筛选条件下暂无审计记录。
                      </td>
                    </tr>
                  ) : (
                    data!.items.map((item) => {
                      const cMeta = CATEGORY_META[item.category];
                      const CatIcon = cMeta.icon;
                      const expanded = Boolean(expandedIds[item.id]);
                      const hasDetail = Object.keys(item.detail || {}).length > 0;

                      return (
                        <tr key={item.id} className="group hover:bg-muted/30">
                          <td className="px-3 py-3 align-top">
                            {hasDetail && (
                              <button
                                type="button"
                                aria-label={expanded ? "收起详情" : "展开详情"}
                                onClick={() => toggleExpand(item.id)}
                                className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                              >
                                {expanded ? (
                                  <ChevronDown className="h-4 w-4" />
                                ) : (
                                  <ChevronRight className="h-4 w-4" />
                                )}
                              </button>
                            )}
                          </td>
                          <td className="whitespace-nowrap px-3 py-3 align-top font-mono text-xs text-muted-foreground">
                            {fmtTs(item.created_at)}
                          </td>
                          <td className="whitespace-nowrap px-3 py-3 align-top">
                            <Badge tone={cMeta.tone}>
                              <CatIcon className="h-3 w-3" aria-hidden="true" />
                              {cMeta.label}
                            </Badge>
                          </td>
                          <td className="whitespace-nowrap px-3 py-3 align-top">
                            <Badge tone={STATUS_TONE[item.status]}>{STATUS_LABEL[item.status]}</Badge>
                          </td>
                          <td className="whitespace-nowrap px-3 py-3 align-top font-mono text-xs font-medium text-foreground">
                            {item.target}
                          </td>
                          <td className="px-3 py-3 align-top">
                            <p className="text-sm text-foreground">{item.summary}</p>
                            {expanded && hasDetail && (
                              <pre className="mt-2 max-w-xl overflow-x-auto rounded-md border border-border bg-muted/60 p-2.5 font-mono text-xs text-foreground">
                                {JSON.stringify(item.detail, null, 2)}
                              </pre>
                            )}
                          </td>
                          <td className="whitespace-nowrap px-3 py-3 align-top text-xs text-muted-foreground">
                            {item.operator}
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </main>
  );
}
