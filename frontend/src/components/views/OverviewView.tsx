"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { fetchOverviewDashboard, OverviewDashboard } from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";

export default function OverviewView() {
  const [data, setData] = useState<OverviewDashboard | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchOverviewDashboard();
      setData(res);
    } catch (err) {
      toast.error(`加载今日概览失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <main className="space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-lg font-bold text-foreground">今日概览</h1>
          <p className="mt-0.5 text-xs text-muted-foreground">
            查看今日待审核稿件、近期排期、账号与发布告警、各账号 PR 占比及热门帖子表现
          </p>
        </div>
        <Button variant="outline" onClick={() => void load()} disabled={loading}>
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
          {loading ? "刷新中…" : "刷新数据"}
        </Button>
      </div>

      {/* KPI 待办卡片 */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Link
          href="/review"
          className="rounded-lg border border-border bg-white p-4 shadow-sm transition hover:border-primary/50"
        >
          <p className="text-xs font-medium text-muted-foreground">今日待审核稿件</p>
          <p className="mt-1.5 text-2xl font-bold text-primary">{data?.pending_review_count ?? 0}</p>
          <p className="mt-1 text-xs text-muted-foreground">进入待审核 →</p>
        </Link>
        <Link
          href="/schedule"
          className="rounded-lg border border-border bg-white p-4 shadow-sm transition hover:border-primary/50"
        >
          <p className="text-xs font-medium text-muted-foreground">今明两天待发排期</p>
          <p className="mt-1.5 text-2xl font-bold text-foreground">{data?.today_tomorrow_schedule.length ?? 0}</p>
          <p className="mt-1 text-xs text-muted-foreground">进入排期日历 →</p>
        </Link>
        <Link
          href="/inbox"
          className="rounded-lg border border-border bg-white p-4 shadow-sm transition hover:border-primary/50"
        >
          <p className="text-xs font-medium text-muted-foreground">待回复评论</p>
          <p className="mt-1.5 text-2xl font-bold text-amber-600">{data?.pending_comments_count ?? 0}</p>
          <p className="mt-1 text-xs text-muted-foreground">进入互动收件箱 →</p>
        </Link>
        <Link
          href="/insights"
          className="rounded-lg border border-border bg-white p-4 shadow-sm transition hover:border-primary/50"
        >
          <p className="text-xs font-medium text-muted-foreground">累计已发布帖子</p>
          <p className="mt-1.5 text-2xl font-bold text-emerald-700">{data?.published_total_count ?? 0}</p>
          <p className="mt-1 text-xs text-muted-foreground">查看帖子表现与复盘 →</p>
        </Link>
      </section>

      {/* Alerts */}
      {(data?.alerts.length ?? 0) > 0 && (
        <section className="rounded-lg border border-danger/30 bg-danger/5 p-4">
          <h2 className="mb-2 text-xs font-bold text-rose-800">账号与发布告警 ({data?.alerts.length})</h2>
          <ul className="space-y-1.5 text-xs">
            {data!.alerts.map((a, idx) => (
              <li key={idx} className="flex items-center justify-between rounded-sm bg-white px-3 py-2 text-rose-900">
                <span>
                  <span className="mr-2 rounded bg-danger/10 px-1.5 py-0.5 font-mono text-xs font-bold text-danger">
                    {a.category}
                  </span>
                  {a.message}
                </span>
                <Link href="/settings/integrations" className="font-semibold text-primary hover:underline">
                  去诊断
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Account Weekly Daily/PR Ratio + Followers + Views */}
      <section className="rounded-lg border border-border bg-white p-5 shadow-sm">
        <h2 className="mb-3 text-base font-bold text-foreground">各账号本周日常 / PR 占比与涨粉表现</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-muted text-xs text-muted-foreground">
              <tr>
                <th className="px-3 py-2.5">账号</th>
                <th className="px-3 py-2.5 text-right">本周排期 / 已发</th>
                <th className="px-3 py-2.5 text-right">日常贴</th>
                <th className="px-3 py-2.5 text-right">PR 贴</th>
                <th className="px-3 py-2.5">本周 PR 占比</th>
                <th className="px-3 py-2.5 text-right">最新粉丝数</th>
                <th className="px-3 py-2.5 text-right">累计浏览量</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/70">
              {(data?.account_ratios ?? []).map((acct) => {
                const pct = Math.round(acct.weekly_pr_ratio * 100);
                const healthy = acct.weekly_total === 0 || pct <= 25;
                return (
                  <tr key={acct.account_id} className="hover:bg-muted/40">
                    <td className="px-3 py-2.5 font-medium text-foreground">
                      {acct.handle.startsWith("@") ? acct.handle : `@${acct.handle}`}{" "}
                      <span className="text-xs text-muted-foreground">({acct.display_name})</span>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono">{acct.weekly_total}</td>
                    <td className="px-3 py-2.5 text-right font-mono">{acct.weekly_daily_count}</td>
                    <td className="px-3 py-2.5 text-right font-mono">{acct.weekly_pr_count}</td>
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-2">
                        <div className="h-2 w-28 overflow-hidden rounded-full bg-muted">
                          <div
                            className={`h-full ${healthy ? "bg-success" : "bg-warning"}`}
                            style={{ width: `${Math.min(100, pct)}%` }}
                          />
                        </div>
                        <span className="font-mono text-xs">{pct}%</span>
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono">
                      {acct.latest_followers !== null ? (
                        <span>
                          {acct.latest_followers}
                          {acct.followers_delta !== null && (
                            <span
                              className={`ml-1 text-xs ${
                                acct.followers_delta >= 0 ? "text-emerald-600" : "text-rose-600"
                              }`}
                            >
                              ({acct.followers_delta >= 0 ? `+${acct.followers_delta}` : acct.followers_delta})
                            </span>
                          )}
                        </span>
                      ) : (
                        <span className="text-xs text-muted-foreground">未记录</span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono font-semibold text-primary">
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
        <section className="rounded-lg border border-border bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-base font-bold text-foreground">今日与明日排期</h2>
          {(data?.today_tomorrow_schedule.length ?? 0) === 0 ? (
            <p className="text-sm text-muted-foreground">今明两天暂无待发排期。</p>
          ) : (
            <div className="space-y-2.5">
              {data!.today_tomorrow_schedule.map((item) => (
                <div key={item.task_id} className="rounded-md border border-border bg-muted/40 p-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-foreground">
                      {item.account_handle.startsWith("@") ? item.account_handle : `@${item.account_handle}`}
                    </span>
                    <span className="font-mono text-muted-foreground">
                      {new Date(item.scheduled_at).toLocaleString()}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-slate-600">{item.body_preview}</p>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-lg border border-border bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-base font-bold text-foreground">近期热门帖子（按浏览量）</h2>
          {(data?.top_posts_by_views.length ?? 0) === 0 ? (
            <p className="text-sm text-muted-foreground">暂无已发布帖子数据。</p>
          ) : (
            <div className="space-y-2.5">
              {data!.top_posts_by_views.map((p) => (
                <div key={p.publish_task_id} className="rounded-md border border-border bg-muted/40 p-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-foreground">
                      {p.account_handle.startsWith("@") ? p.account_handle : `@${p.account_handle}`}
                    </span>
                    <div className="flex items-center gap-2 font-mono">
                      <span className="font-bold text-primary">{(p.views ?? 0).toLocaleString()} 浏览</span>
                      {p.views_median_ratio !== null ? (
                        <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-bold text-primary">
                          {p.views_median_ratio}x 中位数
                        </span>
                      ) : (
                        <span className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">样本不足</span>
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
  );
}
