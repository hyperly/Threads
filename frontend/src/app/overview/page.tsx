"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { fetchOverviewDashboard, OverviewDashboard } from "@/lib/api";

export default function OverviewPage() {
  const [data, setData] = useState<OverviewDashboard | null>(null);
  const [loading, setLoading] = useState(false);
  const [msg, setMsg] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchOverviewDashboard();
      setData(res);
      setMsg("");
    } catch (err) {
      setMsg(`加载总览失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white px-6 py-3">
        <div className="mx-auto flex max-w-[1500px] items-center justify-between">
          <div>
            <h1 className="text-lg font-bold text-slate-900">PG-01 全局运营总览</h1>
            <p className="text-xs text-slate-500">待审队列 · 今明排期 · 授权/发布告警 · 各号日常/PR比例 · Top 浏览量帖子</p>
          </div>
          <button
            onClick={() => void load()}
            disabled={loading}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            {loading ? "刷新中..." : "刷新总览"}
          </button>
        </div>
        {msg && <div className="mx-auto mt-2 max-w-[1500px] rounded bg-rose-50 px-3 py-1.5 text-xs text-rose-700">{msg}</div>}
      </header>

      <main className="mx-auto max-w-[1500px] space-y-6 p-6">
        {/* KPI Row */}
        <section className="grid grid-cols-1 gap-4 sm:grid-cols-4">
          <Link href="/" className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-indigo-300">
            <p className="text-xs text-slate-500">今日待审核候选稿</p>
            <p className="mt-1 text-2xl font-bold text-indigo-700">{data?.pending_review_count ?? 0}</p>
            <p className="mt-1 text-[11px] text-slate-400">点击进入 PG-08 审核台 →</p>
          </Link>
          <Link href="/publish" className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-indigo-300">
            <p className="text-xs text-slate-500">今明两天待发排期</p>
            <p className="mt-1 text-2xl font-bold text-slate-900">{data?.today_tomorrow_schedule.length ?? 0}</p>
            <p className="mt-1 text-[11px] text-slate-400">点击进入 PG-09 泳道日历 →</p>
          </Link>
          <Link href="/analytics" className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-indigo-300">
            <p className="text-xs text-slate-500">待处理评论 (ENGAGE)</p>
            <p className="mt-1 text-2xl font-bold text-amber-600">{data?.pending_comments_count ?? 0}</p>
            <p className="mt-1 text-[11px] text-slate-400">点击进入 PG-10 评论互动 →</p>
          </Link>
          <Link href="/analytics" className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-indigo-300">
            <p className="text-xs text-slate-500">累计已发布帖子</p>
            <p className="mt-1 text-2xl font-bold text-emerald-700">{data?.published_total_count ?? 0}</p>
            <p className="mt-1 text-[11px] text-slate-400">查看浏览量与中位数倍数 →</p>
          </Link>
        </section>

        {/* Alerts */}
        {(data?.alerts.length ?? 0) > 0 && (
          <section className="rounded-xl border border-rose-200 bg-rose-50/70 p-4">
            <h2 className="mb-2 text-xs font-bold uppercase tracking-wide text-rose-800">
              账号与发布告警 ({data?.alerts.length})
            </h2>
            <ul className="space-y-1.5 text-xs">
              {data!.alerts.map((a, idx) => (
                <li key={idx} className="flex items-center justify-between rounded bg-white/80 px-3 py-2 text-rose-900">
                  <span>
                    <span className="mr-2 rounded bg-rose-100 px-1.5 py-0.5 font-mono text-[10px] font-bold">
                      {a.category}
                    </span>
                    {a.message}
                  </span>
                  <Link href="/test-api" className="text-indigo-700 underline">
                    去处理
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}

        {/* Account Weekly Daily/PR Ratio + Followers + Views */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-bold text-slate-900">各账号本周日常/PR 比例与涨粉表现</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-3 py-2">账号</th>
                  <th className="px-3 py-2 text-right">本周排期/已发</th>
                  <th className="px-3 py-2 text-right">日常贴</th>
                  <th className="px-3 py-2 text-right">PR 贴</th>
                  <th className="px-3 py-2">PR 占比（目标 30%–40%）</th>
                  <th className="px-3 py-2 text-right">最新粉丝数 (DATA-1)</th>
                  <th className="px-3 py-2 text-right">累计浏览量</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(data?.account_ratios ?? []).map((acct) => {
                  const pct = Math.round(acct.weekly_pr_ratio * 100);
                  const inTarget = acct.weekly_total === 0 || (pct >= 30 && pct <= 40);
                  return (
                    <tr key={acct.account_id} className="hover:bg-slate-50">
                      <td className="px-3 py-2.5 font-medium text-slate-900">
                        @{acct.handle} <span className="text-slate-400">({acct.display_name})</span>
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono">{acct.weekly_total}</td>
                      <td className="px-3 py-2.5 text-right font-mono">{acct.weekly_daily_count}</td>
                      <td className="px-3 py-2.5 text-right font-mono">{acct.weekly_pr_count}</td>
                      <td className="px-3 py-2.5">
                        <div className="flex items-center gap-2">
                          <div className="h-2 w-28 overflow-hidden rounded-full bg-slate-100">
                            <div
                              className={`h-full ${inTarget ? "bg-emerald-500" : "bg-amber-500"}`}
                              style={{ width: `${Math.min(100, pct)}%` }}
                            />
                          </div>
                          <span className="font-mono text-[11px]">{pct}%</span>
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono">
                        {acct.latest_followers !== null ? (
                          <span>
                            {acct.latest_followers}
                            {acct.followers_delta !== null && (
                              <span
                                className={`ml-1 text-[11px] ${
                                  acct.followers_delta >= 0 ? "text-emerald-600" : "text-rose-600"
                                }`}
                              >
                                ({acct.followers_delta >= 0 ? `+${acct.followers_delta}` : acct.followers_delta})
                              </span>
                            )}
                          </span>
                        ) : (
                          <span className="text-slate-400">未记录</span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono font-semibold text-indigo-700">
                        {acct.recent_views_total.toLocaleString()}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          {/* Today & Tomorrow Schedule */}
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-bold text-slate-900">今日与明日排期</h2>
            {(data?.today_tomorrow_schedule.length ?? 0) === 0 ? (
              <p className="text-xs text-slate-400">今明两天暂无待发排期。</p>
            ) : (
              <div className="space-y-2">
                {data!.today_tomorrow_schedule.map((item) => (
                  <div key={item.task_id} className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-800">@{item.account_handle}</span>
                      <span className="font-mono text-[11px] text-slate-500">
                        {new Date(item.scheduled_at).toLocaleString()}
                      </span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-slate-600">{item.body_preview}</p>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Top Posts by Views */}
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-bold text-slate-900">近期浏览量最高的帖子 (DATA-6)</h2>
            {(data?.top_posts_by_views.length ?? 0) === 0 ? (
              <p className="text-xs text-slate-400">暂无已发布帖子数据。</p>
            ) : (
              <div className="space-y-2">
                {data!.top_posts_by_views.map((p) => (
                  <div key={p.publish_task_id} className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-800">@{p.account_handle}</span>
                      <div className="flex items-center gap-2 font-mono">
                        <span className="font-bold text-indigo-700">{(p.views ?? 0).toLocaleString()} views</span>
                        {p.views_median_ratio !== null ? (
                          <span className="rounded bg-indigo-100 px-1.5 py-0.5 text-[10px] font-bold text-indigo-800">
                            {p.views_median_ratio}x 中位数
                          </span>
                        ) : (
                          <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[10px] text-slate-600">样本不足</span>
                        )}
                      </div>
                    </div>
                    <p className="mt-1 line-clamp-2 text-slate-600">{p.body}</p>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </main>
    </div>
  );
}
