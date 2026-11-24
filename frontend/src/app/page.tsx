"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  API_BASE,
  CandidateSummary,
  REJECTION_CATEGORIES,
  ReviewDeck,
  approveCandidate,
  executePublishTask,
  fetchPendingCandidates,
  fetchReviewDeck,
  generateCandidate,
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
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [deck, setDeck] = useState<ReviewDeck | null>(null);
  const [loading, setLoading] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string>("");

  // RV-3 confirmation checkbox
  const [productCheckConfirmed, setProductCheckConfirmed] = useState(false);

  // RV-1 rejection form
  const [showRejectForm, setShowRejectForm] = useState(false);
  const [rejectCategory, setRejectCategory] = useState<string>(REJECTION_CATEGORIES[0]);
  const [rejectElementId, setRejectElementId] = useState<string>("");
  const [rejectDetail, setRejectDetail] = useState<string>("");

  // Quick generator controls
  const [genGenre, setGenGenre] = useState<"short-story" | "chat-log" | "profile-card" | "ask">("short-story");
  const [genTopic, setGenTopic] = useState<string>("今天是个好天气");
  const [genWantPr, setGenWantPr] = useState(false);

  const loadQueue = useCallback(async () => {
    setLoading(true);
    try {
      const items = await fetchPendingCandidates();
      setQueue(items);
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
    setShowRejectForm(false);
    setRejectDetail("");
    fetchReviewDeck(selectedId)
      .then((d) => {
        setDeck(d);
        const firstElem = d.right_column.element_breakdown[0]?.element_id ?? "";
        setRejectElementId(firstElem);
      })
      .catch((err) => setStatusMsg(`加载审核卡片失败：${err instanceof Error ? err.message : String(err)}`));
  }, [selectedId]);

  const handleQuickGenerate = async () => {
    setLoading(true);
    setStatusMsg("");
    try {
      const res = await generateCandidate({
        genre: genGenre,
        topic: genTopic.trim() || "今天是个好天气",
        want_pr: genWantPr && genGenre !== "ask",
        fit_point: "muay thai",
      });
      if (res.candidate) {
        setStatusMsg(`已生成候选稿 ${res.candidate.id.slice(0, 8)}（门禁通过）`);
        await loadQueue();
        setSelectedId(res.candidate.id);
      } else {
        setStatusMsg("生成结果未通过门禁，未进入审核队列");
      }
    } catch (err) {
      setStatusMsg(`生成失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleApprove = async (publishNow: boolean) => {
    if (!deck) return;
    setLoading(true);
    try {
      const res = await approveCandidate(deck.candidate_id, {
        product_check_confirmed: productCheckConfirmed,
        schedule_publish: true,
      });
      if (publishNow && res.publish_task) {
        const pub = await executePublishTask(res.publish_task.id);
        setStatusMsg(`已通过并发布：post_id=${pub.threads_post_id ?? pub.status}`);
      } else {
        setStatusMsg(`已审核通过并创建发布任务 (${res.publish_task?.id.slice(0, 8) ?? ""})`);
      }
      await loadQueue();
    } catch (err) {
      setStatusMsg(`通过失败：${err instanceof Error ? err.message : String(err)}`);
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

  return (
    <div className="flex min-h-screen flex-col">
      {/* Top Bar */}
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white px-6 py-3">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <h1 className="text-lg font-bold tracking-tight text-slate-900">Threads 内容内核 · 三栏审核台</h1>
            <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700">
              待审 {queue.length} 条
            </span>
            <Link
              href="/analytics"
              className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              元素效果与复盘看板 →
            </Link>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              value={genTopic}
              onChange={(e) => setGenTopic(e.target.value)}
              placeholder="输入选题主题..."
              className="w-40 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
            />
            <select
              value={genGenre}
              onChange={(e) => setGenGenre(e.target.value as typeof genGenre)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium"
            >
              <option value="short-story">short-story 短故事</option>
              <option value="chat-log">chat-log 聊天截图</option>
              <option value="profile-card">profile-card 资料卡</option>
              <option value="ask">ask 提问</option>
            </select>
            <label className="flex items-center gap-1 text-xs text-slate-600">
              <input
                type="checkbox"
                checked={genWantPr}
                onChange={(e) => setGenWantPr(e.target.checked)}
                disabled={genGenre === "ask"}
              />
              尝试 PR 植入
            </label>
            <button
              onClick={handleQuickGenerate}
              disabled={loading}
              className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
            >
              + 生成一条候选
            </button>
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
          <p className="mt-1 text-sm text-slate-500">点击右上角「+ 生成一条候选」即可通过 P0-2 管道生成并进入审核台。</p>
        </main>
      ) : (
        <main className="mx-auto grid w-full max-w-[1600px] flex-1 grid-cols-1 gap-5 p-6 lg:grid-cols-12">
          {/* LEFT COLUMN: Reference Case Archive */}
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

          {/* MIDDLE COLUMN: Candidate Draft & Rendered Asset */}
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

              <div className="whitespace-pre-wrap rounded-xl border border-slate-100 bg-slate-50 p-4 text-[15px] leading-relaxed text-slate-900">
                {deck.middle_column.body}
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

          {/* RIGHT COLUMN: Element Breakdown, Constraints, Flags & Actions */}
          <section className="flex flex-col gap-4 lg:col-span-4">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500">
              右栏 · 元素拆解、约束检查与审核决策
            </h2>

            {/* Risk & Status Flags */}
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

            {/* Element Breakdown */}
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

            {/* Inherited Constraints */}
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

            {/* Review Decision Panel */}
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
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
                  disabled={loading || approveBlockedByRv3}
                  className="flex-1 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  通过并立即发布
                </button>
                <button
                  onClick={() => void handleApprove(false)}
                  disabled={loading || approveBlockedByRv3}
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
