"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  API_BASE,
  AccountItem,
  CandidateSummary,
  REJECTION_CATEGORIES,
  ReviewDeck,
  approveCandidate,
  editCandidate,
  executePublishTask,
  fetchAccounts,
  fetchPendingCandidates,
  fetchReviewDeck,
  regenerateCandidate,
  rejectCandidate,
} from "@/lib/api";

function HighlightedText({ text, spans }: { text: string; spans: number[][] }) {
  if (!spans || spans.length === 0) {
    return <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-700">{text}</p>;
  }
  const sorted = [...spans].sort((a, b) => a[0] - b[0]);
  const parts: React.ReactNode[] = [];
  let cursor = 0;
  sorted.forEach(([start, end], idx) => {
    const safeStart = Math.max(cursor, Math.min(start, text.length));
    const safeEnd = Math.max(safeStart, Math.min(end, text.length));
    if (safeStart > cursor) {
      parts.push(<span key={`p-${idx}`}>{text.slice(cursor, safeStart)}</span>);
    }
    if (safeEnd > safeStart) {
      parts.push(
        <mark key={`m-${idx}`} className="rounded bg-amber-100 px-0.5 text-slate-900">
          {text.slice(safeStart, safeEnd)}
        </mark>,
      );
    }
    cursor = safeEnd;
  });
  if (cursor < text.length) {
    parts.push(<span key="tail">{text.slice(cursor)}</span>);
  }
  return <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-700">{parts}</p>;
}

export default function ReviewConsolePage() {
  const [queue, setQueue] = useState<CandidateSummary[]>([]);
  const [accounts, setAccounts] = useState<AccountItem[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState<string>("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [deck, setDeck] = useState<ReviewDeck | null>(null);
  const [loading, setLoading] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string>("");

  // RV-3 confirmation checkbox
  const [productCheckConfirmed, setProductCheckConfirmed] = useState(false);
  // Persona-Account mismatch confirmation checkbox
  const [allowAccountMismatch, setAllowAccountMismatch] = useState(false);

  // Schedule datetime picker (default +1 hour)
  const [scheduledAt, setScheduledAt] = useState<string>(() => {
    const d = new Date(Date.now() + 3600 * 1000);
    const pad = (n: number) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  });

  // RV-1 rejection form
  const [showRejectForm, setShowRejectForm] = useState(false);
  const [rejectCategory, setRejectCategory] = useState<string>(REJECTION_CATEGORIES[0]);
  const [rejectElementId, setRejectElementId] = useState<string>("");
  const [rejectDetail, setRejectDetail] = useState<string>("");

  // PRD-v5.1 REVIEW-3: Direct edit & partial regenerate
  const [isEditingBody, setIsEditingBody] = useState(false);
  const [editedBody, setEditedBody] = useState("");
  const [regenInstruction, setRegenInstruction] = useState("");

  const loadQueue = useCallback(async () => {
    setLoading(true);
    try {
      const [items, accs] = await Promise.all([fetchPendingCandidates(), fetchAccounts("ACTIVE")]);
      setQueue(items);
      setAccounts(accs);
      if (accs.length > 0) {
        setSelectedAccountId((prev) => prev || accs[0].id);
      }
      if (items.length > 0) {
        setSelectedId((prev) => (prev && items.some((i) => i.id === prev) ? prev : items[0].id));
      } else {
        setSelectedId(null);
        setDeck(null);
      }
    } catch (err) {
      setStatusMsg(`加载待审核队列失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  useEffect(() => {
    if (!selectedId) return;
    setProductCheckConfirmed(false);
    setAllowAccountMismatch(false);
    setShowRejectForm(false);
    setIsEditingBody(false);
    setRegenInstruction("");
    setRejectDetail("");
    fetchReviewDeck(selectedId)
      .then((d) => {
        setDeck(d);
        setEditedBody(d.middle_column.body);
        const firstElem = d.right_column.element_breakdown[0]?.element_id ?? "";
        setRejectElementId(firstElem);
        const boundAcc = d.right_column.persona?.bound_account_id;
        if (boundAcc && accounts.some((a) => a.id === boundAcc)) {
          setSelectedAccountId(boundAcc);
        }
      })
      .catch((err) => setStatusMsg(`加载审核卡片失败：${err instanceof Error ? err.message : String(err)}`));
  }, [selectedId, accounts]);

  const handleApprove = async (publishNow: boolean) => {
    if (!deck) return;
    setLoading(true);
    try {
      const res = await approveCandidate(deck.candidate_id, {
        product_check_confirmed: productCheckConfirmed,
        schedule_publish: true,
        scheduled_at: !publishNow && scheduledAt ? new Date(scheduledAt).toISOString() : undefined,
        account_id: selectedAccountId || undefined,
        allow_account_mismatch: allowAccountMismatch,
      });
      if (publishNow && res.publish_task) {
        const pub = await executePublishTask(res.publish_task.id);
        setStatusMsg(
          pub.status === "PUBLISHED"
            ? `已通过并发布：post_id=${pub.threads_post_id}`
            : `发布失败 (${pub.status})：${pub.error_message ?? ""}`,
        );
      } else {
        setStatusMsg(
          `已审核通过并排期至 ${scheduledAt ? new Date(scheduledAt).toLocaleString() : "立即"}，可前往「4. 排期与发布」查看和管理。`,
        );
      }
      await loadQueue();
    } catch (err) {
      setStatusMsg(`通过失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleSaveDirectEdit = async () => {
    if (!deck || !editedBody.trim()) return;
    setLoading(true);
    try {
      const res = await editCandidate(deck.candidate_id, {
        body: editedBody.trim(),
        edit_note: "审核台直接改字",
      });
      setDeck(res.review_deck);
      setEditedBody(res.review_deck.middle_column.body);
      setIsEditingBody(false);
      setStatusMsg(
        `修改已保存并自动重跑 QC 检测（AI 味 ${res.review_deck.right_column.ai_flavor_score_100 ?? 0}/100，已保留历史版本）。`,
      );
    } catch (err) {
      setStatusMsg(`保存修改失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handlePartialRegen = async (scope: "hook" | "ending" | "brand_line" | "chat_dialogue" | "full") => {
    if (!deck) return;
    setLoading(true);
    try {
      const res = await regenerateCandidate(deck.candidate_id, {
        scope,
        instruction: regenInstruction.trim(),
      });
      setDeck(res.review_deck);
      setEditedBody(res.review_deck.middle_column.body);
      setRegenInstruction("");
      setStatusMsg(
        `已完成重生成 (${scope}) 并自动重跑 QC 检测（当前历史版本数：${res.review_deck.right_column.version_history?.length ?? 0}）。`,
      );
    } catch (err) {
      setStatusMsg(`重生成失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleReject = async () => {
    if (!deck) return;
    setLoading(true);
    try {
      const res = await rejectCandidate(deck.candidate_id, {
        category: rejectCategory,
        target_element_id: rejectElementId || undefined,
        detail: rejectDetail,
      });
      setStatusMsg(
        res.constraint_suggestion_triggered
          ? `已打回，且元素 ${rejectElementId} 累计打回满 3 次，已触发 RV-2 待确认约束建议！`
          : `已打回候选稿（原因：${rejectCategory}）`,
      );
      setShowRejectForm(false);
      await loadQueue();
    } catch (err) {
      setStatusMsg(`打回失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const approveBlockedByRv3 = Boolean(deck?.right_column.flags.needs_product_check && !productCheckConfirmed);
  const approveBlockedByGate = deck?.review_status === "GATE_BLOCKED" || deck?.right_column.gate_passed === false;
  const boundAccountId = deck?.right_column.persona?.bound_account_id ?? null;
  const hasAccountMismatch = Boolean(boundAccountId && selectedAccountId && boundAccountId !== selectedAccountId);
  const approveBlocked = approveBlockedByGate || approveBlockedByRv3 || (hasAccountMismatch && !allowAccountMismatch);

  return (
    <div className="flex min-h-[calc(100vh-48px)] flex-col">
      {/* Sub-header */}
      <header className="border-b border-slate-200 bg-white px-6 py-3">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <h1 className="text-base font-bold tracking-tight text-slate-900">三栏式人工审核台</h1>
            <button
              onClick={() => void loadQueue()}
              title="点击刷新待审队列"
              className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
            >
              待审 {queue.length} 条 ↻
            </button>
            <Link
              href="/publish"
              className="rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              查看排期队列 →
            </Link>
          </div>

          <div className="flex items-center gap-2">
            <Link
              href="/studio"
              className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              + 去「选题与组装配置」生成新帖子
            </Link>
            <button
              onClick={() => void loadQueue()}
              disabled={loading}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              刷新队列
            </button>
          </div>
        </div>
        {statusMsg && (
          <div className="mx-auto mt-2 max-w-[1600px] rounded-md bg-slate-100 px-3 py-1.5 text-xs text-slate-700">
            {statusMsg}
          </div>
        )}
      </header>

      {/* Queue Selector Strip */}
      {queue.length > 0 && (
        <div className="border-b border-slate-200 bg-slate-50 px-6 py-2">
          <div className="mx-auto flex max-w-[1600px] gap-2 overflow-x-auto">
            {queue.map((item, idx) => (
              <button
                key={item.id}
                onClick={() => setSelectedId(item.id)}
                className={`shrink-0 rounded-lg border px-3 py-1.5 text-left text-xs transition ${
                  item.id === selectedId
                    ? "border-indigo-500 bg-indigo-50 font-semibold text-indigo-900"
                    : "border-slate-200 bg-white text-slate-600 hover:border-slate-300"
                }`}
              >
                #{idx + 1} · {item.genre} · {item.post_type}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Three-Column Review Deck */}
      {!deck ? (
        <main className="mx-auto flex max-w-2xl flex-1 flex-col items-center justify-center p-10 text-center">
          <p className="text-base font-medium text-slate-700">当前没有待审核的候选内容</p>
          <p className="mt-1 text-sm text-slate-500">请前往「2. 选题与组装配置」输入主题、预览组装计划并生成文案。</p>
          <Link
            href="/studio"
            className="mt-4 rounded-xl bg-indigo-600 px-5 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            前往选题与组装配置 →
          </Link>
        </main>
      ) : (
        <main className="mx-auto grid w-full max-w-[1600px] flex-1 grid-cols-1 gap-5 p-6 lg:grid-cols-12">
          {/* LEFT COLUMN */}
          <section className="flex flex-col gap-4 lg:col-span-4">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500">
              左栏 · 引用案例原帖存档（结构高亮）
            </h2>
            {deck.left_column.reference_cases.map((refCase) => (
              <div key={refCase.case_id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-xs font-bold text-indigo-700">{refCase.case_id}</span>
                  <div className="flex gap-1.5 text-[11px]">
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-700">{refCase.form}</span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-700">{refCase.usage_scope}</span>
                    <span
                      className={`rounded px-2 py-0.5 font-medium ${
                        refCase.evidence_level === "仅首帖"
                          ? "bg-amber-50 text-amber-800"
                          : "bg-emerald-50 text-emerald-700"
                      }`}
                    >
                      证据：{refCase.evidence_level}
                    </span>
                  </div>
                </div>
                <p className="mb-2 text-xs font-semibold text-slate-800">{refCase.title_zh}</p>
                <div className="rounded-lg bg-slate-50 p-3">
                  <HighlightedText text={refCase.archive_text} spans={refCase.highlight_spans} />
                </div>
              </div>
            ))}
          </section>

          {/* MIDDLE COLUMN */}
          <section className="flex flex-col gap-4 lg:col-span-4">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500">中栏 · 候选成稿与渲染图</h2>
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
                <span className="rounded-full bg-slate-900 px-2.5 py-0.5 font-semibold text-white">
                  {deck.middle_column.genre}
                </span>
                <span
                  className={`rounded-full px-2.5 py-0.5 font-semibold ${
                    deck.middle_column.post_type === "PR贴"
                      ? "bg-purple-100 text-purple-800"
                      : "bg-slate-100 text-slate-700"
                  }`}
                >
                  {deck.middle_column.post_type}
                </span>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-slate-600">
                  载体：{deck.middle_column.embed_carrier}
                </span>
                <span className="ml-auto font-mono text-slate-500">
                  {deck.middle_column.char_count} / 500 字符 · AI味 {deck.middle_column.ai_flavor_score.toFixed(2)}
                </span>
              </div>

              {deck.middle_column.fit_point && (
                <div className="mb-3 rounded-lg border border-purple-100 bg-purple-50 px-3 py-1.5 text-xs text-purple-900">
                  契合点 (fit_point)：<strong>{deck.middle_column.fit_point}</strong>
                </div>
              )}

              {isEditingBody ? (
                <div className="space-y-2">
                  <textarea
                    rows={7}
                    value={editedBody}
                    onChange={(e) => setEditedBody(e.target.value)}
                    className="w-full rounded-xl border border-indigo-300 bg-white p-3 text-sm leading-relaxed text-slate-900"
                  />
                  <div className="flex items-center justify-between text-xs">
                    <span className={editedBody.length > 500 ? "font-bold text-rose-600" : "text-slate-500"}>
                      {editedBody.length} / 500 字符
                    </span>
                    <div className="flex gap-2">
                      <button
                        onClick={() => {
                          setIsEditingBody(false);
                          setEditedBody(deck.middle_column.body);
                        }}
                        className="rounded-lg border border-slate-300 px-3 py-1 font-medium text-slate-600"
                      >
                        取消
                      </button>
                      <button
                        onClick={() => void handleSaveDirectEdit()}
                        disabled={loading || editedBody.length > 500}
                        className="rounded-lg bg-indigo-600 px-3 py-1 font-semibold text-white hover:bg-indigo-700 disabled:opacity-40"
                      >
                        保存并重跑 QC
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="whitespace-pre-wrap rounded-xl border border-slate-100 bg-slate-50 p-4 text-[15px] leading-relaxed text-slate-900">
                  {deck.middle_column.body}
                </div>
              )}

              {/* REVIEW-3: Direct Edit & Partial/Full Regenerate Toolbar */}
              <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold text-slate-700">审改与重生成（REVIEW-3 · 自动重检并留版本）</span>
                  {!isEditingBody && (
                    <button
                      onClick={() => setIsEditingBody(true)}
                      className="rounded border border-indigo-300 bg-white px-2.5 py-0.5 font-semibold text-indigo-700 hover:bg-indigo-50"
                    >
                      ✎ 直接改字
                    </button>
                  )}
                </div>
                <input
                  value={regenInstruction}
                  onChange={(e) => setRegenInstruction(e.target.value)}
                  placeholder="可选：附一句修改原因（如：开头更直接、语气更克制）"
                  className="mb-2 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                />
                <div className="flex flex-wrap gap-1.5">
                  <button
                    onClick={() => void handlePartialRegen("hook")}
                    disabled={loading}
                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 font-medium hover:bg-slate-100"
                  >
                    重写开头
                  </button>
                  <button
                    onClick={() => void handlePartialRegen("ending")}
                    disabled={loading}
                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 font-medium hover:bg-slate-100"
                  >
                    重写结尾
                  </button>
                  <button
                    onClick={() => void handlePartialRegen("brand_line")}
                    disabled={loading}
                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 font-medium hover:bg-slate-100"
                  >
                    重写品牌句
                  </button>
                  <button
                    onClick={() => void handlePartialRegen("full")}
                    disabled={loading}
                    className="rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 font-semibold text-indigo-700 hover:bg-indigo-100"
                  >
                    整条重写
                  </button>
                </div>
              </div>

              {deck.middle_column.rendered_asset_url && (
                <div className="mt-4 overflow-hidden rounded-xl border border-slate-200">
                  <div className="bg-slate-100 px-3 py-1.5 text-[11px] font-medium text-slate-600">
                    确定性渲染资产预览 ({deck.middle_column.rendered_asset_url})
                  </div>
                  {deck.middle_column.rendered_asset_url.endsWith(".png") ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={`${API_BASE}${deck.middle_column.rendered_asset_url}`}
                      alt="Rendered asset"
                      className="w-full object-contain"
                    />
                  ) : (
                    <iframe
                      src={`${API_BASE}${deck.middle_column.rendered_asset_url}`}
                      title="Rendered asset snapshot"
                      className="h-[420px] w-full bg-white"
                    />
                  )}
                </div>
              )}

              <div className="mt-4">
                <h3 className="mb-1.5 text-xs font-semibold text-slate-600">建议评论切入角</h3>
                <ul className="list-disc space-y-1 pl-4 text-xs text-slate-600">
                  {deck.middle_column.comment_angles.map((angle, i) => (
                    <li key={i}>{angle}</li>
                  ))}
                </ul>
              </div>
            </div>
          </section>

          {/* RIGHT COLUMN */}
          <section className="flex flex-col gap-4 lg:col-span-4">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500">
              右栏 · 人设对照、元素拆解与选号发布
            </h2>

            {deck.right_column.persona && (
              <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-bold text-indigo-950">
                    写作人设：{deck.right_column.persona.name}
                  </span>
                  {deck.right_column.persona.bound_account_handle && (
                    <span className="rounded bg-indigo-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-indigo-800">
                      绑定账号 {deck.right_column.persona.bound_account_handle}
                    </span>
                  )}
                </div>
                {deck.right_column.persona.backstory && (
                  <p className="mt-1.5 text-xs text-slate-600">{deck.right_column.persona.backstory}</p>
                )}
                <div className="mt-2 flex flex-wrap gap-1.5 text-[11px] text-slate-600">
                  {Boolean(deck.right_column.persona.writing_style?.casing) && (
                    <span className="rounded bg-white px-2 py-0.5 font-mono">
                      casing: {String(deck.right_column.persona.writing_style.casing)}
                    </span>
                  )}
                  {deck.right_column.persona.must_avoid_topics.length > 0 && (
                    <span className="rounded bg-white px-2 py-0.5 text-rose-700">
                      避忌：{deck.right_column.persona.must_avoid_topics.join(", ")}
                    </span>
                  )}
                </div>
              </div>
            )}

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex flex-wrap gap-2 text-xs">
                <span
                  className={`rounded-md px-2 py-1 font-medium ${
                    deck.right_column.flags.evidence_level === "仅首帖"
                      ? "bg-amber-100 text-amber-900"
                      : "bg-emerald-100 text-emerald-900"
                  }`}
                >
                  证据：{deck.right_column.flags.evidence_level}
                </span>
                {deck.right_column.flags.is_concept && (
                  <span className="rounded-md bg-blue-100 px-2 py-1 font-medium text-blue-900">
                    is_concept（虚构概念稿）
                  </span>
                )}
                {deck.right_column.flags.needs_product_check && (
                  <span className="rounded-md bg-rose-100 px-2 py-1 font-semibold text-rose-900">
                    needs_product_check（需人工核对产品功能）
                  </span>
                )}
              </div>
              {deck.right_column.flags.downgrade_reason && (
                <p className="mt-2 rounded bg-slate-50 p-2 text-xs text-slate-600">
                  降级说明：{deck.right_column.flags.downgrade_reason}
                </p>
              )}
              {deck.right_column.gate_warnings.length > 0 && (
                <div className="mt-2 space-y-1">
                  {deck.right_column.gate_warnings.map((w, i) => (
                    <p key={i} className="rounded bg-amber-50 px-2 py-1 text-xs text-amber-800">
                      {w}
                    </p>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="mb-2 flex items-center justify-between text-xs">
                <h3 className="font-bold text-slate-800">发布前核心 Checklist（人设 / 记忆 / AI 味）</h3>
                {approveBlockedByGate ? (
                  <span className="rounded bg-rose-100 px-2 py-0.5 font-bold text-rose-800">⚠ 门禁阻断 · 需人工改写</span>
                ) : (
                  <span className="rounded bg-emerald-100 px-2 py-0.5 font-bold text-emerald-800">✓ 门禁通过</span>
                )}
              </div>

              {/* 3 Core Checklist Pills */}
              {(() => {
                const checks = deck.right_column.gate_checks || [];
                const qg7 = checks.find((c) => c.rule_id === "QG-7");
                const memConflicts = deck.right_column.memory_conflicts || [];
                const aiScore100 =
                  deck.right_column.ai_flavor_score_100 ?? Math.round(deck.middle_column.ai_flavor_score * 100);
                return (
                  <div className="mb-3 space-y-1.5 text-xs">
                    <div className="grid grid-cols-3 gap-1.5 text-[11px]">
                      <div
                        className={`rounded px-2 py-1.5 font-semibold ${
                          qg7 && !qg7.passed ? "bg-rose-50 text-rose-800" : "bg-emerald-50 text-emerald-800"
                        }`}
                      >
                        {qg7 && !qg7.passed ? "✗ 人设违规" : "✓ 符合人设"}
                      </div>
                      <div
                        className={`rounded px-2 py-1.5 font-semibold ${
                          memConflicts.length > 0 ? "bg-rose-50 text-rose-800" : "bg-emerald-50 text-emerald-800"
                        }`}
                      >
                        {memConflicts.length > 0 ? `✗ 记忆冲突(${memConflicts.length})` : "✓ 无过往矛盾"}
                      </div>
                      <div
                        className={`rounded px-2 py-1.5 font-semibold ${
                          aiScore100 > 40 ? "bg-rose-50 text-rose-800" : "bg-emerald-50 text-emerald-800"
                        }`}
                      >
                        {aiScore100 > 40 ? `✗ AI味高(${aiScore100})` : `✓ 无AI味(${aiScore100})`}
                      </div>
                    </div>
                    {qg7 && !qg7.passed && (
                      <p className="rounded border border-rose-200 bg-rose-50 p-2 text-[11px] text-rose-800">
                        <strong>人设校验失败 (QG-7)：</strong>
                        {qg7.message}
                      </p>
                    )}
                    {memConflicts.map((mc, idx) => (
                      <p key={idx} className="rounded border border-rose-200 bg-rose-50 p-2 text-[11px] text-rose-800">
                        <strong>过往记忆矛盾 ({mc.rule_id})：</strong>
                        {mc.message}
                      </p>
                    ))}
                  </div>
                );
              })()}

              <div className="mb-2 flex items-center justify-between text-xs">
                <h3 className="font-bold text-slate-700">AI 味 11 项明细（QC-1）</h3>
                <span className="font-mono font-bold text-indigo-700">
                  {deck.right_column.ai_flavor_score_100 ?? Math.round(deck.middle_column.ai_flavor_score * 100)} / 100
                </span>
              </div>
              {(deck.right_column.ai_flavor_breakdown || []).length > 0 ? (
                <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                  {(deck.right_column.ai_flavor_breakdown || []).map((item) => (
                    <div
                      key={item.item_key}
                      className={`flex items-center justify-between rounded px-2 py-1 ${
                        item.score > 0 ? "bg-amber-50 text-amber-900" : "bg-slate-50 text-slate-500"
                      }`}
                    >
                      <span>{item.name}</span>
                      <span className="font-mono font-semibold">{item.score}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-[11px] text-slate-400">暂无 11 项细分数据</p>
              )}

              {(deck.right_column.self_audit_11 || []).length > 0 && (
                <div className="mt-3 border-t border-slate-100 pt-2.5 text-xs">
                  <h4 className="mb-1.5 font-bold text-slate-700">
                    Humanizer 11 项自检清单（
                    {(deck.right_column.self_audit_11 || []).filter((x) => x.passed).length}/11 通过）
                  </h4>
                  <div className="max-h-40 space-y-1 overflow-y-auto pr-1 text-[11px]">
                    {(deck.right_column.self_audit_11 || []).map((item) => (
                      <div
                        key={item.index}
                        className={`flex items-start gap-1.5 rounded px-2 py-1 ${
                          item.passed ? "bg-slate-50 text-slate-600" : "bg-rose-50 text-rose-800"
                        }`}
                      >
                        <span className="font-bold">{item.passed ? "✓" : "✗"}</span>
                        <span>
                          {item.index}. {item.question}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {deck.right_column.brand_substitution_check && (
                <div className="mt-3 border-t border-slate-100 pt-2.5 text-xs">
                  <h4 className="mb-1 font-bold text-slate-700">品牌替代测试（QC-4）</h4>
                  {deck.right_column.brand_substitution_check.verdict && (
                    <p
                      className={`mb-1.5 rounded p-2 text-[11px] font-medium ${
                        deck.right_column.brand_substitution_check.passed
                          ? "bg-emerald-50 text-emerald-800"
                          : "bg-rose-50 text-rose-800"
                      }`}
                    >
                      {deck.right_column.brand_substitution_check.verdict}
                    </p>
                  )}
                  <div className="space-y-1 text-[11px] text-slate-600">
                    {deck.right_column.brand_substitution_check.questions.map((q, idx) => (
                      <p key={idx}>
                        • <strong>{q.question}</strong> → {q.assessment}
                      </p>
                    ))}
                  </div>
                </div>
              )}

              {(deck.right_column.version_history || []).length > 0 && (
                <div className="mt-3 border-t border-slate-100 pt-2.5 text-[11px] text-slate-500">
                  已保留历史版本：<strong>{deck.right_column.version_history?.length}</strong> 个（最近一次：
                  {deck.right_column.version_history?.[deck.right_column.version_history.length - 1]?.action}）
                </div>
              )}
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-2 text-xs font-bold text-slate-700">元素借改明细</h3>
              <div className="space-y-2.5">
                {deck.right_column.element_breakdown.map((el) => (
                  <div key={el.element_id} className="rounded-lg border border-slate-100 bg-slate-50 p-2.5 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-bold text-slate-800">{el.element_id}</span>
                      <span className="rounded bg-white px-1.5 py-0.5 text-[11px] font-medium text-slate-600">
                        {el.slot} · {el.role}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-700">{el.borrowed_and_modified}</p>
                    <div className="mt-1.5 flex flex-wrap gap-2 text-[11px] text-slate-500">
                      <span>已发 {el.use_count} 次</span>
                      <span>打回 {el.reject_count} 次</span>
                      {el.skeptic_warning && (
                        <span className="font-semibold text-rose-600">⚠ 观众质疑累计 {el.skeptic_count} 次</span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-2 text-xs font-bold text-slate-700">继承约束逐条核对</h3>
              <ul className="space-y-1.5 text-xs">
                {deck.right_column.inherited_constraints_check.map((item, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <span className={item.passed ? "text-emerald-600" : "text-rose-600"}>
                      {item.passed ? "✓" : "✕"}
                    </span>
                    <span className="text-slate-700">{item.constraint}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="mb-3 space-y-2.5">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">选择发布账号</label>
                  <select
                    value={selectedAccountId}
                    onChange={(e) => setSelectedAccountId(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium"
                  >
                    {accounts.map((acc) => (
                      <option key={acc.id} value={acc.id}>
                        {acc.handle} · {acc.display_name} ({acc.status})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    指定排期发布时间（点击「仅通过并排期」时生效）
                  </label>
                  <input
                    type="datetime-local"
                    value={scheduledAt}
                    onChange={(e) => setScheduledAt(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                  />
                </div>
              </div>

              {hasAccountMismatch && (
                <label className="mb-3 flex cursor-pointer items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-950">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={allowAccountMismatch}
                    onChange={(e) => setAllowAccountMismatch(e.target.checked)}
                  />
                  <span>
                    <strong>人设与账号不一致警示：</strong>当前稿件按人设「{deck.right_column.persona?.name}」（默认绑定{" "}
                    {deck.right_column.persona?.bound_account_handle || boundAccountId}）生成，勾选后确认跨账号发布。
                  </span>
                </label>
              )}

              {deck.right_column.flags.needs_product_check && (
                <label className="mb-3 flex cursor-pointer items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 p-2.5 text-xs text-rose-900">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={productCheckConfirmed}
                    onChange={(e) => setProductCheckConfirmed(e.target.checked)}
                  />
                  <span>
                    <strong>RV-3 强制确认：</strong>已人工核对文中涉及的产品功能与品牌真值一致
                  </span>
                </label>
              )}

              <div className="flex flex-wrap gap-2">
                <button
                  onClick={() => void handleApprove(true)}
                  disabled={loading || approveBlocked}
                  className="flex-1 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  通过并立即发布
                </button>
                <button
                  onClick={() => void handleApprove(false)}
                  disabled={loading || approveBlocked}
                  className="rounded-lg border border-emerald-600 px-3 py-2 text-xs font-semibold text-emerald-700 hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  仅通过并排期
                </button>
                <button
                  onClick={() => setShowRejectForm((v) => !v)}
                  disabled={loading}
                  className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                >
                  打回
                </button>
              </div>

              {showRejectForm && (
                <div className="mt-3 space-y-2.5 rounded-lg border border-rose-200 bg-rose-50/50 p-3 text-xs">
                  <div>
                    <label className="mb-1 block font-semibold text-slate-700">打回分类 (RV-1 必选)</label>
                    <select
                      value={rejectCategory}
                      onChange={(e) => setRejectCategory(e.target.value)}
                      className="w-full rounded border border-slate-300 bg-white px-2 py-1.5"
                    >
                      {REJECTION_CATEGORIES.map((cat) => (
                        <option key={cat} value={cat}>
                          {cat}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block font-semibold text-slate-700">指向元素 (RV-1 必选)</label>
                    <select
                      value={rejectElementId}
                      onChange={(e) => setRejectElementId(e.target.value)}
                      className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 font-mono"
                    >
                      {deck.right_column.element_breakdown.map((el) => (
                        <option key={el.element_id} value={el.element_id}>
                          {el.element_id} ({el.slot} · {el.role})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block font-semibold text-slate-700">补充说明</label>
                    <textarea
                      rows={2}
                      value={rejectDetail}
                      onChange={(e) => setRejectDetail(e.target.value)}
                      placeholder="例如：品牌植入位置过于生硬"
                      className="w-full rounded border border-slate-300 bg-white px-2 py-1.5"
                    />
                  </div>
                  <button
                    onClick={() => void handleReject()}
                    disabled={loading || !rejectElementId}
                    className="w-full rounded-lg bg-rose-600 py-1.5 font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
                  >
                    确认结构化打回
                  </button>
                </div>
              )}
            </div>
          </section>
        </main>
      )}
    </div>
  );
}
