"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  ElementAnalyticsBoard,
  fetchElementAnalytics,
  submitReviewConclusion,
  triggerInsightsCollect,
} from "@/lib/api";

export default function AnalyticsPage() {
  const [board, setBoard] = useState<ElementAnalyticsBoard | null>(null);
  const [loading, setLoading] = useState(false);
  const [msg, setMsg] = useState("");

  // FB-4 writeback form state
  const [wbCaseId, setWbCaseId] = useState("TH-DATING-005");
  const [wbPostIds, setWbPostIds] = useState("");
  const [wbConstraint, setWbConstraint] = useState("");

  const loadBoard = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchElementAnalytics();
      setBoard(data);
    } catch (err) {
      setMsg(`加载元素看板失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadBoard();
  }, [loadBoard]);

  const handleCollectInsights = async () => {
    setLoading(true);
    try {
      const res = await triggerInsightsCollect();
      setMsg(`Insights 回收完成：新增 ${res.collected_count ?? 0} 条 D1/D3/D7 快照`);
      await loadBoard();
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
      await loadBoard();
    } catch (err) {
      setMsg(`写回失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white px-6 py-3">
        <div className="mx-auto flex max-w-[1500px] items-center justify-between">
          <div className="flex items-center gap-3">
            <h1 className="text-lg font-bold text-slate-900">元素级效果反馈与双周复盘看板 (FB-1 ~ FB-4)</h1>
            <Link
              href="/"
              className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              ← 返回三栏审核台
            </Link>
          </div>
          <div className="flex gap-2">
            <button
              onClick={() => void handleCollectInsights()}
              disabled={loading}
              className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              执行 D1/D3/D7 Insights 回收
            </button>
            <button
              onClick={() => void loadBoard()}
              disabled={loading}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              刷新
            </button>
          </div>
        </div>
        {msg && (
          <div className="mx-auto mt-2 max-w-[1500px] rounded bg-slate-100 px-3 py-1.5 text-xs text-slate-700">{msg}</div>
        )}
      </header>

      <main className="mx-auto max-w-[1500px] space-y-6 p-6">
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

        {/* FB-4 Biweekly Review Writeback Panel */}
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

        {/* Element Table */}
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
      </main>
    </div>
  );
}
