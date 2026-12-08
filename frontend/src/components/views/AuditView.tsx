"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  Download,
  Lock,
  Plug,
  RefreshCw,
  ScrollText,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  Tag,
  Users,
} from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  AuditCategory,
  AuditLogItem,
  downloadAuditEventsCsv,
  fetchAuditLogs,
  fetchStructuredAuditEvents,
} from "@/lib/api";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";

type FilterCat = "all" | AuditCategory;
type AuditMode = "immutable" | "aggregated";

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

const STATUS_TONE: Record<string, "success" | "warning" | "danger" | "info"> = {
  success: "success",
  warning: "warning",
  error: "danger",
  info: "info",
};

const STATUS_LABEL: Record<string, string> = {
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
  const [mode, setMode] = useState<AuditMode>("immutable");
  const [exportingCsv, setExportingCsv] = useState(false);

  // Immutable v2 filters
  const [actorFilter, setActorFilter] = useState("");
  const [resourceFilter, setResourceFilter] = useState("");
  const [actionFilter, setActionFilter] = useState("");

  // Aggregated legacy filters
  const [category, setCategory] = useState<FilterCat>("all");
  const [searchText, setSearchText] = useState("");
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const eventsQuery = useQuery({
    queryKey: ["audit-events-v2", actorFilter, resourceFilter, actionFilter],
    queryFn: () =>
      fetchStructuredAuditEvents({
        actor: actorFilter.trim() || undefined,
        resource_type: resourceFilter.trim() || undefined,
        action: actionFilter.trim() || undefined,
        limit: 100,
      }),
    enabled: mode === "immutable",
    staleTime: 15_000,
    retry: false,
  });

  const legacyQuery = useQuery({
    queryKey: ["audit-logs", category, searchText],
    queryFn: () => fetchAuditLogs({ category, q: searchText || undefined, limit: 150 }),
    enabled: mode === "aggregated",
    staleTime: 15_000,
    retry: false,
  });

  const activeError = mode === "immutable" ? eventsQuery.error : legacyQuery.error;
  const isForbidden = activeError instanceof ApiError && activeError.status === 403;
  const isFetching = mode === "immutable" ? eventsQuery.isFetching : legacyQuery.isFetching;
  const counts = legacyQuery.data?.counts_by_category ?? {};

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleExportCsv = async () => {
    setExportingCsv(true);
    try {
      const csv = await downloadAuditEventsCsv(1000);
      const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `audit-events-${new Date().toISOString().slice(0, 10)}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast.success(t("已导出 SIEM 防篡改审计 CSV（含公式注入防护）", "Exported immutable audit events CSV"));
    } catch (err) {
      toast.error(t(`导出失败：${errorMessage(err)}`, `Export failed: ${errorMessage(err)}`));
    } finally {
      setExportingCsv(false);
    }
  };

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
              <ScrollText className="h-5 w-5 text-primary" aria-hidden="true" />
              {t("全站审计日志与 SIEM 合规导出", "Immutable Audit Logs & SIEM Export")}
            </h1>
            <Badge tone="success">
              <Lock className="mr-1 h-3 w-3" />
              {t("Append-Only 防篡改 + 自动脱敏", "Append-Only & Secret Redacted")}
            </Badge>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "底层由独立不可变 audit_logs 表驱动，自动脱敏密钥/Token，记录 IP、Request-ID 及修改前后 Diff，支持一键导出 SIEM CSV。",
              "Powered by append-only audit_logs with automatic secret redaction, before/after diffs, IP, Request-ID, and SIEM CSV export.",
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="default" size="sm" onClick={() => void handleExportCsv()} disabled={exportingCsv}>
            <Download className="mr-1.5 h-4 w-4" aria-hidden="true" />
            {exportingCsv ? t("导出中…", "Exporting…") : t("导出 SIEM 审计 CSV", "Export Audit CSV")}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void (mode === "immutable" ? eventsQuery.refetch() : legacyQuery.refetch())}
            disabled={isFetching}
          >
            <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
            {isFetching ? t("刷新中…", "Refreshing…") : t("刷新日志", "Refresh")}
          </Button>
        </div>
      </div>

      {/* Mode Switcher */}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setMode("immutable")}
          className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-2 text-xs font-semibold transition ${
            mode === "immutable"
              ? "bg-primary text-primary-foreground shadow-sm"
              : "border border-border bg-white text-muted-foreground hover:text-foreground"
          }`}
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          {t("防篡改安全审计流 (SaaS v2 · /audit/events)", "Immutable Security Events (SaaS v2)")}
        </button>
        <button
          type="button"
          onClick={() => setMode("aggregated")}
          className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-2 text-xs font-semibold transition ${
            mode === "aggregated"
              ? "bg-primary text-primary-foreground shadow-sm"
              : "border border-border bg-white text-muted-foreground hover:text-foreground"
          }`}
        >
          <ScrollText className="h-3.5 w-3.5" />
          {t("跨模块业务聚合视图 (/audit/logs)", "Aggregated Business Trail")}
        </button>
      </div>

      {isForbidden ? (
        <section className="rounded-lg border border-amber-200 bg-amber-50/70 p-8 text-center">
          <ShieldAlert className="mx-auto mb-2 h-8 w-8 text-amber-600" aria-hidden="true" />
          <h2 className="text-base font-bold text-amber-950">仅管理员 / 所有者可查看全站审计日志</h2>
          <p className="mt-1 text-sm text-amber-800">
            请联系管理员为您分配 audit:read 权限或管理员角色。
          </p>
        </section>
      ) : mode === "immutable" ? (
        <>
          {/* v2 Structured Filter Bar */}
          <div className="grid gap-3 rounded-lg border border-border bg-white p-4 shadow-sm sm:grid-cols-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
              <input
                type="text"
                value={actorFilter}
                onChange={(e) => setActorFilter(e.target.value)}
                placeholder={t("按操作人筛选（如 local-dev / admin）", "Filter by actor username...")}
                className="h-9 w-full rounded-md border border-border bg-white pl-9 pr-3 text-xs focus:border-primary focus:outline-none"
              />
            </div>
            <select
              value={resourceFilter}
              onChange={(e) => setResourceFilter(e.target.value)}
              className="h-9 rounded-md border border-border bg-white px-3 text-xs"
            >
              <option value="">{t("全部资源类型", "All Resource Types")}</option>
              <option value="organization">organization（组织治理）</option>
              <option value="api_key">api_key（API 密钥）</option>
              <option value="invitation">invitation（团队邀请）</option>
              <option value="support_access_grant">support_access_grant（客服授权）</option>
              <option value="tenant_llm_config">tenant_llm_config（LLM 网关）</option>
              <option value="prompt_template">prompt_template（提示词版本）</option>
              <option value="tenant_meta_app">tenant_meta_app（BYO Meta App）</option>
              <option value="candidate">candidate（审核/稿件）</option>
              <option value="user">user（成员与会话）</option>
            </select>
            <input
              type="text"
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              placeholder={t("按精确动作筛选（如 org.update / api_key.create）", "Exact action (e.g. org.update)...")}
              className="h-9 rounded-md border border-border bg-white px-3 font-mono text-xs focus:border-primary focus:outline-none"
            />
          </div>

          {eventsQuery.error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
              加载防篡改审计事件失败：{errorMessage(eventsQuery.error)}
            </div>
          )}

          <section className="overflow-hidden rounded-lg border border-border bg-white shadow-sm">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-border bg-muted/70 text-xs text-muted-foreground">
                  <tr>
                    <th className="w-8 px-3 py-3" />
                    <th className="px-3 py-3 font-semibold">{t("时间", "Timestamp")}</th>
                    <th className="px-3 py-3 font-semibold">{t("动作 (Action)", "Action")}</th>
                    <th className="px-3 py-3 font-semibold">{t("资源", "Resource")}</th>
                    <th className="px-3 py-3 font-semibold">{t("摘要", "Summary")}</th>
                    <th className="px-3 py-3 font-semibold">{t("操作人 / 来源", "Actor / IP")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/80">
                  {eventsQuery.isLoading ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-10 text-center text-sm text-muted-foreground">
                        {t("正在加载不可变审计事件…", "Loading immutable audit events…")}
                      </td>
                    </tr>
                  ) : (eventsQuery.data?.length ?? 0) === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-10 text-center text-sm text-muted-foreground">
                        {t(
                          "当前工作区暂无结构化审计事件。前往「组织与合规」或「LLM 网关」保存任意配置即可在此实时留痕。",
                          "No structured audit events yet. Update any setting in Organization or LLM Gateway to generate one.",
                        )}
                      </td>
                    </tr>
                  ) : (
                    eventsQuery.data!.map((ev) => {
                      const expanded = Boolean(expandedIds[ev.id]);
                      const hasDiff = Boolean(ev.before_data || ev.after_data || ev.request_id);
                      const tone = STATUS_TONE[ev.status] ?? "info";

                      return (
                        <tr key={ev.id} className="group hover:bg-muted/30">
                          <td className="px-3 py-3 align-top">
                            {hasDiff && (
                              <button
                                type="button"
                                aria-label={expanded ? "收起 Diff" : "展开 Diff"}
                                onClick={() => toggleExpand(ev.id)}
                                className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                              >
                                {expanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                              </button>
                            )}
                          </td>
                          <td className="whitespace-nowrap px-3 py-3 align-top font-mono text-xs text-muted-foreground">
                            {fmtTs(ev.created_at)}
                          </td>
                          <td className="whitespace-nowrap px-3 py-3 align-top">
                            <Badge tone={tone} className="font-mono text-[11px]">
                              {ev.action}
                            </Badge>
                          </td>
                          <td className="whitespace-nowrap px-3 py-3 align-top font-mono text-xs text-foreground">
                            <span>{ev.resource_type}</span>
                            {ev.resource_id && (
                              <span className="ml-1 text-muted-foreground">#{ev.resource_id.slice(0, 10)}</span>
                            )}
                          </td>
                          <td className="px-3 py-3 align-top">
                            <p className="text-sm text-foreground">{ev.summary}</p>
                            {expanded && hasDiff && (
                              <div className="mt-2 space-y-1.5 rounded-md border border-border bg-muted/60 p-2.5 font-mono text-[11px]">
                                {ev.request_id && (
                                  <p className="text-muted-foreground">request_id: {ev.request_id}</p>
                                )}
                                {ev.before_data && (
                                  <div>
                                    <p className="font-semibold text-amber-700">Before:</p>
                                    <pre className="max-w-xl overflow-x-auto">
                                      {JSON.stringify(ev.before_data, null, 2)}
                                    </pre>
                                  </div>
                                )}
                                {ev.after_data && (
                                  <div>
                                    <p className="font-semibold text-emerald-700">After (Redacted):</p>
                                    <pre className="max-w-xl overflow-x-auto">
                                      {JSON.stringify(ev.after_data, null, 2)}
                                    </pre>
                                  </div>
                                )}
                              </div>
                            )}
                          </td>
                          <td className="whitespace-nowrap px-3 py-3 align-top text-xs">
                            <div className="flex items-center gap-1.5">
                              <span className="font-medium text-foreground">{ev.actor_username}</span>
                              {ev.actor_type === "platform_staff" && (
                                <Badge tone="warning" className="text-[10px]">
                                  平台客服
                                </Badge>
                              )}
                            </div>
                            {ev.ip_address && (
                              <p className="mt-0.5 font-mono text-[11px] text-muted-foreground">{ev.ip_address}</p>
                            )}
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
      ) : (
        <>
          {/* Legacy Aggregated Filter Bar */}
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

          {legacyQuery.error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
              加载审计日志失败：{errorMessage(legacyQuery.error)}
            </div>
          )}

          {/* Legacy Audit Table */}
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
                  {legacyQuery.isLoading ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-10 text-center text-sm text-muted-foreground">
                        正在加载全站审计日志…
                      </td>
                    </tr>
                  ) : (legacyQuery.data?.items.length ?? 0) === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-10 text-center text-sm text-muted-foreground">
                        当前筛选条件下暂无审计记录。
                      </td>
                    </tr>
                  ) : (
                    legacyQuery.data!.items.map((item: AuditLogItem) => {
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
                                {expanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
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
                            <Badge tone={STATUS_TONE[item.status] ?? "info"}>{STATUS_LABEL[item.status] ?? item.status}</Badge>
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
