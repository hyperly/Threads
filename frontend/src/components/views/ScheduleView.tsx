"use client";

import * as React from "react";
import {
  DndContext,
  DragEndEvent,
  DragOverlay,
  DragStartEvent,
  KeyboardSensor,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import * as Dialog from "@radix-ui/react-dialog";
import {
  AlertTriangle,
  ArrowRightLeft,
  CalendarClock,
  Clock,
  GripVertical,
  List,
  RefreshCw,
  RotateCw,
  Send,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { StatusBadge } from "@/components/biz/StatusBadge";
import { Button } from "@/components/ui/button";
import {
  AccountItem,
  PublishCalendarLane,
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
import { POST_TYPE_META, PUBLISH_STATUS } from "@/lib/dictionaries/status";
import { formatGenre } from "@/lib/dictionaries/terms";
import { useLocale } from "@/lib/i18n/locale";
import { cn } from "@/lib/utils";

const MIN_GAP_MINUTES = 120;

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

function formatViewerTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function hasMinGapConflict(task: PublishTaskDetail, laneTasks: PublishTaskDetail[]): boolean {
  if (task.status === "EXPIRED") return false;
  const tMs = new Date(task.scheduled_at).getTime();
  if (Number.isNaN(tMs)) return false;
  return laneTasks.some((other) => {
    if (other.id === task.id || other.status === "EXPIRED") return false;
    const oMs = new Date(other.scheduled_at).getTime();
    if (Number.isNaN(oMs)) return false;
    return Math.abs(tMs - oMs) < MIN_GAP_MINUTES * 60_000;
  });
}

function DraggableTaskCard({
  task,
  hasConflict,
  onPublishNow,
  onOpenMoveModal,
  onOptimisticCancel,
}: {
  task: PublishTaskDetail;
  hasConflict: boolean;
  onPublishNow: (t: PublishTaskDetail) => void;
  onOpenMoveModal: (t: PublishTaskDetail) => void;
  onOptimisticCancel: (t: PublishTaskDetail) => void;
}) {
  const draggable = task.status !== "PUBLISHED";
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: task.id,
    disabled: !draggable,
    data: { task },
  });

  const style: React.CSSProperties | undefined = transform
    ? { transform: `translate3d(${transform.x}px, ${transform.y}px, 0)` }
    : undefined;

  return (
    <div
      ref={setNodeRef}
      style={style}
      className={cn(
        "rounded-md border p-2.5 text-xs shadow-sm transition-shadow",
        isDragging && "opacity-35",
        hasConflict
          ? "border-warning bg-warning/10"
          : task.status === "PUBLISHED"
            ? "border-success/30 bg-success/5"
            : task.status === "FAILED"
              ? "border-danger/40 bg-danger/5"
              : "border-border bg-white hover:border-primary/40",
      )}
    >
      <div className="flex items-start justify-between gap-1">
        <div className="flex min-w-0 items-center gap-1">
          {draggable && (
            <button
              type="button"
              {...listeners}
              {...attributes}
              aria-label="拖动排期卡片"
              className="cursor-grab touch-none rounded p-0.5 text-muted-foreground hover:bg-muted active:cursor-grabbing"
            >
              <GripVertical className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
          <div className="min-w-0">
            <div className="truncate font-mono text-xs font-bold text-foreground">
              {task.local_time_display || formatViewerTime(task.scheduled_at)}
            </div>
            <div className="text-[10px] text-muted-foreground">本地 {formatViewerTime(task.scheduled_at)}</div>
          </div>
        </div>
        <StatusBadge dict={PUBLISH_STATUS} value={task.status} className="px-1.5 py-0 text-[10px]" />
      </div>

      <div className="mt-1.5 flex flex-wrap items-center gap-1 text-[10px]">
        <span className="rounded bg-muted px-1.5 py-0.5 font-medium text-foreground">
          {formatGenre(task.candidate_genre)}
        </span>
        <span
          className={cn(
            "rounded px-1.5 py-0.5 font-semibold",
            task.candidate_post_type === "PR贴"
              ? "bg-accent-pr/15 text-purple-800"
              : "bg-muted text-muted-foreground",
          )}
        >
          {task.candidate_post_type === "PR贴" ? "PR 贴" : "日常"}
        </span>
        {hasConflict && (
          <span
            title={`同一账号两篇帖子间隔小于 ${MIN_GAP_MINUTES} 分钟`}
            className="inline-flex items-center gap-0.5 rounded bg-warning/25 px-1.5 py-0.5 font-bold text-amber-950"
          >
            <AlertTriangle className="h-2.5 w-2.5" aria-hidden="true" />
            间隔&lt;2h
          </span>
        )}
      </div>

      <p className="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-slate-700">{task.candidate_body}</p>

      {task.status === "FAILED" && task.error_message && (
        <p className="mt-1.5 line-clamp-2 rounded bg-danger/10 px-1.5 py-1 text-[10px] text-danger">
          失败：{task.error_message}
        </p>
      )}

      {task.status !== "PUBLISHED" && (
        <div className="mt-2 flex flex-wrap items-center gap-1 border-t border-border/60 pt-1.5">
          <button
            type="button"
            onClick={() => onOpenMoveModal(task)}
            className="inline-flex items-center gap-0.5 rounded bg-muted px-1.5 py-0.5 text-[10px] font-semibold text-foreground hover:bg-slate-200"
          >
            <ArrowRightLeft className="h-2.5 w-2.5" aria-hidden="true" />
            移动
          </button>
          <button
            type="button"
            onClick={() => onPublishNow(task)}
            className="inline-flex items-center gap-0.5 rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-semibold text-primary hover:bg-primary/20"
          >
            {task.status === "FAILED" ? (
              <>
                <RotateCw className="h-2.5 w-2.5" aria-hidden="true" />
                重试
              </>
            ) : (
              <>
                <Send className="h-2.5 w-2.5" aria-hidden="true" />
                立即发
              </>
            )}
          </button>
          <button
            type="button"
            onClick={() => onOptimisticCancel(task)}
            className="ml-auto inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-medium text-danger hover:bg-danger/10"
          >
            <Trash2 className="h-2.5 w-2.5" aria-hidden="true" />
            取消
          </button>
        </div>
      )}
    </div>
  );
}

function DroppableCell({
  accountId,
  dateStr,
  dailyLimit,
  cellTasks,
  laneAllTasks,
  onPublishNow,
  onOpenMoveModal,
  onOptimisticCancel,
}: {
  accountId: string;
  dateStr: string;
  dailyLimit: number;
  cellTasks: PublishTaskDetail[];
  laneAllTasks: PublishTaskDetail[];
  onPublishNow: (t: PublishTaskDetail) => void;
  onOpenMoveModal: (t: PublishTaskDetail) => void;
  onOptimisticCancel: (t: PublishTaskDetail) => void;
}) {
  const dropId = `${accountId}::${dateStr}`;
  const { setNodeRef, isOver } = useDroppable({ id: dropId, data: { accountId, dateStr } });
  const atCapacity = cellTasks.filter((t) => t.status !== "EXPIRED").length >= dailyLimit;

  return (
    <td
      ref={setNodeRef}
      className={cn(
        "min-h-[120px] border-r border-border/70 p-2 align-top transition-colors last:border-r-0",
        isOver
          ? atCapacity
            ? "bg-warning/20 ring-2 ring-inset ring-warning"
            : "bg-primary/10 ring-2 ring-inset ring-primary"
          : "hover:bg-muted/30",
      )}
    >
      {isOver && (
        <div
          className={cn(
            "mb-1.5 rounded px-2 py-1 text-center text-[10px] font-bold",
            atCapacity ? "bg-warning/25 text-amber-950" : "bg-primary/15 text-primary",
          )}
        >
          {atCapacity ? `松手移入（当日已达 ${dailyLimit} 贴上限，注意 2h 间隔）` : `松手移至 ${dateStr.slice(5)}`}
        </div>
      )}
      <div className="space-y-2">
        {cellTasks.map((t) => (
          <DraggableTaskCard
            key={t.id}
            task={t}
            hasConflict={hasMinGapConflict(t, laneAllTasks)}
            onPublishNow={onPublishNow}
            onOpenMoveModal={onOpenMoveModal}
            onOptimisticCancel={onOptimisticCancel}
          />
        ))}
      </div>
    </td>
  );
}

export default function ScheduleView() {
  const { t } = useLocale();
  const [viewMode, setViewMode] = React.useState<"calendar" | "list">("calendar");
  const [calendar, setCalendar] = React.useState<PublishCalendarResponse | null>(null);
  const [tasks, setTasks] = React.useState<PublishTaskDetail[]>([]);
  const [accounts, setAccounts] = React.useState<AccountItem[]>([]);
  const [statusFilter, setStatusFilter] = React.useState<string>("");
  const [loading, setLoading] = React.useState(false);

  // Optimistic undo-cancel state (hidden task IDs + timers)
  const [hiddenTaskIds, setHiddenTaskIds] = React.useState<Set<string>>(() => new Set());
  const pendingDeleteTimers = React.useRef<Map<string, number>>(new Map());

  // dnd-kit state
  const [activeDragTask, setActiveDragTask] = React.useState<PublishTaskDetail | null>(null);
  const [pendingDropConfirm, setPendingDropConfirm] = React.useState<{
    task: PublishTaskDetail;
    targetAccountId: string;
    targetDateStr: string;
    hours: string;
    mins: string;
    newIso: string;
  } | null>(null);

  // Keyboard-accessible "Move / Reschedule" Dialog
  const [moveTask, setMoveTask] = React.useState<PublishTaskDetail | null>(null);
  const [moveTime, setMoveTime] = React.useState("");
  const [moveAccountId, setMoveAccountId] = React.useState("");
  const [moveAllowMismatch, setMoveAllowMismatch] = React.useState(false);
  const [moveHint, setMoveHint] = React.useState("");

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor),
  );

  const accountMap = React.useMemo(() => new Map(accounts.map((a) => [a.id, a])), [accounts]);

  const loadData = React.useCallback(async () => {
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
      toast.error(`加载排期日历失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  React.useEffect(() => {
    const timers = pendingDeleteTimers.current;
    return () => {
      timers.forEach((id) => window.clearTimeout(id));
      timers.clear();
    };
  }, []);

  const openMoveModal = (t: PublishTaskDetail) => {
    setMoveTask(t);
    setMoveTime(toLocalDatetimeInputValue(t.scheduled_at));
    setMoveAccountId(t.account_id || accounts[0]?.id || "");
    setMoveAllowMismatch(false);
    setMoveHint("");
  };

  const handleRecommendSlotForMove = async () => {
    const accId = moveAccountId || moveTask?.account_id;
    if (!accId) return;
    setLoading(true);
    try {
      const slot = await recommendPublishSlot(accId);
      setMoveTime(toLocalDatetimeInputValue(slot.recommended_at));
      setMoveHint(`${slot.local_display}（${slot.window_label} 随机）`);
      toast.success(`已推荐：${slot.local_display}`);
    } catch (err) {
      toast.error(`推荐排期失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleSaveMove = async () => {
    if (!moveTask) return;
    setLoading(true);
    try {
      const iso = moveTime ? new Date(moveTime).toISOString() : undefined;
      await updatePublishTask(moveTask.id, {
        scheduled_at: iso,
        account_id: moveAccountId || undefined,
        allow_account_mismatch: moveAllowMismatch,
      });
      toast.success("已更新排期时间与发布账号");
      setMoveTask(null);
      await loadData();
    } catch (err) {
      toast.error(`改期失败：${errorMessage(err)}`);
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
    try {
      await updatePublishTask(task.id, {
        scheduled_at: newIso,
        account_id: targetAccountId,
        allow_account_mismatch: allowMismatch,
      });
      toast.success(`已将排期移至 ${targetDateStr} ${hours}:${mins}`);
      setPendingDropConfirm(null);
      await loadData();
    } catch (err) {
      toast.error(`拖动改期失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleDragStart = (event: DragStartEvent) => {
    const task = event.active.data.current?.task as PublishTaskDetail | undefined;
    if (task) setActiveDragTask(task);
  };

  const handleDragEnd = (event: DragEndEvent) => {
    const task = activeDragTask;
    setActiveDragTask(null);
    if (!task || !event.over) return;
    const overId = String(event.over.id);
    const [targetAccountId, targetDateStr] = overId.split("::");
    if (!targetAccountId || !targetDateStr) return;

    const orig = new Date(task.scheduled_at);
    const hours = String(orig.getHours()).padStart(2, "0");
    const mins = String(orig.getMinutes()).padStart(2, "0");
    const newIso = new Date(`${targetDateStr}T${hours}:${mins}:00`).toISOString();

    const isCrossAccount = targetAccountId !== task.account_id;
    if (isCrossAccount && task.persona_bound_account_id && task.persona_bound_account_id !== targetAccountId) {
      setPendingDropConfirm({ task, targetAccountId, targetDateStr, hours, mins, newIso });
      return;
    }

    void executeDropReschedule(task, targetAccountId, targetDateStr, hours, mins, newIso, false);
  };

  const handlePublishNow = async (task: PublishTaskDetail) => {
    setLoading(true);
    try {
      const res = await executePublishTask(task.id);
      if (res.status === "PUBLISHED") {
        toast.success(`发布成功！帖子 ID：${res.threads_post_id}`);
      } else {
        toast.error(`发布失败：${res.error_message ?? res.status}`);
      }
      await loadData();
    } catch (err) {
      toast.error(`触发发布失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  };

  // Optimistic cancel with 5-second undo window
  const handleOptimisticCancel = (task: PublishTaskDetail) => {
    setHiddenTaskIds((prev) => new Set(prev).add(task.id));
    const timerId = window.setTimeout(async () => {
      pendingDeleteTimers.current.delete(task.id);
      try {
        await deletePublishTask(task.id);
        await loadData();
      } catch (err) {
        setHiddenTaskIds((prev) => {
          const next = new Set(prev);
          next.delete(task.id);
          return next;
        });
        toast.error(`取消排期失败，已恢复：${errorMessage(err)}`);
      }
    }, 5000);
    pendingDeleteTimers.current.set(task.id, timerId);

    toast("已取消该排期任务（5 秒后生效）", {
      duration: 5000,
      action: {
        label: "撤销",
        onClick: () => {
          const tid = pendingDeleteTimers.current.get(task.id);
          if (tid !== undefined) {
            window.clearTimeout(tid);
            pendingDeleteTimers.current.delete(task.id);
          }
          setHiddenTaskIds((prev) => {
            const next = new Set(prev);
            next.delete(task.id);
            return next;
          });
          toast.success("已撤销取消，排期已恢复");
        },
      },
    });
  };

  const visibleListTasks = React.useMemo(
    () => tasks.filter((t) => !hiddenTaskIds.has(t.id)),
    [tasks, hiddenTaskIds],
  );

  const renderLaneHeader = (lane: PublishCalendarLane) => {
    const acc = accountMap.get(lane.account_id);
    const prPct = Math.round((lane.pr_ratio_actual ?? lane.weekly_pr_ratio) * 100);
    const targetPct = Math.round((lane.pr_ratio_target ?? 0.2) * 100);
    const ratioHealthy = prPct <= targetPct;
    const schedCfg = lane.schedule_config;
    const allLaneTasks = Object.values(lane.tasks_by_date).flat().filter((t) => !hiddenTaskIds.has(t.id));
    const failedCount = allLaneTasks.filter((t) => t.status === "FAILED").length;
    const tokenDays = acc?.token_expires_in_days;

    return (
      <td className="w-60 border-r border-border bg-muted/35 p-3 align-top">
        <div className="flex items-center justify-between gap-1">
          <span className="truncate font-mono text-xs font-bold text-foreground">{lane.handle}</span>
          {typeof tokenDays === "number" && (
            <span
              title={`授权令牌剩余 ${tokenDays} 天`}
              className={cn(
                "shrink-0 rounded-full px-1.5 py-0.5 font-mono text-[10px] font-bold",
                tokenDays <= 3
                  ? "bg-danger/15 text-danger"
                  : tokenDays <= 7
                    ? "bg-warning/20 text-amber-900"
                    : "bg-success/10 text-emerald-800",
              )}
            >
              令牌 {tokenDays}d
            </span>
          )}
        </div>
        <div className="mt-0.5 text-[11px] text-muted-foreground">
          {lane.display_name} · {lane.role}
        </div>
        <div className="mt-1.5 flex items-center gap-1 text-[10px] text-muted-foreground">
          <Clock className="h-3 w-3 shrink-0" aria-hidden="true" />
          <span className="font-mono">{lane.timezone || "America/New_York"}</span>
          {schedCfg && (
            <span>
              · {schedCfg.posts_per_day}贴/日 ({schedCfg.window_start}–{schedCfg.window_end})
            </span>
          )}
        </div>
        <div className="mt-2.5 space-y-1 text-[11px]">
          <div className="flex justify-between">
            <span>
              日常 {lane.weekly_daily_posts} / PR {lane.weekly_pr_posts}
            </span>
            <span className={ratioHealthy ? "font-bold text-emerald-700" : "font-bold text-amber-700"}>
              PR {prPct}% / 目标 {targetPct}%
            </span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
            <div
              className={ratioHealthy ? "h-full bg-success" : "h-full bg-warning"}
              style={{ width: `${Math.min(100, prPct)}%` }}
            />
          </div>
        </div>
        {failedCount > 0 && (
          <div className="mt-2 inline-flex items-center gap-1 rounded bg-danger/10 px-2 py-0.5 text-[10px] font-semibold text-danger">
            <ShieldAlert className="h-3 w-3" aria-hidden="true" />
            {failedCount} 条发布失败待重试
          </div>
        )}
      </td>
    );
  };

  return (
    <main className="space-y-5 p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-lg font-bold text-foreground">{t("排期日历", "Schedule Calendar")}</h1>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {t(
              "按账号本地时区归日展示未来 7 天排期（同时显示账号本地时间与查看者本地时间），支持拖动改期、键盘移动、2 小时最小间隔冲突提示及 5 秒撤销取消。",
              "7-day per-account timezone swimlanes with drag & keyboard reschedule, 2h min-gap warnings, and 5s undo cancel.",
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-md bg-muted p-0.5">
            <button
              type="button"
              onClick={() => setViewMode("calendar")}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-sm px-3 py-1.5 text-xs font-semibold transition",
                viewMode === "calendar" ? "bg-white text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
              )}
            >
              <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" />
              {t("泳道日历", "Swimlanes")}
            </button>
            <button
              type="button"
              onClick={() => setViewMode("list")}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-sm px-3 py-1.5 text-xs font-semibold transition",
                viewMode === "list" ? "bg-white text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
              )}
            >
              <List className="h-3.5 w-3.5" aria-hidden="true" />
              {t(`完整列表 (${visibleListTasks.length})`, `All Tasks (${visibleListTasks.length})`)}
            </button>
          </div>
          <Button variant="outline" size="sm" onClick={() => void loadData()} disabled={loading}>
            <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} aria-hidden="true" />
            {t("刷新", "Refresh")}
          </Button>
        </div>
      </div>

      {/* SWIMLANE CALENDAR VIEW with dnd-kit */}
      {viewMode === "calendar" && calendar && (
        <DndContext sensors={sensors} onDragStart={handleDragStart} onDragEnd={handleDragEnd}>
          <section className="overflow-x-auto rounded-lg border border-border bg-white shadow-sm">
            <table className="w-full min-w-[1100px] border-collapse text-xs">
              <thead>
                <tr className="border-b border-border bg-muted/60 text-muted-foreground">
                  <th className="w-60 border-r border-border p-3 text-left font-bold text-foreground">
                    账号泳道 · 时区 · PR 占比
                  </th>
                  {calendar.dates.map((d) => (
                    <th key={d} className="border-r border-border/70 p-2.5 text-center font-semibold last:border-r-0">
                      {formatDayHeader(d)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {calendar.lanes.map((lane) => {
                  const laneAllTasks = Object.values(lane.tasks_by_date)
                    .flat()
                    .filter((t) => !hiddenTaskIds.has(t.id));
                  const dailyLimit = lane.schedule_config?.posts_per_day ?? 1;
                  return (
                    <tr key={lane.account_id} className="align-top">
                      {renderLaneHeader(lane)}
                      {calendar.dates.map((d) => {
                        const cellTasks = (lane.tasks_by_date[d] || []).filter((t) => !hiddenTaskIds.has(t.id));
                        return (
                          <DroppableCell
                            key={d}
                            accountId={lane.account_id}
                            dateStr={d}
                            dailyLimit={dailyLimit}
                            cellTasks={cellTasks}
                            laneAllTasks={laneAllTasks}
                            onPublishNow={(t) => void handlePublishNow(t)}
                            onOpenMoveModal={openMoveModal}
                            onOptimisticCancel={handleOptimisticCancel}
                          />
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </section>

          <DragOverlay>
            {activeDragTask && (
              <div className="w-44 rounded-md border-2 border-primary bg-white p-2.5 text-xs shadow-md">
                <div className="font-mono font-bold text-primary">
                  {activeDragTask.local_time_display || formatViewerTime(activeDragTask.scheduled_at)}
                </div>
                <p className="mt-1 line-clamp-2 text-[11px] text-slate-700">{activeDragTask.candidate_body}</p>
              </div>
            )}
          </DragOverlay>
        </DndContext>
      )}

      {/* LIST VIEW */}
      {viewMode === "list" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            {[
              { key: "", label: "全部" },
              { key: "SCHEDULED", label: "已排期" },
              { key: "PUBLISHED", label: "已发布" },
              { key: "FAILED", label: "发布失败" },
              { key: "EXPIRED", label: "已过期" },
            ].map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => setStatusFilter(tab.key)}
                className={cn(
                  "rounded-md px-3 py-1.5 font-semibold transition",
                  statusFilter === tab.key
                    ? "bg-primary text-white"
                    : "border border-border bg-white text-muted-foreground hover:text-foreground",
                )}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <section className="space-y-3">
            {visibleListTasks.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border bg-white p-10 text-center text-sm text-muted-foreground">
                当前筛选条件下暂无排期或发布任务。
              </div>
            ) : (
              visibleListTasks.map((t) => (
                <div key={t.id} className="rounded-lg border border-border bg-white p-4 shadow-sm">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <StatusBadge dict={PUBLISH_STATUS} value={t.status} />
                      <span className="rounded bg-slate-900 px-2 py-0.5 font-mono text-white">
                        {t.account_handle || t.account_id || "未指定账号"}
                      </span>
                      {t.candidate_post_type && <StatusBadge dict={POST_TYPE_META} value={t.candidate_post_type} />}
                      {t.candidate_genre && (
                        <span className="rounded bg-muted px-2 py-0.5 text-foreground">
                          {formatGenre(t.candidate_genre)}
                        </span>
                      )}
                      <span className="font-mono text-muted-foreground">
                        排期：{t.local_time_display ? `${t.local_time_display} / ` : ""}本地{" "}
                        {new Date(t.scheduled_at).toLocaleString()}
                      </span>
                      {t.threads_post_id && (
                        <span className="font-mono text-emerald-700">帖子 ID：{t.threads_post_id}</span>
                      )}
                    </div>

                    {t.status !== "PUBLISHED" && (
                      <div className="flex flex-wrap gap-2">
                        <Button variant="outline" size="sm" onClick={() => openMoveModal(t)} disabled={loading}>
                          <ArrowRightLeft className="h-3.5 w-3.5" aria-hidden="true" />
                          移动 / 改期
                        </Button>
                        <Button
                          variant={t.status === "FAILED" ? "default" : "outline"}
                          size="sm"
                          onClick={() => void handlePublishNow(t)}
                          disabled={loading}
                        >
                          {t.status === "FAILED" ? "立即重试" : "立即发布"}
                        </Button>
                        <Button
                          variant="destructiveOutline"
                          size="sm"
                          onClick={() => handleOptimisticCancel(t)}
                          disabled={loading}
                        >
                          取消排期
                        </Button>
                      </div>
                    )}
                  </div>

                  {t.candidate_body && (
                    <p className="mt-2.5 whitespace-pre-wrap rounded-md bg-muted/50 p-3 text-xs leading-relaxed text-foreground">
                      {t.candidate_body}
                    </p>
                  )}

                  {t.error_message && (
                    <p className="mt-2 rounded-md bg-danger/10 px-3 py-1.5 text-xs text-danger">
                      失败原因：{t.error_message}
                    </p>
                  )}
                </div>
              ))
            )}
          </section>
        </div>
      )}

      {/* Keyboard-Accessible Move / Reschedule Dialog */}
      <Dialog.Root
        open={moveTask !== null}
        onOpenChange={(open) => {
          if (!open) setMoveTask(null);
        }}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[1px]" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[92vw] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-white p-5 shadow-md focus:outline-none">
            <div className="flex items-center justify-between">
              <Dialog.Title className="text-base font-bold text-foreground">移动排期 / 切换账号</Dialog.Title>
              <button
                type="button"
                onClick={() => setMoveTask(null)}
                aria-label="关闭窗口"
                className="rounded-sm p-1 text-muted-foreground hover:bg-muted"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {moveTask && (
              <div className="mt-4 space-y-3.5 text-xs">
                <p className="line-clamp-2 rounded-md bg-muted/60 p-2.5 text-slate-700">{moveTask.candidate_body}</p>

                <div>
                  <label htmlFor="move-account-select" className="mb-1 block font-semibold text-foreground">
                    目标发布账号
                  </label>
                  <select
                    id="move-account-select"
                    value={moveAccountId}
                    onChange={(e) => {
                      setMoveAccountId(e.target.value);
                      setMoveAllowMismatch(false);
                      setMoveHint("");
                    }}
                    className="w-full rounded-md border border-border bg-white px-3 py-2 text-xs"
                  >
                    {accounts.map((acc) => (
                      <option key={acc.id} value={acc.id}>
                        {acc.handle} · {acc.display_name}（{acc.timezone}）
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <div className="mb-1 flex items-center justify-between">
                    <label htmlFor="move-time-input" className="font-semibold text-foreground">
                      发布时间（本地时间）
                    </label>
                    <button
                      type="button"
                      onClick={() => void handleRecommendSlotForMove()}
                      disabled={loading}
                      className="font-semibold text-primary hover:underline"
                    >
                      按时区窗口随机推荐
                    </button>
                  </div>
                  <input
                    id="move-time-input"
                    type="datetime-local"
                    value={moveTime}
                    onChange={(e) => {
                      setMoveTime(e.target.value);
                      setMoveHint("");
                    }}
                    className="w-full rounded-md border border-border bg-white px-3 py-2 text-xs"
                  />
                  {moveHint && <p className="mt-1 text-[11px] font-medium text-primary">推荐账号本地时间：{moveHint}</p>}
                </div>

                {Boolean(
                  moveTask.persona_bound_account_id &&
                    moveAccountId &&
                    moveTask.persona_bound_account_id !== moveAccountId,
                ) && (
                  <label className="flex cursor-pointer items-start gap-2 rounded-md border border-warning/40 bg-warning/15 p-2.5 text-amber-950">
                    <input
                      type="checkbox"
                      className="mt-0.5"
                      checked={moveAllowMismatch}
                      onChange={(e) => setMoveAllowMismatch(e.target.checked)}
                    />
                    <span>所选账号与该稿件人设默认绑定账号不一致，确认跨账号排期。</span>
                  </label>
                )}

                <div className="flex justify-end gap-2 pt-2">
                  <Button variant="outline" size="sm" onClick={() => setMoveTask(null)}>
                    取消
                  </Button>
                  <Button
                    variant="default"
                    size="sm"
                    disabled={
                      loading ||
                      Boolean(
                        moveTask.persona_bound_account_id &&
                          moveAccountId &&
                          moveTask.persona_bound_account_id !== moveAccountId &&
                          !moveAllowMismatch,
                      )
                    }
                    onClick={() => void handleSaveMove()}
                  >
                    {loading ? "保存中…" : "确认移动"}
                  </Button>
                </div>
              </div>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      {/* Cross-Account Drag Confirm Dialog */}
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
    </main>
  );
}
