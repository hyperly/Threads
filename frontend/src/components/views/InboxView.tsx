"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  CheckCircle2,
  EyeOff,
  Inbox as InboxIcon,
  MessageSquareText,
  RefreshCw,
  Search,
  Send,
  Sparkles,
} from "lucide-react";

import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  approveCommentReply,
  draftCommentReply,
  fetchAccounts,
  fetchInboxComments,
  fetchPublishedPostsAnalytics,
  ignoreComment,
  InboxCommentItem,
  syncPostComments,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { GENRE_LABELS } from "@/lib/dictionaries/terms";
import { useLocale } from "@/lib/i18n/locale";

type InboxFilter = "pending" | "skepticism" | "replied" | "ignored" | "all";

const COMMENT_STATUS_META: Record<
  string,
  { label: string; tone: "info" | "success" | "warning" | "muted" | "default" }
> = {
  PENDING: { label: "待回复", tone: "warning" },
  DRAFT_READY: { label: "草稿已就绪", tone: "info" },
  REPLIED: { label: "已回复", tone: "success" },
  IGNORED: { label: "已忽略", tone: "muted" },
};

function fmtHandle(h: string) {
  if (!h) return "@unknown";
  return h.startsWith("@") ? h : `@${h}`;
}

function fmtTime(iso: string) {
  return new Date(iso).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export default function InboxView() {
  const queryClient = useQueryClient();
  const { t } = useLocale();
  const [filter, setFilter] = useState<InboxFilter>("pending");
  const [accountId, setAccountId] = useState<string>("");
  const [searchText, setSearchText] = useState<string>("");
  const [selectedId, setSelectedId] = useState<string>("");
  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({});
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [confirmSend, setConfirmSend] = useState<InboxCommentItem | null>(null);

  const { data: accounts = [] } = useQuery({
    queryKey: ["accounts"],
    queryFn: () => fetchAccounts(),
    staleTime: 60_000,
  });

  const { data: postsRes } = useQuery({
    queryKey: ["published-posts-for-inbox"],
    queryFn: () => fetchPublishedPostsAnalytics({ sort_by: "published_at" }),
    staleTime: 60_000,
  });

  const {
    data: allComments = [],
    isLoading,
    isFetching,
    refetch,
  } = useQuery({
    queryKey: ["inbox-comments", accountId],
    queryFn: async () => {
      try {
        return await fetchInboxComments({
          account_id: accountId || undefined,
          limit: 200,
        });
      } catch (err) {
        toast.error(`加载互动收件箱失败：${errorMessage(err)}`);
        throw err;
      }
    },
    staleTime: 15_000,
  });

  const counts = useMemo(() => {
    const pending = allComments.filter((c) => c.status === "PENDING" || c.status === "DRAFT_READY").length;
    const skepticism = allComments.filter((c) => c.is_skepticism).length;
    const replied = allComments.filter((c) => c.status === "REPLIED").length;
    const ignored = allComments.filter((c) => c.status === "IGNORED").length;
    return { pending, skepticism, replied, ignored, all: allComments.length };
  }, [allComments]);

  const filteredComments = useMemo(() => {
    const q = searchText.trim().toLowerCase();
    return allComments.filter((c) => {
      if (filter === "pending" && c.status !== "PENDING" && c.status !== "DRAFT_READY") return false;
      if (filter === "skepticism" && !c.is_skepticism) return false;
      if (filter === "replied" && c.status !== "REPLIED") return false;
      if (filter === "ignored" && c.status !== "IGNORED") return false;
      if (q) {
        const hay = `${c.author_username} ${c.comment_text} ${c.post_body_preview} ${c.account_handle}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [allComments, filter, searchText]);

  const activeComment = useMemo(() => {
    if (filteredComments.length === 0) return null;
    return filteredComments.find((c) => c.id === selectedId) ?? filteredComments[0];
  }, [filteredComments, selectedId]);

  const activeReplyText = activeComment
    ? (replyDrafts[activeComment.id] ?? activeComment.reply_draft ?? "")
    : "";

  const invalidateInbox = async () => {
    await queryClient.invalidateQueries({ queryKey: ["inbox-comments"] });
    await queryClient.invalidateQueries({ queryKey: ["overview"] });
  };

  const handleSyncRecentPosts = async () => {
    const targets = (postsRes?.items ?? [])
      .filter((p) => !p.is_deleted && (!accountId || p.account_id === accountId))
      .slice(0, 5);
    if (targets.length === 0) {
      toast.info("当前没有可同步评论的已发布帖子");
      return;
    }
    setBusyAction("sync");
    let totalSynced = 0;
    let totalSkepticism = 0;
    try {
      for (const p of targets) {
        const res = await syncPostComments(p.publish_task_id);
        totalSynced += res.synced_count;
        totalSkepticism += res.skepticism_detected;
      }
      await invalidateInbox();
      toast.success(
        `已同步最近 ${targets.length} 篇帖子，新增 ${totalSynced} 条评论` +
          (totalSkepticism > 0 ? `（含 ${totalSkepticism} 条观众质疑）` : ""),
      );
    } catch (err) {
      toast.error(`同步评论失败：${errorMessage(err)}`);
    } finally {
      setBusyAction(null);
    }
  };

  const handleGenerateDraft = async (comment: InboxCommentItem) => {
    setBusyAction(`draft-${comment.id}`);
    try {
      const updated = await draftCommentReply(comment.id);
      if (updated.reply_draft) {
        setReplyDrafts((prev) => ({ ...prev, [comment.id]: updated.reply_draft || "" }));
      }
      await invalidateInbox();
      toast.success("已按人设语气生成回复草稿并完成质检");
    } catch (err) {
      toast.error(`生成回复草稿失败：${errorMessage(err)}`);
    } finally {
      setBusyAction(null);
    }
  };

  const handleConfirmApproveReply = async () => {
    if (!confirmSend) return;
    const text = (replyDrafts[confirmSend.id] ?? confirmSend.reply_draft ?? "").trim();
    if (!text) {
      toast.error("回复内容不能为空");
      return;
    }
    setBusyAction(`send-${confirmSend.id}`);
    try {
      await approveCommentReply(confirmSend.id, {
        reply_text: text,
        approved_by: "operator",
      });
      setConfirmSend(null);
      await invalidateInbox();
      toast.success(`已回复 @${confirmSend.author_username} 并同步写入账号记忆`);
    } catch (err) {
      toast.error(`发送回复失败：${errorMessage(err)}`);
    } finally {
      setBusyAction(null);
    }
  };

  const handleIgnore = async (comment: InboxCommentItem) => {
    setBusyAction(`ignore-${comment.id}`);
    try {
      await ignoreComment(comment.id);
      await invalidateInbox();
      toast.success("已忽略该评论");
    } catch (err) {
      toast.error(`操作失败：${errorMessage(err)}`);
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <InboxIcon className="h-5 w-5 text-primary" aria-hidden="true" />
            {t("互动收件箱", "Engagement Inbox")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "集中处理所有已发帖子的读者评论、自动识别广告质疑、按人设语气起草并人工确认回复",
              "Manage comments across published posts, spot skepticism, draft persona replies, and approve",
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => void handleSyncRecentPosts()}
            disabled={busyAction === "sync"}
          >
            <RefreshCw
              className={`h-4 w-4 ${busyAction === "sync" ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            {busyAction === "sync" ? t("同步中…", "Syncing…") : t("同步近期帖子评论", "Sync Recent Comments")}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void refetch()}
            disabled={isFetching}
          >
            {t("刷新列表", "Refresh")}
          </Button>
        </div>
      </div>

      {/* Filter Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-white px-4 py-3 shadow-sm">
        <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="评论状态筛选">
          {(
            [
              { key: "pending", zh: "待处理", en: "Pending", count: counts.pending },
              { key: "skepticism", zh: "含观众质疑", en: "Skeptical", count: counts.skepticism },
              { key: "replied", zh: "已回复", en: "Replied", count: counts.replied },
              { key: "ignored", zh: "已忽略", en: "Ignored", count: counts.ignored },
              { key: "all", zh: "全部", en: "All", count: counts.all },
            ] as const
          ).map((item) => {
            const active = filter === item.key;
            return (
              <button
                key={item.key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setFilter(item.key)}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                  active
                    ? "bg-primary text-primary-foreground shadow-sm"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground"
                }`}
              >
                <span>{t(item.zh, item.en)}</span>
                <span
                  className={`rounded-full px-1.5 py-0.2 font-mono text-xs ${
                    active ? "bg-white/20 text-white" : "bg-muted text-foreground"
                  }`}
                >
                  {item.count}
                </span>
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="按账号筛选"
            value={accountId}
            onChange={(e) => setAccountId(e.target.value)}
            className="h-8 rounded-md border border-border bg-white px-2.5 text-xs text-foreground"
          >
            <option value="">全部账号</option>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {fmtHandle(a.handle)} ({a.display_name})
              </option>
            ))}
          </select>

          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
            <input
              type="text"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="搜索评论或作者…"
              aria-label="搜索评论或作者"
              className="h-8 w-48 rounded-md border border-border bg-white pl-8 pr-2.5 text-xs text-foreground focus:border-primary focus:outline-none"
            />
          </div>
        </div>
      </div>

      {/* Split-Pane Body */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Left Pane: Comment Queue */}
        <section
          aria-label="评论列表"
          className="rounded-lg border border-border bg-white shadow-sm lg:col-span-5 xl:col-span-4"
        >
          <div className="border-b border-border px-4 py-3 text-xs font-semibold text-muted-foreground">
            共 {filteredComments.length} 条评论
          </div>
          {isLoading ? (
            <div className="space-y-3 p-4">
              {[1, 2, 3, 4].map((n) => (
                <div key={n} className="h-20 animate-pulse rounded-md bg-muted/60" />
              ))}
            </div>
          ) : filteredComments.length === 0 ? (
            <div className="p-8 text-center text-sm text-muted-foreground">
              <MessageSquareText className="mx-auto mb-2 h-8 w-8 text-slate-300" aria-hidden="true" />
              当前筛选下没有评论。你可以点击右上角「同步近期帖子评论」拉取最新互动。
            </div>
          ) : (
            <ul className="max-h-[640px] divide-y divide-border overflow-y-auto">
              {filteredComments.map((c) => {
                const isSelected = activeComment?.id === c.id;
                const st = COMMENT_STATUS_META[c.status] ?? { label: c.status, tone: "muted" as const };
                return (
                  <li key={c.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedId(c.id)}
                      className={`w-full p-4 text-left transition ${
                        isSelected ? "bg-primary/5 border-l-2 border-l-primary" : "hover:bg-muted/40"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span className="truncate text-sm font-semibold text-foreground">
                            @{c.author_username}
                          </span>
                          {c.is_skepticism && (
                            <Badge tone="danger">质疑</Badge>
                          )}
                        </div>
                        <Badge tone={st.tone}>{st.label}</Badge>
                      </div>
                      <p className="mt-1.5 line-clamp-2 text-sm text-slate-700">
                        {c.comment_text}
                      </p>
                      <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
                        <span className="truncate">
                          {fmtHandle(c.account_handle)}
                          {c.post_body_preview ? ` · ${c.post_body_preview.slice(0, 26)}…` : ""}
                        </span>
                        <span className="shrink-0 font-mono">{fmtTime(c.created_at)}</span>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Right Pane: Thread Context & Reply Composer */}
        <section
          aria-label="评论详情与回复操作"
          className="rounded-lg border border-border bg-white p-5 shadow-sm lg:col-span-7 xl:col-span-8"
        >
          {!activeComment ? (
            <div className="flex h-80 flex-col items-center justify-center text-center text-sm text-muted-foreground">
              <InboxIcon className="mb-3 h-10 w-10 text-slate-300" aria-hidden="true" />
              <p>选择左侧一条评论以查看原帖上下文、生成人设回复草稿或直接处理</p>
              <Link href="/insights" className="mt-3 text-xs font-semibold text-primary hover:underline">
                查看已发布帖子列表 →
              </Link>
            </div>
          ) : (
            <div className="space-y-5">
              {/* Thread Header */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-base font-bold text-foreground">
                    @{activeComment.author_username}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    评论了 {fmtHandle(activeComment.account_handle)}
                  </span>
                  {activeComment.post_type && (
                    <Badge tone={activeComment.post_type === "PR贴" ? "pr" : "muted"}>
                      {activeComment.post_type}
                    </Badge>
                  )}
                  {activeComment.post_genre && (
                    <span className="text-xs text-muted-foreground">
                      {GENRE_LABELS[activeComment.post_genre] ?? activeComment.post_genre}
                    </span>
                  )}
                </div>
                <span className="font-mono text-xs text-muted-foreground">
                  {fmtTime(activeComment.created_at)}
                </span>
              </div>

              {/* Skepticism Alert */}
              {activeComment.is_skepticism && (
                <div className="flex items-start gap-2.5 rounded-md border border-rose-200 bg-rose-50 p-3.5 text-sm text-rose-900">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" aria-hidden="true" />
                  <div>
                    <p className="font-semibold">检测到潜在广告/真实性质疑</p>
                    <p className="mt-0.5 text-xs text-rose-800">
                      建议保持自然轻松口吻、避免生硬辩解或堆砌产品话术；累计触发质疑将在审核台提醒对应参考元素。
                    </p>
                  </div>
                </div>
              )}

              {/* Original Post Context */}
              <div className="rounded-md border border-border bg-slate-50/70 p-4">
                <p className="text-xs font-semibold text-muted-foreground">
                  原帖上下文（{fmtHandle(activeComment.account_handle)}）
                </p>
                <p className="mt-1.5 whitespace-pre-wrap text-sm leading-relaxed text-slate-700">
                  {activeComment.post_body_preview || "（未读取到原帖正文）"}
                </p>
              </div>

              {/* Reader Comment Bubble */}
              <div className="rounded-md border border-primary/20 bg-primary/5 p-4">
                <p className="text-xs font-semibold text-primary">
                  读者评论 · @{activeComment.author_username}
                </p>
                <p className="mt-1.5 whitespace-pre-wrap text-sm leading-relaxed text-foreground">
                  {activeComment.comment_text}
                </p>
              </div>

              {/* Replied State OR Composer */}
              {activeComment.status === "REPLIED" ? (
                <div className="rounded-md border border-emerald-200 bg-emerald-50/70 p-4">
                  <div className="flex items-center justify-between">
                    <p className="flex items-center gap-1.5 text-xs font-semibold text-emerald-800">
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden="true" />
                      已发送回复（已同步写入账号记忆）
                    </p>
                    {activeComment.replied_at && (
                      <span className="font-mono text-xs text-emerald-700">
                        {fmtTime(activeComment.replied_at)}
                      </span>
                    )}
                  </div>
                  <p className="mt-2 whitespace-pre-wrap text-sm text-foreground">
                    {activeComment.reply_draft}
                  </p>
                </div>
              ) : (
                <div className="space-y-3 rounded-lg border border-border p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <label
                      htmlFor="inbox-reply-textarea"
                      className="text-sm font-semibold text-foreground"
                    >
                      人设回复草稿
                    </label>
                    <div className="flex items-center gap-2">
                      {activeComment.reply_qc_passed !== null && (
                        <Badge tone={activeComment.reply_qc_passed ? "success" : "warning"}>
                          {activeComment.reply_qc_passed ? "语气与风控通过" : "建议微调后再发"}
                        </Badge>
                      )}
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => void handleGenerateDraft(activeComment)}
                        disabled={busyAction === `draft-${activeComment.id}`}
                      >
                        <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                        {busyAction === `draft-${activeComment.id}`
                          ? "生成中…"
                          : activeComment.reply_draft
                            ? "重新生成草稿"
                            : "AI 生成人设草稿"}
                      </Button>
                    </div>
                  </div>

                  {activeComment.reply_qc_issues.length > 0 && (
                    <ul className="space-y-1 rounded-md bg-amber-50 p-2.5 text-xs text-amber-900">
                      {activeComment.reply_qc_issues.map((issue, idx) => (
                        <li key={idx}>• {issue}</li>
                      ))}
                    </ul>
                  )}

                  <textarea
                    id="inbox-reply-textarea"
                    rows={4}
                    value={activeReplyText}
                    onChange={(e) =>
                      setReplyDrafts((prev) => ({
                        ...prev,
                        [activeComment.id]: e.target.value,
                      }))
                    }
                    placeholder="点击「AI 生成人设草稿」或直接输入回复内容…"
                    className="w-full rounded-md border border-border bg-white p-3 text-sm text-foreground focus:border-primary focus:outline-none"
                  />

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                    <span className="text-xs text-muted-foreground">
                      {activeReplyText.length} / 500 字符 · 发送后将自动记录进该账号历史记忆
                    </span>
                    <div className="flex items-center gap-2">
                      {activeComment.status !== "IGNORED" && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => void handleIgnore(activeComment)}
                          disabled={busyAction === `ignore-${activeComment.id}`}
                        >
                          <EyeOff className="h-3.5 w-3.5" aria-hidden="true" />
                          忽略此条
                        </Button>
                      )}
                      <Button
                        size="sm"
                        onClick={() => setConfirmSend(activeComment)}
                        disabled={!activeReplyText.trim() || busyAction !== null}
                      >
                        <Send className="h-3.5 w-3.5" aria-hidden="true" />
                        批准并发送回复
                      </Button>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      </div>

      {/* Confirm Reply Dialog */}
      <ConfirmDialog
        open={Boolean(confirmSend)}
        onOpenChange={(open) => {
          if (!open) setConfirmSend(null);
        }}
        title="确认发送这条评论回复？"
        description={
          confirmSend
            ? `将以 ${fmtHandle(confirmSend.account_handle)} 的身份回复 @${confirmSend.author_username}，并自动写入该账号历史记忆。`
            : ""
        }
        confirmLabel="确认发送"
        onConfirm={() => void handleConfirmApproveReply()}
      />
    </main>
  );
}
