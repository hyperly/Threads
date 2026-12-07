"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AccountItem,
  approveCommentReply,
  checkMemoryContradictions,
  ContradictionCheckResult,
  createMemory,
  DailyFollowerItem,
  deleteMemory,
  deletePublishedPost,
  draftCommentReply,
  ElementAnalyticsBoard,
  fetchAccounts,
  fetchDailyFollowers,
  fetchElementAnalytics,
  fetchMemories,
  fetchPostComments,
  fetchPublishedPostsAnalytics,
  importAccountHistory,
  PostCommentItem,
  PostMemoryItem,
  PublishedPostAnalyticsItem,
  PublishedPostsAnalyticsResponse,
  recordDailyFollowers,
  submitReviewConclusion,
  syncPostComments,
  triggerInsightsCollect,
} from "@/lib/api";

type TabKey = "posts" | "followers" | "memory" | "elements";

export default function AnalyticsView({
  initialTab = "posts",
  inboxMode = false,
}: {
  initialTab?: TabKey;
  inboxMode?: boolean;
}) {
  const [tab, setTab] = useState<TabKey>(initialTab);
  const [accounts, setAccounts] = useState<AccountItem[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [msg, setMsg] = useState("");

  // PG-10 Published Posts & ENGAGE
  const [sortBy, setSortBy] = useState<"views" | "engagement" | "published_at">("views");
  const [postsData, setPostsData] = useState<PublishedPostsAnalyticsResponse | null>(null);
  const [activePost, setActivePost] = useState<PublishedPostAnalyticsItem | null>(null);
  const [comments, setComments] = useState<PostCommentItem[]>([]);
  const [replyEdits, setReplyEdits] = useState<Record<string, string>>({});
  const [deleteReason, setDeleteReason] = useState("");
  const [deleteConfirm, setDeleteConfirm] = useState(false);

  // DATA-1 Followers
  const [followers, setFollowers] = useState<DailyFollowerItem[]>([]);
  const [followerCountInput, setFollowerCountInput] = useState("");

  // MEM Post Memory & Contradiction Check
  const [memories, setMemories] = useState<PostMemoryItem[]>([]);
  const [newMemoryBody, setNewMemoryBody] = useState("");
  const [contradictionDraft, setContradictionDraft] = useState("");
  const [contradictionRes, setContradictionRes] = useState<ContradictionCheckResult | null>(null);

  // FB-1 ~ FB-4 Element Board
  const [board, setBoard] = useState<ElementAnalyticsBoard | null>(null);
  const [wbCaseId, setWbCaseId] = useState("TH-DATING-005");
  const [wbPostIds, setWbPostIds] = useState("");
  const [wbConstraint, setWbConstraint] = useState("");

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [acctList, postsRes, flwList, memList, elemBoard] = await Promise.all([
        fetchAccounts(),
        fetchPublishedPostsAnalytics({ account_id: selectedAccountId || undefined, sort_by: sortBy }),
        fetchDailyFollowers(selectedAccountId || undefined),
        fetchMemories(selectedAccountId || undefined),
        fetchElementAnalytics(),
      ]);
      setAccounts(acctList);
      setPostsData(postsRes);
      setFollowers(flwList);
      setMemories(memList);
      setBoard(elemBoard);
      if (!selectedAccountId && acctList.length > 0) {
        setSelectedAccountId(acctList[0].id);
      }
    } catch (err) {
      setMsg(`加载数据失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  }, [selectedAccountId, sortBy]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const openPostDetail = async (post: PublishedPostAnalyticsItem) => {
    setActivePost(post);
    setDeleteReason("");
    setDeleteConfirm(false);
    try {
      const list = await fetchPostComments(post.publish_task_id);
      setComments(list);
      const map: Record<string, string> = {};
      list.forEach((c) => {
        if (c.reply_draft) map[c.id] = c.reply_draft;
      });
      setReplyEdits(map);
    } catch (err) {
      setMsg(`读取评论失败：${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleSyncComments = async () => {
    if (!activePost) return;
    setLoading(true);
    try {
      const res = await syncPostComments(activePost.publish_task_id);
      setComments(res.comments);
      setMsg(`同步完成：新增 ${res.synced_count} 条评论（含质疑 ${res.skepticism_detected} 条）`);
    } catch (err) {
      setMsg(`同步评论失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleDraftReply = async (commentId: string) => {
    setLoading(true);
    try {
      const updated = await draftCommentReply(commentId);
      setComments((prev) => prev.map((c) => (c.id === commentId ? updated : c)));
      if (updated.reply_draft) {
        setReplyEdits((prev) => ({ ...prev, [commentId]: updated.reply_draft || "" }));
      }
      setMsg("已生成人设回复草稿并完成 QC 检测");
    } catch (err) {
      setMsg(`生成回复草稿失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleApproveReply = async (commentId: string) => {
    const text = (replyEdits[commentId] || "").trim();
    if (!text) {
      setMsg("请先生成或填写回复内容");
      return;
    }
    setLoading(true);
    try {
      const updated = await approveCommentReply(commentId, { reply_text: text, approved_by: "operator" });
      setComments((prev) => prev.map((c) => (c.id === commentId ? updated : c)));
      setMsg("回复已批准发出，并同步写入账号帖子记忆（MEM）");
      await loadAll();
    } catch (err) {
      setMsg(`批准发送失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleDeletePost = async () => {
    if (!activePost) return;
    if (!deleteReason.trim() || !deleteConfirm) {
      setMsg("ENGAGE-5 要求填写删帖原因并勾选二次确认");
      return;
    }
    setLoading(true);
    try {
      const res = await deletePublishedPost(activePost.publish_task_id, {
        reason: deleteReason.trim(),
        confirm: true,
      });
      setMsg(`帖子已删除（状态: ${res.status}），对应记忆已标为「已删除」且仍参与矛盾检测`);
      setActivePost(null);
      await loadAll();
    } catch (err) {
      setMsg(`删帖失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleRecordFollowers = async () => {
    if (!selectedAccountId) return;
    setLoading(true);
    try {
      const count = followerCountInput.trim() ? Number(followerCountInput.trim()) : undefined;
      const res = await recordDailyFollowers({
        account_id: selectedAccountId,
        followers_count: Number.isFinite(count) ? count : undefined,
      });
      setMsg(`已记录 ${res.snapshot_date} 粉丝数：${res.followers_count}`);
      setFollowerCountInput("");
      await loadAll();
    } catch (err) {
      setMsg(`记录粉丝数失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleImportHistory = async () => {
    if (!selectedAccountId) return;
    setLoading(true);
    try {
      const res = await importAccountHistory(selectedAccountId);
      setMsg(`历史帖子导入完成：新增 ${res.imported_count} 条记忆`);
      await loadAll();
    } catch (err) {
      setMsg(`导入历史失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleCreateMemory = async () => {
    if (!selectedAccountId || !newMemoryBody.trim()) return;
    setLoading(true);
    try {
      await createMemory({ account_id: selectedAccountId, body: newMemoryBody.trim() });
      setNewMemoryBody("");
      setMsg("已新增帖子记忆并自动提取事实");
      await loadAll();
    } catch (err) {
      setMsg(`新增记忆失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleCheckContradiction = async () => {
    if (!selectedAccountId || !contradictionDraft.trim()) return;
    setLoading(true);
    try {
      const res = await checkMemoryContradictions(selectedAccountId, contradictionDraft.trim());
      setContradictionRes(res);
    } catch (err) {
      setMsg(`矛盾检测失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleCollectInsights = async () => {
    setLoading(true);
    try {
      const res = await triggerInsightsCollect();
      setMsg(`Insights 回收完成：新增 ${res.collected_count ?? 0} 条 D1/D3/D7 快照`);
      await loadAll();
    } catch (err) {
      setMsg(`回收失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleWriteback = async () => {
    const postIds = wbPostIds
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (postIds.length === 0 || !wbConstraint.trim()) {
      setMsg("请填写依据帖子 ID（逗号分隔）以及要写回的新约束内容");
      return;
    }
    setLoading(true);
    try {
      const res = await submitReviewConclusion(wbCaseId, {
        evidence_post_ids: postIds,
        new_constraints: [wbConstraint.trim()],
        summary_note: "来自元素看板的双周复盘写回",
      });
      setMsg(`已将复盘结论写回案例 ${res.case_id}（审计 ID: ${res.audit_id.slice(0, 8)}）`);
      setWbConstraint("");
      await loadAll();
    } catch (err) {
      setMsg(`写回失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="space-y-6 p-6">
      <section className="rounded-lg border border-border bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-bold text-foreground">
              {inboxMode ? "互动收件箱" : "数据与复盘"}
            </h1>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {inboxMode
                ? "集中同步已发布帖子的新增评论、自动标出质疑评论并审核发送回复"
                : "查看帖子浏览量与中位数表现、每日涨粉趋势、账号历史记忆与元素复盘"}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedAccountId}
              onChange={(e) => setSelectedAccountId(e.target.value)}
              aria-label="筛选账号"
              className="rounded-md border border-border bg-white px-2.5 py-1.5 text-xs"
            >
              <option value="">全部账号</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.handle.startsWith("@") ? a.handle : `@${a.handle}`} ({a.display_name})
                </option>
              ))}
            </select>
            <button
              onClick={() => void handleCollectInsights()}
              disabled={loading}
              className="rounded-md bg-primary px-3 py-1.5 text-xs font-semibold text-white hover:bg-primary/90 disabled:opacity-50"
            >
              回收帖子数据快照
            </button>
            <button
              onClick={() => void loadAll()}
              disabled={loading}
              className="rounded-md border border-border bg-white px-3 py-1.5 text-xs font-medium text-foreground hover:bg-muted"
            >
              刷新
            </button>
          </div>
        </div>
        {!inboxMode && (
          <div className="mt-3 flex flex-wrap gap-2">
            {(
              [
                ["posts", "帖子表现与互动"],
                ["followers", "粉丝增长"],
                ["memory", "账号历史记忆"],
                ["elements", "元素复盘看板"],
              ] as [TabKey, string][]
            ).map(([k, label]) => (
              <button
                key={k}
                onClick={() => setTab(k)}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                  tab === k ? "bg-slate-900 text-white" : "bg-muted text-slate-700 hover:bg-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        )}
        {msg && (
          <div className="mt-3 rounded-md bg-primary/10 px-3 py-1.5 text-xs font-medium text-primary">{msg}</div>
        )}
      </section>

      <div className="space-y-6">
        {/* TAB 1: PG-10 Published Posts + ENGAGE */}
        {tab === "posts" && (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm lg:col-span-7">
              <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
                <span className="text-xs font-bold text-slate-800">
                  已发布帖子列表（共 {postsData?.total_posts ?? 0} 条）
                </span>
                <div className="flex items-center gap-1.5 text-xs">
                  <span className="text-slate-500">排序：</span>
                  {(["views", "engagement", "published_at"] as const).map((s) => (
                    <button
                      key={s}
                      onClick={() => setSortBy(s)}
                      className={`rounded px-2 py-1 text-[11px] font-medium ${
                        sortBy === s ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {s === "views" ? "浏览量" : s === "engagement" ? "互动量" : "发布时间"}
                    </button>
                  ))}
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-3 py-2">账号 / 正文</th>
                      <th className="px-3 py-2 text-right">浏览量</th>
                      <th className="px-3 py-2 text-right">相对中位数</th>
                      <th className="px-3 py-2 text-right">互动量</th>
                      <th className="px-3 py-2 text-right">互动率</th>
                      <th className="px-3 py-2">操作</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(postsData?.items ?? []).map((p) => (
                      <tr
                        key={p.publish_task_id}
                        className={`hover:bg-slate-50 ${
                          activePost?.publish_task_id === p.publish_task_id ? "bg-indigo-50/50" : ""
                        }`}
                      >
                        <td className="max-w-[260px] px-3 py-2.5">
                          <div className="flex items-center gap-1.5">
                            <span className="font-semibold text-slate-800">@{p.account_handle}</span>
                            {p.is_deleted && (
                              <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-700">
                                已删帖
                              </span>
                            )}
                            {p.pending_comments_count > 0 && (
                              <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-800">
                                待复评论 {p.pending_comments_count}
                              </span>
                            )}
                          </div>
                          <p className="mt-0.5 line-clamp-2 text-[11px] text-slate-600">{p.body}</p>
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono font-bold text-indigo-700">
                          {p.views !== null ? p.views.toLocaleString() : "—"}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono">
                          {p.sample_insufficient ? (
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500">
                              样本不足({p.sample_count})
                            </span>
                          ) : (
                            <span className="rounded bg-indigo-100 px-1.5 py-0.5 text-[11px] font-bold text-indigo-800">
                              {p.views_median_ratio}x
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono">{p.engagement}</td>
                        <td className="px-3 py-2.5 text-right font-mono">
                          {p.engagement_rate !== null ? `${(p.engagement_rate * 100).toFixed(1)}%` : "—"}
                        </td>
                        <td className="px-3 py-2.5">
                          <button
                            onClick={() => void openPostDetail(p)}
                            className="rounded bg-slate-900 px-2 py-1 text-[11px] font-medium text-white hover:bg-slate-700"
                          >
                            详情/评论
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {/* Right Detail Drawer: Snapshots + Comments + Delete Post */}
            <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-5">
              {!activePost ? (
                <p className="text-xs text-slate-400">请在左侧点击任一已发布帖子的「详情/评论」查看 D1/D3/D7 数据、管理评论或删帖。</p>
              ) : (
                <>
                  <div className="border-b border-slate-100 pb-3">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-slate-900">@{activePost.account_handle} 帖子详情</span>
                      <span className="font-mono text-[11px] text-slate-400">{activePost.threads_post_id}</span>
                    </div>
                    <p className="mt-2 whitespace-pre-wrap rounded bg-slate-50 p-2.5 text-xs text-slate-700">
                      {activePost.body}
                    </p>
                  </div>

                  {/* Snapshots */}
                  <div>
                    <h3 className="mb-2 text-xs font-bold text-slate-800">多时点采集数据 (D1 / D3 / D7)</h3>
                    {activePost.snapshots.length === 0 ? (
                      <p className="text-xs text-slate-400">暂无快照，请点击右上角「回收 D1/D3/D7 Insights」。</p>
                    ) : (
                      <div className="grid grid-cols-3 gap-2 text-xs">
                        {activePost.snapshots.map((s) => (
                          <div key={s.post_age_days} className="rounded border border-slate-200 p-2">
                            <div className="font-mono font-bold text-indigo-700">D{s.post_age_days}</div>
                            <div className="mt-1 text-[11px] text-slate-600">
                              Views: <b>{s.views ?? "—"}</b>
                            </div>
                            <div className="text-[11px] text-slate-600">
                              互动: <b>{s.engagement}</b> (赞{s.likes}/评{s.replies})
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* ENGAGE Comments */}
                  <div className="border-t border-slate-100 pt-3">
                    <div className="mb-2 flex items-center justify-between">
                      <h3 className="text-xs font-bold text-slate-800">评论与人工批准回复 (ENGAGE-1 ~ 4)</h3>
                      <button
                        onClick={() => void handleSyncComments()}
                        disabled={loading}
                        className="rounded bg-indigo-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-indigo-700"
                      >
                        拉取新评论
                      </button>
                    </div>
                    <div className="space-y-2.5">
                      {comments.length === 0 && <p className="text-xs text-slate-400">暂无评论，点击「拉取新评论」同步。</p>}
                      {comments.map((c) => (
                        <div key={c.id} className="rounded-lg border border-slate-200 p-3 text-xs">
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-slate-800">@{c.author_username}</span>
                            <div className="flex gap-1">
                              {c.is_skepticism && (
                                <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-700">
                                  ⚠ 观众质疑
                                </span>
                              )}
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                                {c.status}
                              </span>
                            </div>
                          </div>
                          <p className="mt-1 text-slate-700">{c.comment_text}</p>
                          {c.status !== "REPLIED" ? (
                            <div className="mt-2 space-y-1.5">
                              <textarea
                                rows={2}
                                value={replyEdits[c.id] ?? c.reply_draft ?? ""}
                                onChange={(e) => setReplyEdits((prev) => ({ ...prev, [c.id]: e.target.value }))}
                                placeholder="点击下方生成人设回复草稿，或直接编辑..."
                                className="w-full rounded border border-slate-300 p-1.5 text-xs"
                              />
                              <div className="flex gap-2">
                                <button
                                  onClick={() => void handleDraftReply(c.id)}
                                  className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium hover:bg-slate-50"
                                >
                                  生成人设草稿 + QC
                                </button>
                                <button
                                  onClick={() => void handleApproveReply(c.id)}
                                  className="rounded bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700"
                                >
                                  批准并发送回复
                                </button>
                              </div>
                            </div>
                          ) : (
                            <div className="mt-2 rounded bg-emerald-50 p-2 text-[11px] text-emerald-800">
                              ✓ 已由 {c.approved_by} 批准发出：{c.reply_draft}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* ENGAGE-5 Delete Post */}
                  {!activePost.is_deleted && (
                    <div className="border-t border-rose-100 pt-3">
                      <h3 className="mb-2 text-xs font-bold text-rose-700">危险操作：删除已发布帖子 (ENGAGE-5)</h3>
                      <input
                        value={deleteReason}
                        onChange={(e) => setDeleteReason(e.target.value)}
                        placeholder="请输入删帖原因（必填，将留档审计）"
                        className="mb-2 w-full rounded border border-rose-200 px-2.5 py-1.5 text-xs"
                      />
                      <label className="mb-2 flex items-center gap-2 text-xs text-slate-700">
                        <input
                          type="checkbox"
                          checked={deleteConfirm}
                          onChange={(e) => setDeleteConfirm(e.target.checked)}
                        />
                        我确认删除该帖子（记忆将标为「已删除」且不再重发）
                      </label>
                      <button
                        onClick={() => void handleDeletePost()}
                        disabled={loading}
                        className="rounded bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
                      >
                        确认删帖
                      </button>
                    </div>
                  )}
                </>
              )}
            </section>
          </div>
        )}

        {/* TAB 2: DATA-1 Daily Followers */}
        {tab === "followers" && (
          <div className="space-y-4">
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-sm font-bold text-slate-900">记录今日粉丝数快照 (DATA-1)</h2>
              <div className="flex flex-wrap gap-3">
                <input
                  type="number"
                  value={followerCountInput}
                  onChange={(e) => setFollowerCountInput(e.target.value)}
                  placeholder="当前粉丝数（留空则自动拉取 / 模拟）"
                  className="w-64 rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
                <button
                  onClick={() => void handleRecordFollowers()}
                  disabled={loading || !selectedAccountId}
                  className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                >
                  记录今日快照
                </button>
              </div>
            </section>

            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-2.5">日期</th>
                    <th className="px-4 py-2.5">账号 ID</th>
                    <th className="px-4 py-2.5 text-right">粉丝总数</th>
                    <th className="px-4 py-2.5 text-right">较上次增量</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {followers.map((f) => (
                    <tr key={f.id}>
                      <td className="px-4 py-2 font-mono">{f.snapshot_date}</td>
                      <td className="px-4 py-2 font-mono text-slate-500">{f.account_id}</td>
                      <td className="px-4 py-2 text-right font-mono font-bold">{f.followers_count}</td>
                      <td className="px-4 py-2 text-right font-mono">
                        {f.delta_followers === null
                          ? "—"
                          : f.delta_followers >= 0
                          ? `+${f.delta_followers}`
                          : f.delta_followers}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          </div>
        )}

        {/* TAB 3: MEM Post Memory & Contradiction Detection */}
        {tab === "memory" && (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <section className="space-y-4 lg:col-span-5">
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="text-sm font-bold text-slate-900">历史帖子导入 & 手动维护 (MEM-1 / MEM-5)</h2>
                  <button
                    onClick={() => void handleImportHistory()}
                    disabled={loading || !selectedAccountId}
                    className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                  >
                    导入历史帖子
                  </button>
                </div>
                <textarea
                  rows={3}
                  value={newMemoryBody}
                  onChange={(e) => setNewMemoryBody(e.target.value)}
                  placeholder="手动补录一条该账号说过的话/发过的帖，系统将自动提取关系状态、办公方式、城市等事实..."
                  className="w-full rounded-lg border border-slate-300 p-2.5 text-xs"
                />
                <button
                  onClick={() => void handleCreateMemory()}
                  disabled={loading || !selectedAccountId}
                  className="mt-2 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  写入帖子记忆
                </button>
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="mb-2 text-sm font-bold text-slate-900">在线矛盾检测测试 (MEM-4)</h2>
                <textarea
                  rows={3}
                  value={contradictionDraft}
                  onChange={(e) => setContradictionDraft(e.target.value)}
                  placeholder="输入拟发布的草稿，测试是否与该账号历史记忆（含已删帖）冲突..."
                  className="w-full rounded-lg border border-slate-300 p-2.5 text-xs"
                />
                <button
                  onClick={() => void handleCheckContradiction()}
                  disabled={loading || !selectedAccountId}
                  className="mt-2 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-50"
                >
                  执行矛盾检测
                </button>
                {contradictionRes && (
                  <div
                    className={`mt-3 rounded-lg p-3 text-xs ${
                      contradictionRes.has_contradiction
                        ? "border border-rose-200 bg-rose-50 text-rose-900"
                        : "border border-emerald-200 bg-emerald-50 text-emerald-900"
                    }`}
                  >
                    <p className="font-bold">
                      {contradictionRes.has_contradiction
                        ? `⚠ 发现 ${contradictionRes.conflicts.length} 处人设记忆矛盾`
                        : "✓ 与历史记忆无矛盾"}
                    </p>
                    {contradictionRes.conflicts.map((c, idx) => (
                      <div key={idx} className="mt-1.5 rounded bg-white/80 p-2 text-[11px]">
                        <b>{c.conflict_field}</b>：历史曾说 <code>{c.previous_fact}</code> vs 本稿{" "}
                        <code>{c.draft_fact}</code> {c.is_deleted_post && "[来自已删帖]"}
                        <div className="mt-0.5 text-slate-500">原帖片段：{c.source_excerpt}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </section>

            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-7">
              <h2 className="mb-3 text-sm font-bold text-slate-900">帖子记忆列表（共 {memories.length} 条）</h2>
              <div className="space-y-2.5">
                {memories.map((m) => (
                  <div key={m.id} className="rounded-lg border border-slate-200 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-1.5">
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px]">{m.source_type}</span>
                        {m.is_deleted && (
                          <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-700">
                            已删除（仍参与矛盾检测）
                          </span>
                        )}
                      </div>
                      {!m.is_deleted && (
                        <button
                          onClick={async () => {
                            await deleteMemory(m.id);
                            await loadAll();
                          }}
                          className="text-[11px] text-rose-600 hover:underline"
                        >
                          标为已删除
                        </button>
                      )}
                    </div>
                    <p className="mt-1.5 text-slate-800">{m.body}</p>
                    {Object.keys(m.extracted_facts || {}).length > 0 && (
                      <div className="mt-1.5 font-mono text-[11px] text-indigo-700">
                        提取事实：{JSON.stringify(m.extracted_facts)}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </section>
          </div>
        )}

        {/* TAB 4: FB-1 ~ FB-4 Element Analytics Board */}
        {tab === "elements" && (
          <div className="space-y-6">
            {board && (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <p className="text-xs text-slate-500">案例库拆解元素总数</p>
                  <p className="mt-1 text-2xl font-bold text-slate-900">{board.total_elements}</p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <p className="text-xs text-slate-500">已发布帖子总数</p>
                  <p className="mt-1 text-2xl font-bold text-slate-900">{board.total_published_posts}</p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <p className="text-xs text-slate-500">观众质疑标记帖数 (FB-3)</p>
                  <p className="mt-1 text-2xl font-bold text-rose-600">{board.skepticism_flagged_posts}</p>
                </div>
              </div>
            )}

            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-sm font-bold text-slate-800">双周复盘结论写回案例约束 (FB-4)</h2>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
                <input
                  value={wbCaseId}
                  onChange={(e) => setWbCaseId(e.target.value)}
                  placeholder="案例编号，如 TH-DATING-005"
                  className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-mono"
                />
                <input
                  value={wbPostIds}
                  onChange={(e) => setWbPostIds(e.target.value)}
                  placeholder="依据帖子 ID（逗号分隔）"
                  className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
                <input
                  value={wbConstraint}
                  onChange={(e) => setWbConstraint(e.target.value)}
                  placeholder="新增约束内容（将自动附带日期与依据帖子）"
                  className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
                <button
                  onClick={() => void handleWriteback()}
                  disabled={loading}
                  className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  写回案例约束
                </button>
              </div>
            </section>

            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-4 py-3 font-semibold">Element ID</th>
                      <th className="px-4 py-3 font-semibold">角色</th>
                      <th className="px-4 py-3 font-semibold">所属案例</th>
                      <th className="px-4 py-3 text-right font-semibold">发布次</th>
                      <th className="px-4 py-3 text-right font-semibold">打回次</th>
                      <th className="px-4 py-3 text-right font-semibold">质疑次</th>
                      <th className="px-4 py-3 text-right font-semibold">Views</th>
                      <th className="px-4 py-3 text-right font-semibold">Likes</th>
                      <th className="px-4 py-3 text-right font-semibold">Replies</th>
                      <th className="px-4 py-3 text-right font-semibold">Element Score</th>
                      <th className="px-4 py-3 font-semibold">状态提示</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(board?.items ?? []).map((item) => (
                      <tr key={item.element_id} className="hover:bg-slate-50">
                        <td className="px-4 py-2.5 font-mono font-semibold text-indigo-700">{item.element_id}</td>
                        <td className="px-4 py-2.5">{item.role}</td>
                        <td className="px-4 py-2.5 text-slate-600">{item.case_title_zh}</td>
                        <td className="px-4 py-2.5 text-right">{item.use_count}</td>
                        <td className="px-4 py-2.5 text-right">{item.reject_count}</td>
                        <td className="px-4 py-2.5 text-right">{item.skeptic_count}</td>
                        <td className="px-4 py-2.5 text-right font-mono">{item.total_views}</td>
                        <td className="px-4 py-2.5 text-right font-mono">{item.total_likes}</td>
                        <td className="px-4 py-2.5 text-right font-mono">{item.total_replies}</td>
                        <td className="px-4 py-2.5 text-right font-mono font-bold text-slate-900">
                          {item.element_score.toFixed(2)}
                        </td>
                        <td className="px-4 py-2.5">
                          {item.skeptic_warning && (
                            <span className="mr-1 rounded bg-rose-100 px-1.5 py-0.5 text-[11px] font-semibold text-rose-800">
                              ⚠ 质疑警示
                            </span>
                          )}
                          {item.pending_constraint_suggestions.length > 0 && (
                            <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-medium text-amber-800">
                              待确认约束 ({item.pending_constraint_suggestions.length})
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        )}
      </div>
    </main>
  );
}
