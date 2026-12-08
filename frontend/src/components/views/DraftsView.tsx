"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import * as Dialog from "@radix-ui/react-dialog";
import { toast } from "sonner";
import {
  CheckSquare,
  Eye,
  FileStack,
  PenSquare,
  RefreshCw,
  Search,
  X,
} from "lucide-react";

import { GateVerdict } from "@/components/biz/GateVerdict";
import { PaginationBar } from "@/components/biz/PaginationBar";
import { ScoreMeter } from "@/components/biz/ScoreMeter";
import { StatusBadge } from "@/components/biz/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  API_BASE,
  CandidateSummary,
  fetchAccounts,
  fetchCandidatesPaged,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { CANDIDATE_STATUS } from "@/lib/dictionaries/status";
import { GENRE_LABELS } from "@/lib/dictionaries/terms";
import { useLocale } from "@/lib/i18n/locale";

type StatusFilter = "ALL" | "PENDING_REVIEW" | "GATE_BLOCKED" | "APPROVED" | "REJECTED";

function fmtDate(iso: string, locale: string) {
  return new Date(iso).toLocaleString(locale === "en-US" ? "en-US" : "zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export default function DraftsView() {
  const { locale, t } = useLocale();
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");
  const [postTypeFilter, setPostTypeFilter] = useState<string>("");
  const [genreFilter, setGenreFilter] = useState<string>("");
  const [accountIdFilter, setAccountIdFilter] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [debouncedQuery, setDebouncedQuery] = useState<string>("");
  const [offset, setOffset] = useState<number>(0);
  const [limit, setLimit] = useState<number>(50);
  const [detailCandidate, setDetailCandidate] = useState<CandidateSummary | null>(null);
  const scrollParentRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(searchQuery.trim());
      setOffset(0);
    }, 260);
    return () => window.clearTimeout(timer);
  }, [searchQuery]);

  const { data: accounts = [] } = useQuery({
    queryKey: ["accounts"],
    queryFn: () => fetchAccounts(),
    staleTime: 60_000,
  });

  const accountMap = useMemo(() => {
    const m: Record<string, { handle: string; display_name: string }> = {};
    for (const a of accounts) {
      m[a.id] = { handle: a.handle, display_name: a.display_name };
    }
    return m;
  }, [accounts]);

  const {
    data: paged,
    isLoading,
    isFetching,
    refetch,
  } = useQuery({
    queryKey: [
      "candidates-paged",
      statusFilter,
      postTypeFilter,
      genreFilter,
      accountIdFilter,
      debouncedQuery,
      offset,
      limit,
    ],
    queryFn: async () => {
      try {
        return await fetchCandidatesPaged({
          review_status: statusFilter === "ALL" ? undefined : statusFilter,
          post_type: postTypeFilter || undefined,
          genre: genreFilter || undefined,
          account_id: accountIdFilter || undefined,
          q: debouncedQuery || undefined,
          offset,
          limit,
        });
      } catch (err) {
        toast.error(t(`加载稿件库失败：${errorMessage(err)}`, `Failed to load drafts: ${errorMessage(err)}`));
        throw err;
      }
    },
    staleTime: 20_000,
  });

  const rows = paged?.items ?? [];
  const totalCount = paged?.total ?? 0;

  const rowVirtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollParentRef.current,
    estimateSize: () => 84,
    overscan: 8,
  });

  const virtualItems = rowVirtualizer.getVirtualItems();
  const paddingTop = virtualItems.length > 0 ? virtualItems[0].start : 0;
  const paddingBottom =
    virtualItems.length > 0
      ? rowVirtualizer.getTotalSize() - virtualItems[virtualItems.length - 1].end
      : 0;

  const handleFilterChange = (fn: () => void) => {
    fn();
    setOffset(0);
  };

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <FileStack className="h-5 w-5 text-primary" aria-hidden="true" />
            {t("稿件库", "Drafts Library")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "服务端分页与虚拟滚动检索全量候选稿件，支持快速预览质检详情或跳转审核放行",
              "Server-paginated, virtualized search across all candidate drafts with QC inspection",
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link href="/review">
              <CheckSquare className="h-4 w-4" aria-hidden="true" />
              {t("进入待审核", "Review Desk")}
            </Link>
          </Button>
          <Button size="sm" asChild>
            <Link href="/studio">
              <PenSquare className="h-4 w-4" aria-hidden="true" />
              {t("新建创作", "New Draft")}
            </Link>
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void refetch()}
            disabled={isFetching}
          >
            <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
            {t("刷新", "Refresh")}
          </Button>
        </div>
      </div>

      {/* Filters */}
      <div className="space-y-3 rounded-lg border border-border bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label={t("稿件状态筛选", "Filter by status")}>
            {(
              [
                { key: "ALL", zh: "全部", en: "All" },
                { key: "PENDING_REVIEW", zh: "待审核", en: "Pending" },
                { key: "GATE_BLOCKED", zh: "需修改", en: "Blocked" },
                { key: "APPROVED", zh: "已通过", en: "Approved" },
                { key: "REJECTED", zh: "已打回", en: "Rejected" },
              ] as const
            ).map((tab) => {
              const active = statusFilter === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => handleFilterChange(() => setStatusFilter(tab.key))}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                    active
                      ? "bg-primary text-primary-foreground shadow-sm"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground"
                  }`}
                >
                  <span>{t(tab.zh, tab.en)}</span>
                </button>
              );
            })}
          </div>
          <span className="font-mono text-xs text-muted-foreground">
            {t(`命中 ${totalCount} 条`, `${totalCount} matched`)}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t("按正文关键词服务端搜索…", "Search draft body text…")}
              aria-label={t("搜索稿件", "Search drafts")}
              className="h-9 w-full rounded-md border border-border bg-white pl-9 pr-3 text-sm text-foreground focus:border-primary focus:outline-none"
            />
          </div>

          <select
            aria-label={t("筛选帖子类型", "Filter post type")}
            value={postTypeFilter}
            onChange={(e) => handleFilterChange(() => setPostTypeFilter(e.target.value))}
            className="h-9 rounded-md border border-border bg-white px-3 text-xs text-foreground"
          >
            <option value="">{t("全部类型", "All Types")}</option>
            <option value="日常贴">{t("日常贴", "Daily")}</option>
            <option value="PR贴">{t("PR 贴", "PR Post")}</option>
          </select>

          <select
            aria-label={t("筛选体裁", "Filter genre")}
            value={genreFilter}
            onChange={(e) => handleFilterChange(() => setGenreFilter(e.target.value))}
            className="h-9 rounded-md border border-border bg-white px-3 text-xs text-foreground"
          >
            <option value="">{t("全部体裁", "All Genres")}</option>
            {Object.entries(GENRE_LABELS).map(([k, v]) => (
              <option key={k} value={k}>
                {locale === "en-US" ? k : v}
              </option>
            ))}
          </select>

          <select
            aria-label={t("筛选账号", "Filter account")}
            value={accountIdFilter}
            onChange={(e) => handleFilterChange(() => setAccountIdFilter(e.target.value))}
            className="h-9 rounded-md border border-border bg-white px-3 text-xs text-foreground"
          >
            <option value="">{t("全部账号", "All Accounts")}</option>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                @{a.handle.replace(/^@/, "")} ({a.display_name})
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Virtualized Table + Server Pagination */}
      <section className="overflow-hidden rounded-lg border border-border bg-white shadow-sm">
        <div
          ref={scrollParentRef}
          className="max-h-[620px] overflow-auto"
          aria-label={t("稿件列表滚动区域", "Drafts scrollable table")}
        >
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 z-10 border-b border-border bg-muted/95 text-xs text-muted-foreground backdrop-blur">
              <tr>
                <th className="px-4 py-3 font-semibold">{t("正文预览", "Body Preview")}</th>
                <th className="px-4 py-3 font-semibold">{t("账号", "Account")}</th>
                <th className="px-4 py-3 font-semibold">{t("类型 / 体裁", "Type / Genre")}</th>
                <th className="px-4 py-3 font-semibold">{t("状态", "Status")}</th>
                <th className="px-4 py-3 font-semibold">{t("AI 味评分", "AI Score")}</th>
                <th className="px-4 py-3 font-semibold">{t("创建时间", "Created")}</th>
                <th className="px-4 py-3 text-right font-semibold">{t("操作", "Actions")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/80">
              {isLoading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-sm text-muted-foreground">
                    {t("正在加载稿件库…", "Loading drafts…")}
                  </td>
                </tr>
              ) : rows.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-sm text-muted-foreground">
                    {t("没有符合筛选条件的稿件。", "No drafts match your filters.")}
                  </td>
                </tr>
              ) : (
                <>
                  {paddingTop > 0 && (
                    <tr>
                      <td colSpan={7} style={{ height: `${paddingTop}px` }} />
                    </tr>
                  )}
                  {virtualItems.map((vRow) => {
                    const item = rows[vRow.index];
                    const acct = item.account_id ? accountMap[item.account_id] : null;
                    const score =
                      item.gate_report?.ai_flavor_score_100 ?? Math.round((item.ai_flavor_score ?? 0) * 100);
                    const isReviewable =
                      item.review_status === "PENDING_REVIEW" || item.review_status === "GATE_BLOCKED";

                    return (
                      <tr
                        key={item.id}
                        data-index={vRow.index}
                        ref={rowVirtualizer.measureElement}
                        className="hover:bg-muted/30"
                      >
                        <td className="max-w-md px-4 py-3">
                          <p className="line-clamp-2 text-sm text-foreground">{item.body}</p>
                          {item.is_concept && (
                            <span className="mt-1 inline-block text-xs text-amber-700">
                              · {t("虚构概念稿", "Concept Draft")}
                            </span>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 text-xs font-medium text-foreground">
                          {acct ? `@${acct.handle.replace(/^@/, "")}` : t("未绑定", "Unbound")}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3">
                          <div className="flex items-center gap-1.5">
                            <Badge tone={item.post_type === "PR贴" ? "pr" : "muted"}>
                              {item.post_type === "PR贴" ? t("PR 贴", "PR") : t("日常贴", "Daily")}
                            </Badge>
                            <span className="text-xs text-muted-foreground">
                              {locale === "en-US" ? item.genre : (GENRE_LABELS[item.genre] ?? item.genre)}
                            </span>
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-4 py-3">
                          <StatusBadge dict={CANDIDATE_STATUS} value={item.review_status} />
                        </td>
                        <td className="whitespace-nowrap px-4 py-3">
                          <div className="w-28 space-y-1">
                            <div className="flex justify-between font-mono text-xs text-muted-foreground">
                              <span>{t("AI 味", "AI")}</span>
                              <span className="font-semibold text-foreground">{score}</span>
                            </div>
                            <ScoreMeter score={score} max={100} />
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-muted-foreground">
                          {fmtDate(item.created_at, locale)}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => setDetailCandidate(item)}
                            >
                              <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                              {t("详情", "Inspect")}
                            </Button>
                            {isReviewable && (
                              <Button size="sm" asChild>
                                <Link href="/review">{t("去审核", "Review")}</Link>
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                  {paddingBottom > 0 && (
                    <tr>
                      <td colSpan={7} style={{ height: `${paddingBottom}px` }} />
                    </tr>
                  )}
                </>
              )}
            </tbody>
          </table>
        </div>

        <PaginationBar
          total={totalCount}
          offset={offset}
          limit={limit}
          loading={isFetching}
          onPageChange={setOffset}
          onLimitChange={(next) => {
            setLimit(next);
            setOffset(0);
          }}
        />
      </section>

      {/* Slide-over Detail Drawer */}
      <Dialog.Root
        open={Boolean(detailCandidate)}
        onOpenChange={(open) => {
          if (!open) setDetailCandidate(null);
        }}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/35 backdrop-blur-xs" />
          <Dialog.Content className="fixed right-0 top-0 z-50 flex h-full w-full max-w-xl flex-col border-l border-border bg-white shadow-xl focus:outline-none">
            <div className="flex items-center justify-between border-b border-border px-5 py-4">
              <div>
                <Dialog.Title className="text-base font-bold text-foreground">
                  {t("稿件详情与质检报告", "Draft Detail & Quality Gate")}
                </Dialog.Title>
                <Dialog.Description className="text-xs text-muted-foreground">
                  {t("查看 Threads 原生呈现效果与发布前自动质检明细", "Preview native Threads layout and automated QC checks")}
                </Dialog.Description>
              </div>
              <Dialog.Close asChild>
                <button
                  type="button"
                  aria-label={t("关闭详情", "Close detail")}
                  className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <X className="h-4 w-4" />
                </button>
              </Dialog.Close>
            </div>

            {detailCandidate && (
              <div className="flex-1 space-y-5 overflow-y-auto p-5">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge dict={CANDIDATE_STATUS} value={detailCandidate.review_status} />
                  <Badge tone={detailCandidate.post_type === "PR贴" ? "pr" : "muted"}>
                    {detailCandidate.post_type === "PR贴" ? t("PR 贴", "PR") : t("日常贴", "Daily")}
                  </Badge>
                  <span className="text-xs text-muted-foreground">
                    {locale === "en-US"
                      ? detailCandidate.genre
                      : (GENRE_LABELS[detailCandidate.genre] ?? detailCandidate.genre)}{" "}
                    · {fmtDate(detailCandidate.created_at, locale)}
                  </span>
                </div>

                <article className="rounded-lg border border-border bg-white p-5 shadow-sm">
                  <div className="flex items-center gap-2.5">
                    <div className="flex h-9 w-9 items-center justify-center rounded-full bg-slate-900 text-xs font-bold text-white">
                      {(detailCandidate.account_id && accountMap[detailCandidate.account_id]
                        ? accountMap[detailCandidate.account_id].handle
                        : "TH"
                      )
                        .replace(/^@/, "")
                        .slice(0, 2)
                        .toUpperCase()}
                    </div>
                    <div>
                      <p className="text-sm font-bold text-foreground">
                        {detailCandidate.account_id && accountMap[detailCandidate.account_id]
                          ? `@${accountMap[detailCandidate.account_id].handle.replace(/^@/, "")}`
                          : t("未绑定账号", "Unbound Account")}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {detailCandidate.account_id && accountMap[detailCandidate.account_id]
                          ? accountMap[detailCandidate.account_id].display_name
                          : t("候选稿件预览", "Candidate Preview")}
                      </p>
                    </div>
                  </div>
                  <p className="mt-3 whitespace-pre-wrap text-sm leading-relaxed text-foreground">
                    {detailCandidate.body}
                  </p>
                  {detailCandidate.rendered_asset_url && (
                    <div className="mt-3 overflow-hidden rounded-md border border-border">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={
                          detailCandidate.rendered_asset_url.startsWith("http")
                            ? detailCandidate.rendered_asset_url
                            : `${API_BASE}${detailCandidate.rendered_asset_url}`
                        }
                        alt={t("帖子配图", "Post attachment")}
                        className="max-h-72 w-full object-contain bg-slate-50"
                      />
                    </div>
                  )}
                </article>

                {detailCandidate.gate_report && (() => {
                  const gr = detailCandidate.gate_report;
                  const checks = gr.checks ?? [];
                  const personaFailed = checks.find((c) => !c.passed && c.rule_id.startsWith("QG-7"));
                  const memoryConflicts = checks
                    .filter((c) => !c.passed && c.rule_id.startsWith("MEM-4"))
                    .map((c) => ({ rule_id: c.rule_id, message: c.message }));
                  const aiScore100 = gr.ai_flavor_score_100 ?? Math.round((detailCandidate.ai_flavor_score ?? 0) * 100);
                  return (
                    <GateVerdict
                      gatePassed={Boolean(gr.passed)}
                      needsProductCheck={Boolean(detailCandidate.needs_product_check)}
                      personaOk={!personaFailed}
                      personaError={personaFailed?.message}
                      memoryConflicts={memoryConflicts}
                      aiScore100={aiScore100}
                    />
                  );
                })()}
              </div>
            )}

            {detailCandidate && (
              <div className="flex items-center justify-end gap-2 border-t border-border px-5 py-3.5">
                <Button variant="outline" size="sm" onClick={() => setDetailCandidate(null)}>
                  {t("关闭", "Close")}
                </Button>
                {(detailCandidate.review_status === "PENDING_REVIEW" ||
                  detailCandidate.review_status === "GATE_BLOCKED") && (
                  <Button size="sm" asChild>
                    <Link href="/review">{t("前往待审核处理", "Open in Review Desk")}</Link>
                  </Button>
                )}
              </div>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </main>
  );
}
