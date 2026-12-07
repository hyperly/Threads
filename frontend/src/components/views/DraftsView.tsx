"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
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
import { ScoreMeter } from "@/components/biz/ScoreMeter";
import { StatusBadge } from "@/components/biz/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  API_BASE,
  CandidateSummary,
  fetchAccounts,
  fetchAllCandidates,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { CANDIDATE_STATUS } from "@/lib/dictionaries/status";
import { GENRE_LABELS } from "@/lib/dictionaries/terms";

type StatusFilter = "ALL" | "PENDING_REVIEW" | "GATE_BLOCKED" | "APPROVED" | "REJECTED";

function fmtDate(iso: string) {
  return new Date(iso).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export default function DraftsView() {
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");
  const [postTypeFilter, setPostTypeFilter] = useState<string>("");
  const [genreFilter, setGenreFilter] = useState<string>("");
  const [accountIdFilter, setAccountIdFilter] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [detailCandidate, setDetailCandidate] = useState<CandidateSummary | null>(null);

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
    data: allCandidates = [],
    isLoading,
    isFetching,
    refetch,
  } = useQuery({
    queryKey: ["all-candidates"],
    queryFn: async () => {
      try {
        return await fetchAllCandidates({ limit: 250 });
      } catch (err) {
        toast.error(`加载稿件库失败：${errorMessage(err)}`);
        throw err;
      }
    },
    staleTime: 20_000,
  });

  const statusCounts = useMemo(() => {
    const c = { ALL: allCandidates.length, PENDING_REVIEW: 0, GATE_BLOCKED: 0, APPROVED: 0, REJECTED: 0 };
    for (const item of allCandidates) {
      if (item.review_status === "PENDING_REVIEW") c.PENDING_REVIEW += 1;
      else if (item.review_status === "GATE_BLOCKED") c.GATE_BLOCKED += 1;
      else if (item.review_status === "APPROVED") c.APPROVED += 1;
      else if (item.review_status === "REJECTED") c.REJECTED += 1;
    }
    return c;
  }, [allCandidates]);

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return allCandidates.filter((item) => {
      if (statusFilter !== "ALL" && item.review_status !== statusFilter) return false;
      if (postTypeFilter && item.post_type !== postTypeFilter) return false;
      if (genreFilter && item.genre !== genreFilter) return false;
      if (accountIdFilter && item.account_id !== accountIdFilter) return false;
      if (q) {
        const acct = item.account_id ? accountMap[item.account_id] : null;
        const hay = `${item.body} ${item.genre} ${item.post_type} ${acct?.handle ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [allCandidates, statusFilter, postTypeFilter, genreFilter, accountIdFilter, searchQuery, accountMap]);

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <FileStack className="h-5 w-5 text-primary" aria-hidden="true" />
            稿件库
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            按状态、体裁、账号与关键词检索全量历史候选稿件，支持快速预览质检详情或跳转审核放行
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link href="/review">
              <CheckSquare className="h-4 w-4" aria-hidden="true" />
              进入待审核
            </Link>
          </Button>
          <Button size="sm" asChild>
            <Link href="/studio">
              <PenSquare className="h-4 w-4" aria-hidden="true" />
              新建创作
            </Link>
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void refetch()}
            disabled={isFetching}
          >
            <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
            刷新
          </Button>
        </div>
      </div>

      {/* Filters */}
      <div className="space-y-3 rounded-lg border border-border bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="稿件状态筛选">
          {(
            [
              { key: "ALL", label: "全部", count: statusCounts.ALL },
              { key: "PENDING_REVIEW", label: "待审核", count: statusCounts.PENDING_REVIEW },
              { key: "GATE_BLOCKED", label: "需修改", count: statusCounts.GATE_BLOCKED },
              { key: "APPROVED", label: "已通过", count: statusCounts.APPROVED },
              { key: "REJECTED", label: "已打回", count: statusCounts.REJECTED },
            ] as const
          ).map((t) => {
            const active = statusFilter === t.key;
            return (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setStatusFilter(t.key)}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                  active
                    ? "bg-primary text-primary-foreground shadow-sm"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground"
                }`}
              >
                <span>{t.label}</span>
                <span
                  className={`rounded-full px-1.5 font-mono text-xs ${
                    active ? "bg-white/20 text-white" : "bg-muted text-foreground"
                  }`}
                >
                  {t.count}
                </span>
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="按正文内容或账号 handle 搜索…"
              aria-label="搜索稿件"
              className="h-9 w-full rounded-md border border-border bg-white pl-9 pr-3 text-sm text-foreground focus:border-primary focus:outline-none"
            />
          </div>

          <select
            aria-label="筛选帖子类型"
            value={postTypeFilter}
            onChange={(e) => setPostTypeFilter(e.target.value)}
            className="h-9 rounded-md border border-border bg-white px-3 text-xs text-foreground"
          >
            <option value="">全部类型</option>
            <option value="日常贴">日常贴</option>
            <option value="PR贴">PR 贴</option>
          </select>

          <select
            aria-label="筛选体裁"
            value={genreFilter}
            onChange={(e) => setGenreFilter(e.target.value)}
            className="h-9 rounded-md border border-border bg-white px-3 text-xs text-foreground"
          >
            <option value="">全部体裁</option>
            {Object.entries(GENRE_LABELS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>

          <select
            aria-label="筛选账号"
            value={accountIdFilter}
            onChange={(e) => setAccountIdFilter(e.target.value)}
            className="h-9 rounded-md border border-border bg-white px-3 text-xs text-foreground"
          >
            <option value="">全部账号</option>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                @{a.handle.replace(/^@/, "")} ({a.display_name})
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Table */}
      <section className="overflow-hidden rounded-lg border border-border bg-white shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-muted/70 text-xs text-muted-foreground">
              <tr>
                <th className="px-4 py-3 font-semibold">正文预览</th>
                <th className="px-4 py-3 font-semibold">账号</th>
                <th className="px-4 py-3 font-semibold">类型 / 体裁</th>
                <th className="px-4 py-3 font-semibold">状态</th>
                <th className="px-4 py-3 font-semibold">AI 味评分</th>
                <th className="px-4 py-3 font-semibold">创建时间</th>
                <th className="px-4 py-3 text-right font-semibold">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/80">
              {isLoading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-sm text-muted-foreground">
                    正在加载稿件库…
                  </td>
                </tr>
              ) : filtered.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-sm text-muted-foreground">
                    没有符合筛选条件的稿件。
                  </td>
                </tr>
              ) : (
                filtered.map((item) => {
                  const acct = item.account_id ? accountMap[item.account_id] : null;
                  const score = item.gate_report?.ai_flavor_score_100 ?? Math.round((item.ai_flavor_score ?? 0) * 100);
                  const isReviewable =
                    item.review_status === "PENDING_REVIEW" || item.review_status === "GATE_BLOCKED";

                  return (
                    <tr key={item.id} className="hover:bg-muted/30">
                      <td className="max-w-md px-4 py-3">
                        <p className="line-clamp-2 text-sm text-foreground">{item.body}</p>
                        {item.is_concept && (
                          <span className="mt-1 inline-block text-xs text-amber-700">
                            · 虚构概念稿
                          </span>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-xs font-medium text-foreground">
                        {acct ? `@${acct.handle.replace(/^@/, "")}` : "未绑定"}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3">
                        <div className="flex items-center gap-1.5">
                          <Badge tone={item.post_type === "PR贴" ? "pr" : "muted"}>
                            {item.post_type === "PR贴" ? "PR 贴" : "日常贴"}
                          </Badge>
                          <span className="text-xs text-muted-foreground">
                            {GENRE_LABELS[item.genre] ?? item.genre}
                          </span>
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3">
                        <StatusBadge dict={CANDIDATE_STATUS} value={item.review_status} />
                      </td>
                      <td className="whitespace-nowrap px-4 py-3">
                        <div className="w-28 space-y-1">
                          <div className="flex justify-between font-mono text-xs text-muted-foreground">
                            <span>AI 味</span>
                            <span className="font-semibold text-foreground">{score}</span>
                          </div>
                          <ScoreMeter score={score} max={100} />
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-muted-foreground">
                        {fmtDate(item.created_at)}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => setDetailCandidate(item)}
                          >
                            <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                            详情
                          </Button>
                          {isReviewable && (
                            <Button size="sm" asChild>
                              <Link href="/review">去审核</Link>
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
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
                  稿件详情与质检报告
                </Dialog.Title>
                <Dialog.Description className="text-xs text-muted-foreground">
                  查看 Threads 原生呈现效果与发布前自动质检明细
                </Dialog.Description>
              </div>
              <Dialog.Close asChild>
                <button
                  type="button"
                  aria-label="关闭详情"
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
                    {detailCandidate.post_type === "PR贴" ? "PR 贴" : "日常贴"}
                  </Badge>
                  <span className="text-xs text-muted-foreground">
                    {GENRE_LABELS[detailCandidate.genre] ?? detailCandidate.genre} ·{" "}
                    {fmtDate(detailCandidate.created_at)}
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
                          : "未绑定账号"}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {detailCandidate.account_id && accountMap[detailCandidate.account_id]
                          ? accountMap[detailCandidate.account_id].display_name
                          : "候选稿件预览"}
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
                        alt="帖子配图"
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
                  关闭
                </Button>
                {(detailCandidate.review_status === "PENDING_REVIEW" ||
                  detailCandidate.review_status === "GATE_BLOCKED") && (
                  <Button size="sm" asChild>
                    <Link href="/review">前往待审核处理</Link>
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
