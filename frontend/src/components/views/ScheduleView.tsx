"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { StatusBadge } from "@/components/biz/StatusBadge";
import {
  AccountItem,
  PublishCalendarResponse,
  PublishTaskDetail,
  deletePublishTask,
  executePublishTask,
  fetchAccounts,
  fetchPublishCalendar,
  fetchPublishTasks,
  recommendPublishSlot,
  updatePublishTask,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { PUBLISH_STATUS } from "@/lib/dictionaries/status";

function toLocalDatetimeInputValue(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function formatDayHeader(dateStr: string): string {
  const d = new Date(`${dateStr}T00:00:00`);
  const weekdays = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];
  return `${dateStr.slice(5)} (${weekdays[d.getDay()]})`;
}

export default function PublishSchedulePage() {
  const [viewMode, setViewMode] = useState<"calendar" | "list">("calendar");
  const [calendar, setCalendar] = useState<PublishCalendarResponse | null>(null);
  const [tasks, setTasks] = useState<PublishTaskDetail[]>([]);
  const [accounts, setAccounts] = useState<AccountItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [banner, setBanner] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Drag & Drop state
  const [draggingTask, setDraggingTask] = useState<PublishTaskDetail | null>(null);
  const [pendingDropConfirm, setPendingDropConfirm] = useState<{
    task: PublishTaskDetail;
    targetAccountId: string;
    targetDateStr: string;
    hours: string;
    mins: string;
    newIso: string;
  } | null>(null);
  const [confirmCancelTask, setConfirmCancelTask] = useState<PublishTaskDetail | null>(null);

  // Reschedule inline edit
  const [editingTaskId, setEditingTaskId] = useState<string | null>(null);
  const [editTime, setEditTime] = useState("");
  const [editAccountId, setEditAccountId] = useState("");
  const [editAllowMismatch, setEditAllowMismatch] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [cal, taskList, accList] = await Promise.all([
        fetchPublishCalendar(7),
        fetchPublishTasks(statusFilter || undefined),
        fetchAccounts("ACTIVE"),
      ]);
      setCalendar(cal);
      setTasks(taskList);
      setAccounts(accList);
    } catch (err) {
      setBanner({ type: "error", text: `加载排期队列失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const startEdit = (t: PublishTaskDetail) => {
    setEditingTaskId(t.id);
    setEditTime(toLocalDatetimeInputValue(t.scheduled_at));
    setEditAccountId(t.account_id || accounts[0]?.id || "");
    setEditAllowMismatch(false);
  };

  const handleRecommendRandomSlot = async (accountId: string) => {
    if (!accountId) return;
    setLoading(true);
    setBanner(null);
    try {
      const slot = await recommendPublishSlot(accountId);
      setEditTime(toLocalDatetimeInputValue(slot.recommended_at));
      setBanner({
        type: "success",
        text: `已按账号时区（${slot.timezone}，窗口 ${slot.window_label}，每天 ${slot.posts_per_day} 贴）随机推荐：${slot.local_display}`,
      });
    } catch (err) {
      setBanner({ type: "error", text: `推荐排期失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleSaveReschedule = async (taskId: string) => {
    setLoading(true);
    setBanner(null);
    try {
      const iso = editTime ? new Date(editTime).toISOString() : undefined;
      await updatePublishTask(taskId, {
        scheduled_at: iso,
        account_id: editAccountId || undefined,
        allow_account_mismatch: editAllowMismatch,
      });
      setBanner({ type: "success", text: "已更新排期时间与目标发布账号。" });
      setEditingTaskId(null);
      await loadData();
    } catch (err) {
      setBanner({ type: "error", text: `改期失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const executeDropReschedule = async (
    task: PublishTaskDetail,
    targetAccountId: string,
    targetDateStr: string,
    hours: string,
    mins: string,
    newIso: string,
    allowMismatch: boolean,
  ) => {
    setLoading(true);
    setBanner(null);
    try {
      await updatePublishTask(task.id, {
        scheduled_at: newIso,
        account_id: targetAccountId,
        allow_account_mismatch: allowMismatch,
      });
      toast.success(`已将排期调整至 ${targetDateStr} ${hours}:${mins}`);
      setPendingDropConfirm(null);
      await loadData();
    } catch (err) {
      toast.error(`拖动改期失败：${errorMessage(err)}`);
    } finally {
      setDraggingTask(null);
      setLoading(false);
    }
  };

  const handleDropToCell = async (targetAccountId: string, targetDateStr: string) => {
    if (!draggingTask) return;
    if (draggingTask.status === "PUBLISHED") {
      toast.error("已发布的帖子不能拖动改期");
      setDraggingTask(null);
      return;
    }
    const orig = new Date(draggingTask.scheduled_at);
    const hours = String(orig.getHours()).padStart(2, "0");
    const mins = String(orig.getMinutes()).padStart(2, "0");
    const newIso = new Date(`${targetDateStr}T${hours}:${mins}:00`).toISOString();

    const isCrossAccount = targetAccountId !== draggingTask.account_id;
    if (isCrossAccount && draggingTask.persona_bound_account_id && draggingTask.persona_bound_account_id !== targetAccountId) {
      setPendingDropConfirm({
        task: draggingTask,
        targetAccountId,
        targetDateStr,
        hours,
        mins,
        newIso,
      });
      setDraggingTask(null);
      return;
    }

    await executeDropReschedule(draggingTask, targetAccountId, targetDateStr, hours, mins, newIso, false);
  };

  const handlePublishNow = async (task: PublishTaskDetail) => {
    setLoading(true);
    setBanner(null);
    try {
      const res = await executePublishTask(task.id);
      if (res.status === "PUBLISHED") {
        setBanner({ type: "success", text: `发布成功！Threads Post ID: ${res.threads_post_id}` });
      } else {
        setBanner({ type: "error", text: `发布失败 (${res.status})：${res.error_message ?? "未知错误"}` });
      }
      await loadData();
    } catch (err) {
      setBanner({ type: "error", text: `触发发布失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleCancel = async (task: PublishTaskDetail) => {
    setLoading(true);
    setBanner(null);
    try {
      await deletePublishTask(task.id);
      toast.success("已取消该排期任务");
      setConfirmCancelTask(null);
      await loadData();
    } catch (err) {
      toast.error(`取消失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-lg font-bold text-foreground">排期日历</h1>
          <p className="mt-0.5 text-xs text-muted-foreground">
            按账号本地时区归日展示未来 7 天排期与 PR 占比（默认 20%，可在「人设」按人设调整），支持时区随机时间窗一键排期与拖动改期。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button
            onClick={() => setViewMode("calendar")}
            className={`rounded-lg px-3 py-1.5 font-semibold ${
              viewMode === "calendar" ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-700"
            }`}
          >
            泳道日历视图
          </button>
          <button
            onClick={() => setViewMode("list")}
            className={`rounded-lg px-3 py-1.5 font-semibold ${
              viewMode === "list" ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-700"
            }`}
          >
            完整列表视图 ({tasks.length})
          </button>
          <button
            onClick={() => void loadData()}
            disabled={loading}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
          >
            刷新
          </button>
        </div>
      </div>

      {banner && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs font-medium ${
            banner.type === "success"
              ? "border-emerald-200 bg-emerald-50 text-emerald-900"
              : "border-rose-200 bg-rose-50 text-rose-900"
          }`}
        >
          {banner.text}
        </div>
      )}

      {/* SWIMLANE CALENDAR VIEW (PG-09) */}
      {viewMode === "calendar" && calendar && (
        <section className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
          <table className="w-full min-w-[1100px] border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-slate-600">
                <th className="w-56 border-r border-slate-200 p-3 text-left font-bold">账号泳道 / 本周 PR 比例</th>
                {calendar.dates.map((d) => (
                  <th key={d} className="border-r border-slate-200 p-2.5 text-center font-semibold last:border-r-0">
                    {formatDayHeader(d)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {calendar.lanes.map((lane) => {
                const prPct = Math.round((lane.pr_ratio_actual ?? lane.weekly_pr_ratio) * 100);
                const targetPct = Math.round((lane.pr_ratio_target ?? 0.2) * 100);
                const ratioHealthy = prPct <= targetPct;
                const schedCfg = lane.schedule_config;
                return (
                  <tr key={lane.account_id} className="align-top">
                    <td className="border-r border-slate-200 bg-slate-50/50 p-3">
                      <div className="font-mono font-bold text-slate-900">{lane.handle}</div>
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        {lane.display_name} · {lane.role}
                      </div>
                      <div className="mt-1 text-[10px] text-slate-500">
                        <span className="font-mono">{lane.timezone || "America/New_York"}</span>
                        {schedCfg && (
                          <span className="ml-1">
                            · 每天{schedCfg.posts_per_day}贴 ({schedCfg.window_start}–{schedCfg.window_end})
                          </span>
                        )}
                      </div>
                      <div className="mt-2 space-y-1 text-[11px]">
                        <div className="flex justify-between">
                          <span>日常 {lane.weekly_daily_posts} / PR {lane.weekly_pr_posts}</span>
                          <span className={ratioHealthy ? "font-bold text-emerald-700" : "font-bold text-amber-700"}>
                            PR {prPct}% / 目标 {targetPct}%
                          </span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                          <div
                            className={`h-full ${ratioHealthy ? "bg-emerald-500" : "bg-amber-500"}`}
                            style={{ width: `${Math.min(100, prPct)}%` }}
                          />
                        </div>
                      </div>
                    </td>

                    {calendar.dates.map((d) => {
                      const cellTasks = lane.tasks_by_date[d] || [];
                      return (
                        <td
                          key={d}
                          onDragOver={(e) => e.preventDefault()}
                          onDrop={() => void handleDropToCell(lane.account_id, d)}
                          className="min-h-[120px] border-r border-slate-100 p-2 transition hover:bg-indigo-50/30 last:border-r-0"
                        >
                          <div className="space-y-2">
                            {cellTasks.map((t) => {
                              const timeStr = new Date(t.scheduled_at).toLocaleTimeString([], {
                                hour: "2-digit",
                                minute: "2-digit",
                              });
                              const draggable = t.status !== "PUBLISHED";
                              return (
                                <div
                                  key={t.id}
                                  draggable={draggable}
                                  onDragStart={() => setDraggingTask(t)}
                                  onDragEnd={() => setDraggingTask(null)}
                                  className={`rounded-lg border p-2 text-[11px] shadow-sm ${
                                    draggable ? "cursor-grab active:cursor-grabbing" : ""
                                  } ${
                                    t.status === "PUBLISHED"
                                      ? "border-emerald-200 bg-emerald-50/70"
                                      : t.status === "SCHEDULED"
                                        ? "border-indigo-200 bg-white"
                                        : "border-rose-200 bg-rose-50"
                                  }`}
                                >
                                  <div className="flex items-center justify-between gap-1 font-mono font-bold">
                                    <span>{t.local_time_display || timeStr}</span>
                                    <span className="rounded bg-slate-100 px-1 py-0.5 text-[10px]">{t.status}</span>
                                  </div>
                                  <div className="mt-1 flex flex-wrap gap-1 text-[10px]">
                                    <span className="rounded bg-slate-100 px-1 text-slate-700">{t.candidate_genre}</span>
                                    <span
                                      className={`rounded px-1 font-semibold ${
                                        t.candidate_post_type === "PR贴"
                                          ? "bg-purple-100 text-purple-800"
                                          : "bg-slate-100 text-slate-600"
                                      }`}
                                    >
                                      {t.candidate_post_type}
                                    </span>
                                    {Boolean(t.jitter_minutes) && (
                                      <span className="text-slate-400">
                                        ({t.jitter_minutes! > 0 ? `+${t.jitter_minutes}` : t.jitter_minutes}m)
                                      </span>
                                    )}
                                  </div>
                                  <p className="mt-1 line-clamp-2 text-slate-700">{t.candidate_body}</p>
                                  {t.status !== "PUBLISHED" && (
                                    <div className="mt-1.5 flex gap-1">
                                      <button
                                        onClick={() => void handlePublishNow(t)}
                                        className="rounded bg-emerald-600 px-1.5 py-0.5 text-[10px] font-semibold text-white"
                                      >
                                        立即发
                                      </button>
                                      <button
                                        onClick={() => setConfirmCancelTask(t)}
                                        className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-medium text-rose-700"
                                      >
                                        取消
                                      </button>
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      )}

      {/* LIST VIEW */}
      {viewMode === "list" && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {[
              { key: "", label: "全部" },
              { key: "SCHEDULED", label: "已排期 (SCHEDULED)" },
              { key: "PUBLISHED", label: "已发布 (PUBLISHED)" },
              { key: "FAILED", label: "失败 (FAILED)" },
              { key: "EXPIRED", label: "已过期 (EXPIRED)" },
            ].map((tab) => (
              <button
                key={tab.key}
                onClick={() => setStatusFilter(tab.key)}
                className={`rounded-lg px-3 py-1.5 font-medium ${
                  statusFilter === tab.key
                    ? "bg-indigo-600 text-white"
                    : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <section className="space-y-3">
            {tasks.length === 0 ? (
              <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
                当前筛选条件下暂无排期或发布任务。
              </div>
            ) : (
              tasks.map((t) => (
                <div key={t.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <StatusBadge dict={PUBLISH_STATUS} value={t.status} />
                      <span className="rounded bg-slate-900 px-2 py-0.5 font-mono text-white">
                        {t.account_handle || t.account_id || "未指定账号"}
                      </span>
                      {t.persona_name && (
                        <span className="rounded bg-indigo-50 px-2 py-0.5 text-indigo-800">人设：{t.persona_name}</span>
                      )}
                      {t.candidate_genre && (
                        <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-700">
                          {t.candidate_genre} · {t.candidate_post_type}
                        </span>
                      )}
                      <span className="font-mono text-slate-500">
                        排期：{new Date(t.scheduled_at).toLocaleString()}
                        {t.jitter_minutes ? ` (偏移 ${t.jitter_minutes}m)` : ""}
                      </span>
                      {Boolean(t.retry_count) && (
                        <span className="font-mono text-amber-700">重试 {t.retry_count}/{t.max_retries ?? 3}</span>
                      )}
                      {t.threads_post_id && (
                        <span className="font-mono text-emerald-700">Post ID: {t.threads_post_id}</span>
                      )}
                    </div>

                    {t.status !== "PUBLISHED" && (
                      <div className="flex flex-wrap gap-2 text-xs">
                        <button
                          onClick={() => void handlePublishNow(t)}
                          disabled={loading}
                          className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                        >
                          立即发布
                        </button>
                        <button
                          onClick={() => (editingTaskId === t.id ? setEditingTaskId(null) : startEdit(t))}
                          disabled={loading}
                          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
                        >
                          {editingTaskId === t.id ? "取消修改" : "修改排期 / 换号"}
                        </button>
                        <button
                          onClick={() => setConfirmCancelTask(t)}
                          disabled={loading}
                          className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 font-medium text-rose-700 hover:bg-rose-100"
                        >
                          取消排期
                        </button>
                      </div>
                    )}
                  </div>

                  {t.candidate_body && (
                    <div className="mt-3 whitespace-pre-wrap rounded-xl bg-slate-50 p-3.5 text-xs leading-relaxed text-slate-800">
                      {t.candidate_body}
                    </div>
                  )}

                  {t.error_message && (
                    <p className="mt-2 rounded-lg bg-rose-50 px-3 py-1.5 text-xs text-rose-800">
                      错误信息：{t.error_message}
                    </p>
                  )}

                  {editingTaskId === t.id && (
                    <div className="mt-3 grid grid-cols-1 gap-3 rounded-xl border border-indigo-200 bg-indigo-50/40 p-3.5 md:grid-cols-3">
                      <div>
                        <label className="mb-1 block text-xs font-semibold text-slate-700">新排期时间</label>
                        <input
                          type="datetime-local"
                          value={editTime}
                          onChange={(e) => setEditTime(e.target.value)}
                          className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold text-slate-700">切换发布账号</label>
                        <select
                          value={editAccountId}
                          onChange={(e) => setEditAccountId(e.target.value)}
                          className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                        >
                          {accounts.map((acc) => (
                            <option key={acc.id} value={acc.id}>
                              {acc.handle} · {acc.display_name}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="flex items-end gap-2">
                        <button
                          type="button"
                          onClick={() => void handleRecommendRandomSlot(editAccountId || t.account_id || "")}
                          disabled={loading || !(editAccountId || t.account_id)}
                          className="rounded-lg border border-indigo-300 bg-white px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-50 disabled:opacity-40"
                        >
                          按时区窗口随机推荐
                        </button>
                        <button
                          onClick={() => void handleSaveReschedule(t.id)}
                          disabled={
                            loading ||
                            Boolean(
                              t.persona_bound_account_id &&
                                editAccountId &&
                                t.persona_bound_account_id !== editAccountId &&
                                !editAllowMismatch,
                            )
                          }
                          className="flex-1 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-40"
                        >
                          保存排期修改
                        </button>
                      </div>
                      {Boolean(
                        t.persona_bound_account_id && editAccountId && t.persona_bound_account_id !== editAccountId,
                      ) && (
                        <label className="flex items-center gap-2 text-xs text-amber-900 md:col-span-3">
                          <input
                            type="checkbox"
                            checked={editAllowMismatch}
                            onChange={(e) => setEditAllowMismatch(e.target.checked)}
                          />
                          当前切换的账号与该稿件人设默认绑定账号不一致，我确认跨账号排期发布
                        </label>
                      )}
                    </div>
                  )}
                </div>
              ))
            )}
          </section>
        </>
      )}

      <ConfirmDialog
        open={pendingDropConfirm !== null}
        onOpenChange={(open) => {
          if (!open) setPendingDropConfirm(null);
        }}
        title="确认跨账号拖动排期"
        description="目标泳道账号与该稿件人设的默认绑定账号不一致。确认后仍会按新账号与新日期排期发布。"
        tone="warning"
        confirmLabel="确认跨账号排期"
        loading={loading}
        onConfirm={() =>
          pendingDropConfirm
            ? executeDropReschedule(
                pendingDropConfirm.task,
                pendingDropConfirm.targetAccountId,
                pendingDropConfirm.targetDateStr,
                pendingDropConfirm.hours,
                pendingDropConfirm.mins,
                pendingDropConfirm.newIso,
                true,
              )
            : undefined
        }
      />

      <ConfirmDialog
        open={confirmCancelTask !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmCancelTask(null);
        }}
        title="取消该未发布排期任务"
        description="取消后该排期将从发布队列中移除，不会自动发布到 Threads。"
        tone="danger"
        confirmLabel="确认取消排期"
        loading={loading}
        onConfirm={() => (confirmCancelTask ? handleCancel(confirmCancelTask) : undefined)}
      />
    </main>
  );
}
