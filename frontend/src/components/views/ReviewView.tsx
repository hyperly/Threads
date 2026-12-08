"use client";

import * as React from "react";
import Link from "next/link";
import * as Dialog from "@radix-ui/react-dialog";
import {
  BookOpen,
  CalendarClock,
  CheckCheck,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  History,
  Keyboard,
  ListFilter,
  MessageSquareText,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
  Undo2,
  Wand2,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { OverlapDiffViewer, VersionDiffViewer } from "@/components/biz/DiffViewer";
import { useRuntimeMode } from "@/components/biz/EnvModeBadge";
import { GateVerdict } from "@/components/biz/GateVerdict";
import { StatusBadge } from "@/components/biz/StatusBadge";
import { ThreadsPostPreview } from "@/components/biz/ThreadsPostPreview";
import { Button } from "@/components/ui/button";
import { TermHint } from "@/components/ui/tooltip";
import {
  API_BASE,
  AccountItem,
  CandidateSummary,
  PersonaItem,
  REJECTION_CATEGORIES,
  ReviewDeck,
  approveCandidate,
  editCandidate,
  executePublishTask,
  fetchAccounts,
  fetchPendingCandidates,
  fetchPersonas,
  fetchReviewDeck,
  recommendPublishSlot,
  regenerateCandidate,
  rejectCandidate,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { CANDIDATE_STATUS, POST_TYPE_META } from "@/lib/dictionaries/status";
import { TERMS, formatEmbedCarrier, formatGenre } from "@/lib/dictionaries/terms";
import { useLocale } from "@/lib/i18n/locale";
import { cn } from "@/lib/utils";

type QueueFilter = "all" | "pr" | "daily" | "blocked";
type QueueSort = "oldest" | "newest" | "ai_desc";

function toLocalDatetimeInputValue(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function formatWaitDuration(iso: string): string {
  const ts = new Date(iso).getTime();
  if (Number.isNaN(ts)) return "-";
  const diffMin = Math.max(0, Math.floor((Date.now() - ts) / 60_000));
  if (diffMin < 1) return "刚刚";
  if (diffMin < 60) return `${diffMin}m`;
  const hours = Math.floor(diffMin / 60);
  if (hours < 24) return `${hours}h`;
  return `${Math.floor(hours / 24)}d`;
}

function getAiScore100(item: CandidateSummary): number {
  if (typeof item.gate_report?.ai_flavor_score_100 === "number") {
    return item.gate_report.ai_flavor_score_100;
  }
  return Math.round((item.ai_flavor_score || 0) * 100);
}

function isBatchEligibleDaily(item: CandidateSummary): boolean {
  const gateOk = item.review_status === "PENDING_REVIEW" && item.gate_report?.passed !== false;
  return gateOk && item.post_type !== "PR贴" && !item.needs_product_check;
}

function CollapsibleSection({
  title,
  summary,
  icon: Icon,
  defaultOpen = false,
  children,
}: {
  title: string;
  summary?: React.ReactNode;
  icon: React.ComponentType<{ className?: string }>;
  defaultOpen?: boolean;
  children: React.ReactNode;
}) {
  const [open, setOpen] = React.useState(defaultOpen);
  return (
    <section className="overflow-hidden rounded-lg border border-border bg-white shadow-sm">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-muted/50"
      >
        <div className="flex min-w-0 items-center gap-2">
          {open ? (
            <ChevronDown className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          ) : (
            <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          )}
          <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          <span className="truncate text-sm font-bold text-foreground">{title}</span>
        </div>
        {summary && <div className="shrink-0 text-xs text-muted-foreground">{summary}</div>}
      </button>
      {open && <div className="border-t border-border p-4">{children}</div>}
    </section>
  );
}

export default function ReviewView() {
  const { t } = useLocale();
  const [queue, setQueue] = React.useState<CandidateSummary[]>([]);
  const [accounts, setAccounts] = React.useState<AccountItem[]>([]);
  const [personas, setPersonas] = React.useState<PersonaItem[]>([]);
  const [selectedAccountId, setSelectedAccountId] = React.useState<string>("");
  const [selectedId, setSelectedId] = React.useState<string | null>(null);
  const [deck, setDeck] = React.useState<ReviewDeck | null>(null);
  const [deckLoading, setDeckLoading] = React.useState(false);
  const [actionLoading, setActionLoading] = React.useState<string | null>(null);

  // Queue filter, sort & mobile drawer
  const [filter, setFilter] = React.useState<QueueFilter>("all");
  const [sortBy, setSortBy] = React.useState<QueueSort>("oldest");
  const [mobileQueueOpen, setMobileQueueOpen] = React.useState(false);
  const [shortcutsOpen, setShortcutsOpen] = React.useState(false);

  // Confirmations
  const [confirmImmediateOpen, setConfirmImmediateOpen] = React.useState(false);
  const [confirmBatchOpen, setConfirmBatchOpen] = React.useState(false);
  const { data: runtimeMode } = useRuntimeMode();

  // Review guards
  const [productCheckConfirmed, setProductCheckConfirmed] = React.useState(false);
  const [allowAccountMismatch, setAllowAccountMismatch] = React.useState(false);

  // Schedule datetime picker (default +1h, or 1-click recommended slot)
  const [scheduledAt, setScheduledAt] = React.useState<string>(() =>
    toLocalDatetimeInputValue(new Date(Date.now() + 3600 * 1000).toISOString()),
  );
  const [recommendedHint, setRecommendedHint] = React.useState<string>("");

  // Structured Rejection
  const [showRejectForm, setShowRejectForm] = React.useState(false);
  const [rejectCategory, setRejectCategory] = React.useState<string>(REJECTION_CATEGORIES[0]);
  const [rejectElementId, setRejectElementId] = React.useState<string>("");
  const [rejectDetail, setRejectDetail] = React.useState<string>("");

  // In-place Edit & Partial Regenerate
  const [isEditingBody, setIsEditingBody] = React.useState(false);
  const [editedBody, setEditedBody] = React.useState("");
  const [regenInstruction, setRegenInstruction] = React.useState("");

  // Version Diff index
  const [selectedHistoryIdx, setSelectedHistoryIdx] = React.useState<number>(0);

  const accountById = React.useMemo(() => new Map(accounts.map((a) => [a.id, a])), [accounts]);
  const personaById = React.useMemo(() => new Map(personas.map((p) => [p.id, p])), [personas]);

  const loadQueue = React.useCallback(async () => {
    setActionLoading("refresh");
    try {
      const [items, accs, pers] = await Promise.all([
        fetchPendingCandidates(true),
        fetchAccounts("ACTIVE"),
        fetchPersonas(),
      ]);
      setQueue(items);
      setAccounts(accs);
      setPersonas(pers);
      if (accs.length > 0) {
        setSelectedAccountId((prev) => prev || accs[0].id);
      }
      if (items.length === 0) {
        setSelectedId(null);
        setDeck(null);
      }
    } catch (err) {
      toast.error(`加载待审核队列失败：${errorMessage(err)}`);
    } finally {
      setActionLoading(null);
    }
  }, []);

  React.useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  // Filtered & sorted queue
  const visibleQueue = React.useMemo(() => {
    const filtered = queue.filter((item) => {
      if (filter === "pr") return item.post_type === "PR贴";
      if (filter === "daily") return item.post_type !== "PR贴";
      if (filter === "blocked") return item.review_status === "GATE_BLOCKED" || item.gate_report?.passed === false;
      return true;
    });
    return [...filtered].sort((a, b) => {
      if (sortBy === "oldest") return new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
      if (sortBy === "newest") return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
      return getAiScore100(b) - getAiScore100(a);
    });
  }, [queue, filter, sortBy]);

  // Keep selectedId synced to visibleQueue
  React.useEffect(() => {
    if (visibleQueue.length === 0) {
      setSelectedId(null);
      setDeck(null);
      return;
    }
    if (!selectedId || !visibleQueue.some((i) => i.id === selectedId)) {
      setSelectedId(visibleQueue[0].id);
    }
  }, [visibleQueue, selectedId]);

  // Fetch review deck on selection change
  React.useEffect(() => {
    if (!selectedId) return;
    let cancelled = false;
    setDeckLoading(true);
    setProductCheckConfirmed(false);
    setAllowAccountMismatch(false);
    setShowRejectForm(false);
    setIsEditingBody(false);
    setRegenInstruction("");
    setRejectDetail("");
    setRecommendedHint("");
    setSelectedHistoryIdx(0);

    fetchReviewDeck(selectedId)
      .then((d) => {
        if (cancelled) return;
        setDeck(d);
        setEditedBody(d.middle_column.body);
        const firstElem = d.right_column.element_breakdown[0]?.element_id ?? "";
        setRejectElementId(firstElem);
        const boundAcc = d.right_column.persona?.bound_account_id;
        if (boundAcc && accounts.some((a) => a.id === boundAcc)) {
          setSelectedAccountId(boundAcc);
        }
      })
      .catch((err) => {
        if (!cancelled) toast.error(`加载审核详情失败：${errorMessage(err)}`);
      })
      .finally(() => {
        if (!cancelled) setDeckLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [selectedId, accounts]);

  const batchEligibleItems = React.useMemo(() => queue.filter(isBatchEligibleDaily), [queue]);

  const approveBlockedByRv3 = Boolean(deck?.right_column.flags.needs_product_check && !productCheckConfirmed);
  const approveBlockedByGate = deck?.review_status === "GATE_BLOCKED" || deck?.right_column.gate_passed === false;
  const boundAccountId = deck?.right_column.persona?.bound_account_id ?? null;
  const hasAccountMismatch = Boolean(boundAccountId && selectedAccountId && boundAccountId !== selectedAccountId);
  const approveBlocked = approveBlockedByGate || approveBlockedByRv3 || (hasAccountMismatch && !allowAccountMismatch);

  const handleRecommendSlot = async () => {
    const accId = selectedAccountId || boundAccountId || accounts[0]?.id;
    if (!accId) {
      toast.error("请先选择发布账号");
      return;
    }
    setActionLoading("recommend");
    try {
      const slot = await recommendPublishSlot(accId);
      setScheduledAt(toLocalDatetimeInputValue(slot.recommended_at));
      setRecommendedHint(`${slot.local_display}（${slot.window_label} 随机）`);
      toast.success(`已推荐账号本地时间：${slot.local_display}`);
    } catch (err) {
      toast.error(`推荐排期失败：${errorMessage(err)}`);
    } finally {
      setActionLoading(null);
    }
  };

  const handleApprove = React.useCallback(
    async (publishNow: boolean) => {
      if (!deck) return;
      setActionLoading(publishNow ? "publish-now" : "approve");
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
          setConfirmImmediateOpen(false);
          if (pub.status === "PUBLISHED") {
            toast.success(`已通过并发布：帖子 ID ${pub.threads_post_id}`);
          } else {
            toast.error(`发布失败：${pub.error_message ?? pub.status}`);
          }
        } else {
          toast.success(
            `已通过并排期至 ${recommendedHint || (scheduledAt ? new Date(scheduledAt).toLocaleString() : "立即")}`,
          );
        }
        await loadQueue();
      } catch (err) {
        toast.error(`操作失败：${errorMessage(err)}`);
      } finally {
        setActionLoading(null);
      }
    },
    [deck, productCheckConfirmed, scheduledAt, selectedAccountId, allowAccountMismatch, recommendedHint, loadQueue],
  );

  const handleBatchApproveDaily = async () => {
    if (batchEligibleItems.length === 0) return;
    setActionLoading("batch");
    let ok = 0;
    let failed = 0;
    try {
      for (const item of batchEligibleItems) {
        try {
          const accId =
            item.account_id ||
            (item.persona_id ? personaById.get(item.persona_id)?.account_id : null) ||
            accounts[0]?.id;
          let slotIso: string | undefined;
          if (accId) {
            try {
              const slot = await recommendPublishSlot(accId);
              slotIso = slot.recommended_at;
            } catch {
              slotIso = undefined;
            }
          }
          await approveCandidate(item.id, {
            product_check_confirmed: false,
            schedule_publish: true,
            scheduled_at: slotIso,
            account_id: accId || undefined,
            allow_account_mismatch: false,
          });
          ok += 1;
        } catch {
          failed += 1;
        }
      }
      setConfirmBatchOpen(false);
      if (failed === 0) {
        toast.success(`已批量通过并按时区窗口排期 ${ok} 条纯日常贴`);
      } else {
        toast.warning(`批量完成：成功 ${ok} 条，跳过/失败 ${failed} 条`);
      }
      await loadQueue();
    } finally {
      setActionLoading(null);
    }
  };

  const handleSaveDirectEdit = async (overrideBody?: string, note?: string) => {
    if (!deck) return;
    const textToSave = (overrideBody ?? editedBody).trim();
    if (!textToSave) {
      toast.error("正文不能为空");
      return;
    }
    setActionLoading("edit");
    try {
      const res = await editCandidate(deck.candidate_id, {
        body: textToSave,
        edit_note: note ?? "审核台直接修改正文",
      });
      setDeck(res.review_deck);
      setEditedBody(res.review_deck.middle_column.body);
      setIsEditingBody(false);
      toast.success("已保存修改、留存历史版本并重新完成质检");
      await loadQueue();
    } catch (err) {
      toast.error(`保存修改失败：${errorMessage(err)}`);
    } finally {
      setActionLoading(null);
    }
  };

  const handlePartialRegen = async (scope: "hook" | "ending" | "brand_line" | "full") => {
    if (!deck) return;
    setActionLoading(`regen-${scope}`);
    try {
      const res = await regenerateCandidate(deck.candidate_id, {
        scope,
        instruction: regenInstruction.trim() || undefined,
      });
      setDeck(res.review_deck);
      setEditedBody(res.review_deck.middle_column.body);
      setRegenInstruction("");
      toast.success("已局部重写、保留旧版本并重新完成质检");
      await loadQueue();
    } catch (err) {
      toast.error(`重写失败：${errorMessage(err)}`);
    } finally {
      setActionLoading(null);
    }
  };

  const handleReject = async () => {
    if (!deck) return;
    if (!rejectElementId) {
      toast.error("请先选择一个指向元素");
      return;
    }
    setActionLoading("reject");
    try {
      const res = await rejectCandidate(deck.candidate_id, {
        category: rejectCategory,
        target_element_id: rejectElementId,
        detail: rejectDetail.trim(),
      });
      toast.success(
        res.constraint_suggestion_triggered
          ? `已打回（${rejectCategory}），该元素累计打回 ≥3 次，已自动生成约束建议`
          : `已结构化打回（${rejectCategory}）`,
      );
      setShowRejectForm(false);
      await loadQueue();
    } catch (err) {
      toast.error(`打回失败：${errorMessage(err)}`);
    } finally {
      setActionLoading(null);
    }
  };

  // Keyboard shortcuts: J/K switch, A approve & schedule, R reject, E edit, ? help
  React.useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName?.toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select" || (e.target as HTMLElement)?.isContentEditable) {
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;

      const key = e.key.toLowerCase();
      if (key === "?" || (e.shiftKey && key === "/")) {
        e.preventDefault();
        setShortcutsOpen((v) => !v);
        return;
      }
      if (visibleQueue.length === 0) return;
      const curIdx = visibleQueue.findIndex((i) => i.id === selectedId);

      if (key === "j" || e.key === "ArrowDown") {
        e.preventDefault();
        const nextIdx = curIdx < visibleQueue.length - 1 ? curIdx + 1 : 0;
        setSelectedId(visibleQueue[nextIdx].id);
      } else if (key === "k" || e.key === "ArrowUp") {
        e.preventDefault();
        const prevIdx = curIdx > 0 ? curIdx - 1 : visibleQueue.length - 1;
        setSelectedId(visibleQueue[prevIdx].id);
      } else if (key === "e" && deck) {
        e.preventDefault();
        setIsEditingBody((v) => !v);
      } else if (key === "r" && deck) {
        e.preventDefault();
        setShowRejectForm((v) => !v);
      } else if (key === "a" && deck && !approveBlocked && !actionLoading) {
        e.preventDefault();
        void handleApprove(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [visibleQueue, selectedId, deck, approveBlocked, actionLoading, handleApprove]);

  // Derived data for selected deck
  const targetAccount = accountById.get(selectedAccountId) ?? accounts[0] ?? null;
  const previewHandle =
    targetAccount?.handle || deck?.right_column.persona?.bound_account_handle || "@demo_account";
  const previewDisplayName =
    targetAccount?.display_name || deck?.right_column.persona?.name || undefined;

  const gateChecks = deck?.right_column.gate_checks || [];
  const qg7Check = gateChecks.find((c) => c.rule_id === "QG-7");
  const personaOk = !qg7Check || qg7Check.passed;
  const memoryConflicts = deck?.right_column.memory_conflicts || [];
  const aiScore100 =
    deck?.right_column.ai_flavor_score_100 ?? Math.round((deck?.middle_column.ai_flavor_score ?? 0) * 100);
  const selfAuditList = deck?.right_column.self_audit_11 || [];
  const selfAuditPassCount = selfAuditList.filter((x) => x.passed).length;
  const versionHistory = deck?.right_column.version_history || [];

  const renderQueuePanel = () => (
    <div className="flex h-full flex-col">
      <div className="border-b border-border px-3.5 py-2.5">
        <div className="flex items-center justify-between text-xs font-semibold text-muted-foreground">
          <span>队列 ({visibleQueue.length})</span>
          <span className="font-mono text-[11px]">J / K 切换</span>
        </div>
      </div>

      <div className="flex-1 space-y-1.5 overflow-y-auto p-2.5">
        {visibleQueue.length === 0 ? (
          <div className="rounded-md border border-dashed border-border p-6 text-center text-xs text-muted-foreground">
            当前筛选条件下暂无待审稿件
          </div>
        ) : (
          visibleQueue.map((item) => {
            const active = item.id === selectedId;
            const blocked = item.review_status === "GATE_BLOCKED" || item.gate_report?.passed === false;
            const acc = item.account_id ? accountById.get(item.account_id) : null;
            const per = item.persona_id ? personaById.get(item.persona_id) : null;
            const itemAi100 = getAiScore100(item);

            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setSelectedId(item.id);
                  setMobileQueueOpen(false);
                }}
                className={cn(
                  "w-full rounded-md border p-3 text-left transition-all",
                  active
                    ? "border-primary bg-primary/5 shadow-sm ring-1 ring-primary/30"
                    : "border-border bg-white hover:border-slate-300 hover:bg-muted/40",
                )}
              >
                <div className="flex items-center justify-between gap-1.5">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <span
                      className={cn(
                        "rounded-full px-2 py-0.5 text-[11px] font-semibold",
                        item.post_type === "PR贴"
                          ? "bg-accent-pr/15 text-purple-800"
                          : "bg-muted text-muted-foreground",
                      )}
                    >
                      {item.post_type === "PR贴" ? "PR 贴" : "日常"}
                    </span>
                    <span className="truncate text-xs font-medium text-foreground">{formatGenre(item.genre)}</span>
                  </div>
                  <span className="inline-flex shrink-0 items-center gap-1 font-mono text-[11px] text-muted-foreground">
                    <Clock className="h-3 w-3" aria-hidden="true" />
                    {formatWaitDuration(item.created_at)}
                  </span>
                </div>

                <div className="mt-1.5 flex items-center gap-1.5 text-xs text-muted-foreground">
                  <span className="truncate font-mono font-medium text-slate-700">
                    {acc?.handle || (per?.name ? per.name.split("/")[0].trim() : "未绑账号")}
                  </span>
                  {item.needs_product_check && (
                    <span className="rounded bg-warning/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-900">
                      需核对功能
                    </span>
                  )}
                </div>

                <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-foreground">
                  {item.body || "（空正文）"}
                </p>

                <div className="mt-2 flex items-center justify-between text-[11px]">
                  <span
                    className={cn(
                      "inline-flex items-center gap-1 font-semibold",
                      blocked ? "text-danger" : "text-emerald-700",
                    )}
                  >
                    {blocked ? (
                      <>
                        <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                        需修改
                      </>
                    ) : (
                      <>
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        质检通过
                      </>
                    )}
                  </span>
                  <span
                    className={cn(
                      "font-mono font-semibold",
                      itemAi100 > 40 ? "text-danger" : "text-muted-foreground",
                    )}
                  >
                    AI 味 {itemAi100}
                  </span>
                </div>
              </button>
            );
          })
        )}
      </div>
    </div>
  );

  return (
    <div className="flex flex-col">
      {/* Sticky Filter & Batch Toolbar */}
      <div className="border-b border-border bg-white px-4 py-3 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              className="xl:hidden"
              onClick={() => setMobileQueueOpen(true)}
            >
              <ListFilter className="h-3.5 w-3.5" aria-hidden="true" />
              队列 ({visibleQueue.length})
            </Button>

            <h1 className="text-base font-bold text-foreground">待审核</h1>
            <span className="rounded-full bg-primary/10 px-2.5 py-0.5 font-mono text-xs font-bold text-primary">
              {queue.length}
            </span>

            <div className="ml-1 flex flex-wrap items-center gap-1 rounded-md bg-muted p-0.5">
              {(
                [
                  ["all", `全部 (${queue.length})`],
                  ["pr", `PR 贴 (${queue.filter((x) => x.post_type === "PR贴").length})`],
                  ["daily", `日常贴 (${queue.filter((x) => x.post_type !== "PR贴").length})`],
                  [
                    "blocked",
                    `需修改 (${queue.filter((x) => x.review_status === "GATE_BLOCKED" || x.gate_report?.passed === false).length})`,
                  ],
                ] as [QueueFilter, string][]
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setFilter(key)}
                  className={cn(
                    "rounded-sm px-2.5 py-1 text-xs font-semibold transition-colors",
                    filter === key ? "bg-white text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {label}
                </button>
              ))}
            </div>

            <label className="sr-only" htmlFor="review-sort-select">
              队列排序方式
            </label>
            <select
              id="review-sort-select"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as QueueSort)}
              className="rounded-md border border-border bg-white px-2.5 py-1.5 text-xs font-medium text-foreground"
            >
              <option value="oldest">{t("排序：等待最久", "Sort: Oldest first")}</option>
              <option value="newest">{t("排序：最新生成", "Sort: Newest first")}</option>
              <option value="ai_desc">{t("排序：AI 味从高到低", "Sort: Highest AI score")}</option>
            </select>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {batchEligibleItems.length > 0 && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setConfirmBatchOpen(true)}
                disabled={actionLoading !== null}
                title={t(
                  "仅批量通过全部质检通过、且无需核对产品功能的纯日常贴（PR 贴不支持批量）",
                  "Batch approve QC-passed daily posts only (PR posts require manual review)",
                )}
              >
                <CheckCheck className="h-3.5 w-3.5 text-success" aria-hidden="true" />
                {t(`批量通过日常贴 (${batchEligibleItems.length})`, `Batch Approve Daily (${batchEligibleItems.length})`)}
              </Button>
            )}

            <Button variant="ghost" size="sm" onClick={() => setShortcutsOpen(true)} title={t("键盘快捷键 (?)", "Shortcuts (?)")}>
              <Keyboard className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">{t("快捷键", "Shortcuts")}</span>
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={() => void loadQueue()}
              disabled={actionLoading === "refresh"}
            >
              <RefreshCw
                className={cn("h-3.5 w-3.5", actionLoading === "refresh" && "animate-spin")}
                aria-hidden="true"
              />
              {t("刷新", "Refresh")}
            </Button>

            <Button asChild size="sm">
              <Link href="/studio">{t("+ 新建创作", "+ New Draft")}</Link>
            </Button>
          </div>
        </div>
      </div>

      {/* Main 3-Pane Workspace */}
      {queue.length === 0 ? (
        <main className="mx-auto flex max-w-xl flex-1 flex-col items-center justify-center px-6 py-20 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-full bg-success/10 text-success">
            <CheckCircle2 className="h-6 w-6" aria-hidden="true" />
          </div>
          <h2 className="mt-4 text-base font-bold text-foreground">当前没有待审核的候选稿</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            前往「创作」选择选题与人设生成新帖子，通过自动质检后会自动进入审核队列。
          </p>
          <div className="mt-5 flex gap-2.5">
            <Button asChild>
              <Link href="/studio">前往创作 →</Link>
            </Button>
            <Button variant="outline" asChild>
              <Link href="/schedule">查看排期日历</Link>
            </Button>
          </div>
        </main>
      ) : (
        <div className="flex flex-1 items-start">
          {/* Left Queue Sidebar (xl+) */}
          <aside className="sticky top-14 hidden h-[calc(100vh-3.5rem)] w-[290px] shrink-0 border-r border-border bg-white xl:block">
            {renderQueuePanel()}
          </aside>

          {/* Center + Sticky Right Decision Panel */}
          <main className="min-w-0 flex-1 p-4 sm:p-6">
            {!deck || deckLoading ? (
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
                <div className="space-y-4 lg:col-span-7">
                  <div className="h-64 animate-pulse rounded-lg border border-border bg-white" />
                  <div className="h-14 animate-pulse rounded-lg border border-border bg-white" />
                </div>
                <div className="h-96 animate-pulse rounded-lg border border-border bg-white lg:col-span-5" />
              </div>
            ) : (
              <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
                {/* CENTER COLUMN: Threads Native Preview + Collapsible Evidence */}
                <div className="space-y-4 lg:col-span-7">
                  {/* Context Tags Strip */}
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge dict={CANDIDATE_STATUS} value={deck.review_status} />
                    <StatusBadge dict={POST_TYPE_META} value={deck.middle_column.post_type} />
                    <span className="rounded-full border border-border bg-white px-2.5 py-0.5 text-xs font-semibold text-foreground">
                      {formatGenre(deck.middle_column.genre)}
                    </span>
                    <span className="rounded-full border border-border bg-muted px-2.5 py-0.5 text-xs text-muted-foreground">
                      植入方式：{formatEmbedCarrier(deck.middle_column.embed_carrier)}
                    </span>
                    {deck.right_column.flags.is_concept && (
                      <span className="rounded-full border border-info/30 bg-info/10 px-2.5 py-0.5 text-xs font-semibold text-sky-900">
                        <TermHint label={TERMS.is_concept.label} hint={TERMS.is_concept.hint} />
                      </span>
                    )}
                  </div>

                  {/* Authentic Threads Post Preview + In-place Edit */}
                  <ThreadsPostPreview
                    handle={previewHandle}
                    displayName={previewDisplayName}
                    avatarUrl={targetAccount?.avatar_url}
                    body={deck.middle_column.body}
                    renderedAssetUrl={deck.middle_column.rendered_asset_url}
                    apiBase={API_BASE}
                    isEditing={isEditingBody}
                    editedBody={editedBody}
                    onEditedBodyChange={setEditedBody}
                    onStartEdit={() => {
                      setEditedBody(deck.middle_column.body);
                      setIsEditingBody(true);
                    }}
                    onCancelEdit={() => {
                      setIsEditingBody(false);
                      setEditedBody(deck.middle_column.body);
                    }}
                    onSaveEdit={() => void handleSaveDirectEdit()}
                    saving={actionLoading === "edit"}
                    fitPoint={deck.middle_column.fit_point}
                  />

                  {/* Partial & Full Regenerate Bar */}
                  <div className="rounded-lg border border-border bg-white p-4 shadow-sm">
                    <div className="mb-2 flex items-center justify-between gap-2 text-xs">
                      <span className="inline-flex items-center gap-1.5 font-bold text-foreground">
                        <Wand2 className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                        局部重写与润色（自动留存旧版本并重新质检）
                      </span>
                    </div>
                    <div className="flex flex-col gap-2 sm:flex-row">
                      <label htmlFor="regen-instruction-input" className="sr-only">
                        可选修改方向说明
                      </label>
                      <input
                        id="regen-instruction-input"
                        value={regenInstruction}
                        onChange={(e) => setRegenInstruction(e.target.value)}
                        placeholder="可选：写一句修改方向（如：开头更直接、减少说教感）"
                        className="flex-1 rounded-md border border-border bg-white px-3 py-1.5 text-xs text-foreground"
                      />
                      <div className="flex flex-wrap gap-1.5">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => void handlePartialRegen("hook")}
                          disabled={actionLoading !== null}
                        >
                          {actionLoading === "regen-hook" ? "重写中…" : "重写开头"}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => void handlePartialRegen("ending")}
                          disabled={actionLoading !== null}
                        >
                          {actionLoading === "regen-ending" ? "重写中…" : "重写结尾"}
                        </Button>
                        {deck.middle_column.post_type === "PR贴" && (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => void handlePartialRegen("brand_line")}
                            disabled={actionLoading !== null}
                          >
                            {actionLoading === "regen-brand_line" ? "重写中…" : "重写植入句"}
                          </Button>
                        )}
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => void handlePartialRegen("full")}
                          disabled={actionLoading !== null}
                        >
                          {actionLoading === "regen-full" ? "重写中…" : "整条重写"}
                        </Button>
                      </div>
                    </div>
                  </div>

                  {/* Accordion 1: Reference Cases + 5-gram Diff + Elements + Constraints (Collapsed by default) */}
                  <CollapsibleSection
                    title="生成依据（参考案例 · 查重对比 · 元素借改 · 约束）"
                    icon={BookOpen}
                    summary={`${deck.left_column.reference_cases.length} 条案例 · ${deck.right_column.element_breakdown.length} 个元素`}
                    defaultOpen={false}
                  >
                    <div className="space-y-5">
                      {/* Reference Cases with 5-gram Overlap Diff */}
                      {deck.left_column.reference_cases.map((refCase) => (
                        <div key={refCase.case_id} className="space-y-2.5 rounded-md border border-border bg-muted/20 p-3.5">
                          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                            <div className="flex items-center gap-2">
                              <span className="font-mono font-bold text-primary">{refCase.case_id}</span>
                              <span className="font-semibold text-foreground">{refCase.title_zh}</span>
                            </div>
                            <span
                              className={cn(
                                "rounded-full px-2 py-0.5 text-[11px] font-medium",
                                refCase.evidence_level === "仅首帖"
                                  ? "bg-warning/15 text-amber-900"
                                  : "bg-success/10 text-emerald-800",
                              )}
                            >
                              存档完整度：{refCase.evidence_level}
                            </span>
                          </div>
                          <OverlapDiffViewer
                            sourceLabel={`参考原帖 (${refCase.case_id})`}
                            sourceText={refCase.archive_text}
                            targetLabel="当前待审成稿"
                            targetText={deck.middle_column.body}
                          />
                        </div>
                      ))}

                      {/* Element Breakdown */}
                      {deck.right_column.element_breakdown.length > 0 && (
                        <div className="space-y-2">
                          <h3 className="text-xs font-bold text-foreground">元素借改明细</h3>
                          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                            {deck.right_column.element_breakdown.map((el) => (
                              <div key={el.element_id} className="rounded-md border border-border bg-muted/30 p-3 text-xs">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-mono font-bold text-foreground">{el.element_id}</span>
                                  <span className="rounded bg-white px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground">
                                    {el.slot} · {el.role}
                                  </span>
                                </div>
                                <p className="mt-1.5 text-slate-700">{el.borrowed_and_modified}</p>
                                <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-muted-foreground">
                                  <span>已发 {el.use_count} 次</span>
                                  <span>打回 {el.reject_count} 次</span>
                                  {el.skeptic_warning && (
                                    <span className="font-semibold text-danger">
                                      观众质疑累计 {el.skeptic_count} 次
                                    </span>
                                  )}
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Inherited Constraints */}
                      {deck.right_column.inherited_constraints_check.length > 0 && (
                        <div className="space-y-1.5">
                          <h3 className="text-xs font-bold text-foreground">继承约束逐条核对</h3>
                          <ul className="space-y-1 text-xs">
                            {deck.right_column.inherited_constraints_check.map((item, i) => (
                              <li key={i} className="flex items-start gap-2">
                                <span className={item.passed ? "font-bold text-success" : "font-bold text-danger"}>
                                  {item.passed ? "✓" : "✕"}
                                </span>
                                <span className="text-slate-700">{item.constraint}</span>
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  </CollapsibleSection>

                  {/* Accordion 2: Detailed Quality Checks (11 AI items, 11 Self-Audit, Brand Substitution) */}
                  <CollapsibleSection
                    title="详细检测（11 项 AI 味 · 真人自检 · 品牌替换测试）"
                    icon={Sparkles}
                    summary={
                      <span>
                        AI 味 {aiScore100}/100
                        {selfAuditList.length > 0 ? ` · 自检 ${selfAuditPassCount}/${selfAuditList.length}` : ""}
                      </span>
                    }
                    defaultOpen={false}
                  >
                    <div className="space-y-4 text-xs">
                      {/* 11 AI Flavor Breakdown */}
                      <div>
                        <h3 className="mb-2 font-bold text-foreground">
                          <TermHint label={TERMS.qc1.label} hint={TERMS.qc1.hint} /> 明细
                        </h3>
                        {(deck.right_column.ai_flavor_breakdown || []).length > 0 ? (
                          <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
                            {(deck.right_column.ai_flavor_breakdown || []).map((item) => (
                              <div
                                key={item.item_key}
                                className={cn(
                                  "flex items-center justify-between rounded-sm px-2.5 py-1.5",
                                  item.score > 0 ? "bg-warning/15 font-semibold text-amber-950" : "bg-muted text-muted-foreground",
                                )}
                              >
                                <span className="truncate">{item.name}</span>
                                <span className="ml-2 font-mono">{item.score}</span>
                              </div>
                            ))}
                          </div>
                        ) : (
                          <p className="text-muted-foreground">暂无细分数据</p>
                        )}
                      </div>

                      {/* 11 Self-Audit */}
                      {selfAuditList.length > 0 && (
                        <div className="border-t border-border pt-3">
                          <h3 className="mb-2 font-bold text-foreground">
                            真人化 11 项自检（{selfAuditPassCount}/{selfAuditList.length} 通过）
                          </h3>
                          <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                            {selfAuditList.map((item) => (
                              <div
                                key={item.index}
                                className={cn(
                                  "flex items-start gap-2 rounded-sm px-2.5 py-1.5",
                                  item.passed ? "bg-muted/60 text-slate-700" : "bg-danger/10 text-rose-900",
                                )}
                              >
                                <span className={item.passed ? "font-bold text-success" : "font-bold text-danger"}>
                                  {item.passed ? "✓" : "✕"}
                                </span>
                                <span>
                                  {item.index}. {item.question}
                                </span>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Brand Substitution */}
                      {deck.right_column.brand_substitution_check && (
                        <div className="border-t border-border pt-3">
                          <h3 className="mb-2 font-bold text-foreground">
                            <TermHint label={TERMS.qc4.label} hint={TERMS.qc4.hint} />
                          </h3>
                          {deck.right_column.brand_substitution_check.verdict && (
                            <p
                              className={cn(
                                "mb-2 rounded-md p-2.5 font-medium",
                                deck.right_column.brand_substitution_check.passed
                                  ? "bg-success/10 text-emerald-900"
                                  : "bg-danger/10 text-rose-900",
                              )}
                            >
                              {deck.right_column.brand_substitution_check.verdict}
                            </p>
                          )}
                          <div className="space-y-1 text-muted-foreground">
                            {deck.right_column.brand_substitution_check.questions.map((q, idx) => (
                              <p key={idx}>
                                • <strong className="text-foreground">{q.question}</strong> → {q.assessment}
                              </p>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  </CollapsibleSection>

                  {/* Accordion 3: Version History & Diff */}
                  {versionHistory.length > 0 && (
                    <CollapsibleSection
                      title={`版本历史对比（共 ${versionHistory.length} 个历史快照）`}
                      icon={History}
                      summary={`最近：${versionHistory[versionHistory.length - 1]?.action ?? "-"}`}
                      defaultOpen={false}
                    >
                      <div className="space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap gap-1.5">
                            {versionHistory.map((ver, idx) => (
                              <button
                                key={idx}
                                type="button"
                                onClick={() => setSelectedHistoryIdx(idx)}
                                className={cn(
                                  "rounded-md border px-2.5 py-1 text-xs font-medium transition-colors",
                                  selectedHistoryIdx === idx
                                    ? "border-primary bg-primary/10 font-semibold text-primary"
                                    : "border-border bg-white text-muted-foreground hover:text-foreground",
                                )}
                              >
                                v{idx + 1} · {ver.action}
                              </button>
                            ))}
                          </div>
                          {versionHistory[selectedHistoryIdx]?.body && (
                            <Button
                              variant="outline"
                              size="sm"
                              disabled={actionLoading !== null}
                              onClick={() =>
                                void handleSaveDirectEdit(
                                  versionHistory[selectedHistoryIdx].body,
                                  `恢复历史版本 v${selectedHistoryIdx + 1}`,
                                )
                              }
                            >
                              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                              恢复 v{selectedHistoryIdx + 1}
                            </Button>
                          )}
                        </div>
                        {versionHistory[selectedHistoryIdx] && (
                          <VersionDiffViewer
                            oldLabel={`历史 v${selectedHistoryIdx + 1} (${versionHistory[selectedHistoryIdx].action})`}
                            oldText={versionHistory[selectedHistoryIdx].body}
                            newLabel="当前版本"
                            newText={deck.middle_column.body}
                          />
                        )}
                      </div>
                    </CollapsibleSection>
                  )}

                  {/* Accordion 4: Suggested Comment Angles */}
                  {deck.middle_column.comment_angles.length > 0 && (
                    <CollapsibleSection
                      title="建议评论切入角"
                      icon={MessageSquareText}
                      summary={`${deck.middle_column.comment_angles.length} 条`}
                      defaultOpen={false}
                    >
                      <ul className="list-disc space-y-1.5 pl-4 text-xs text-slate-700">
                        {deck.middle_column.comment_angles.map((angle, i) => (
                          <li key={i}>{angle}</li>
                        ))}
                      </ul>
                    </CollapsibleSection>
                  )}
                </div>

                {/* RIGHT COLUMN: Sticky Decision Panel (1-screen decision without scrolling!) */}
                <aside className="space-y-4 lg:sticky lg:top-[4.5rem] lg:col-span-5">
                  <div className="space-y-4 rounded-lg border border-border bg-white p-5 shadow-sm">
                    {/* Verdict + 3 Core Checks */}
                    <GateVerdict
                      gatePassed={!approveBlockedByGate}
                      needsProductCheck={deck.right_column.flags.needs_product_check}
                      personaOk={personaOk}
                      personaError={qg7Check?.message}
                      memoryConflicts={memoryConflicts}
                      aiScore100={aiScore100}
                    />

                    {/* Persona Compact Card */}
                    {deck.right_column.persona && (
                      <div className="rounded-md border border-border bg-muted/40 p-3 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-bold text-foreground">
                            人设：{deck.right_column.persona.name}
                          </span>
                          {deck.right_column.persona.bound_account_handle && (
                            <span className="rounded bg-white px-2 py-0.5 font-mono text-[11px] font-semibold text-primary">
                              默认 {deck.right_column.persona.bound_account_handle}
                            </span>
                          )}
                        </div>
                        {deck.right_column.persona.must_avoid_topics.length > 0 && (
                          <p className="mt-1 text-[11px] text-muted-foreground">
                            避忌话题：{deck.right_column.persona.must_avoid_topics.join("、")}
                          </p>
                        )}
                      </div>
                    )}

                    {/* Downgrade Reason / Warnings */}
                    {deck.right_column.flags.downgrade_reason && (
                      <p className="rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
                        降级说明：{deck.right_column.flags.downgrade_reason}
                      </p>
                    )}
                    {deck.right_column.gate_warnings.length > 0 && (
                      <div className="space-y-1">
                        {deck.right_column.gate_warnings.map((w, i) => (
                          <p key={i} className="rounded-md bg-warning/15 px-3 py-1.5 text-xs text-amber-950">
                            {w}
                          </p>
                        ))}
                      </div>
                    )}

                    {/* Account + Schedule Picker */}
                    <div className="space-y-3 border-t border-border pt-3.5">
                      <div>
                        <label htmlFor="review-account-select" className="mb-1 block text-xs font-semibold text-foreground">
                          发布账号
                        </label>
                        <select
                          id="review-account-select"
                          value={selectedAccountId}
                          onChange={(e) => {
                            setSelectedAccountId(e.target.value);
                            setAllowAccountMismatch(false);
                            setRecommendedHint("");
                          }}
                          className="w-full rounded-md border border-border bg-white px-3 py-2 text-xs font-medium text-foreground"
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
                          <label htmlFor="review-schedule-input" className="text-xs font-semibold text-foreground">
                            排期发布时间
                          </label>
                          <button
                            type="button"
                            onClick={() => void handleRecommendSlot()}
                            disabled={actionLoading !== null}
                            className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline disabled:opacity-45"
                          >
                            <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" />
                            {actionLoading === "recommend" ? "计算中…" : "按时区窗口随机推荐"}
                          </button>
                        </div>
                        <input
                          id="review-schedule-input"
                          type="datetime-local"
                          value={scheduledAt}
                          onChange={(e) => {
                            setScheduledAt(e.target.value);
                            setRecommendedHint("");
                          }}
                          className="w-full rounded-md border border-border bg-white px-3 py-2 text-xs text-foreground"
                        />
                        {recommendedHint && (
                          <p className="mt-1 text-[11px] font-medium text-primary">
                            推荐账号本地时间：{recommendedHint}
                          </p>
                        )}
                      </div>
                    </div>

                    {/* Mandatory Checkboxes */}
                    {hasAccountMismatch && (
                      <label className="flex cursor-pointer items-start gap-2 rounded-md border border-warning/40 bg-warning/15 p-2.5 text-xs text-amber-950">
                        <input
                          type="checkbox"
                          className="mt-0.5"
                          checked={allowAccountMismatch}
                          onChange={(e) => setAllowAccountMismatch(e.target.checked)}
                        />
                        <span>
                          <strong>跨账号确认：</strong>当前所选账号与人设默认绑定账号（
                          {deck.right_column.persona?.bound_account_handle || boundAccountId}）不一致，确认跨账号发布。
                        </span>
                      </label>
                    )}

                    {deck.right_column.flags.needs_product_check && (
                      <label className="flex cursor-pointer items-start gap-2 rounded-md border border-danger/30 bg-danger/10 p-2.5 text-xs text-rose-900">
                        <input
                          type="checkbox"
                          className="mt-0.5"
                          checked={productCheckConfirmed}
                          onChange={(e) => setProductCheckConfirmed(e.target.checked)}
                        />
                        <span>
                          <TermHint label={TERMS.needs_product_check.label} hint={TERMS.needs_product_check.hint} />
                          ：已核对文中产品描述与当前真实功能一致。
                        </span>
                      </label>
                    )}

                    {/* Primary & Secondary Decision Buttons */}
                    <div className="space-y-2 pt-1">
                      <Button
                        variant="default"
                        size="lg"
                        onClick={() => void handleApprove(false)}
                        disabled={actionLoading !== null || approveBlocked}
                        className="w-full"
                      >
                        <CalendarClock className="h-4 w-4" aria-hidden="true" />
                        {actionLoading === "approve" ? "排期中…" : "通过并排期"}
                        <kbd className="ml-1 rounded bg-white/20 px-1.5 py-0.5 font-mono text-[11px]">A</kbd>
                      </Button>

                      <div className="grid grid-cols-2 gap-2">
                        <Button
                          variant={runtimeMode?.publish_dry_run === false ? "destructiveOutline" : "outline"}
                          onClick={() => setConfirmImmediateOpen(true)}
                          disabled={actionLoading !== null || approveBlocked}
                        >
                          <Send className="h-3.5 w-3.5" aria-hidden="true" />
                          立即发布…
                        </Button>
                        <Button
                          variant="destructiveOutline"
                          onClick={() => setShowRejectForm((v) => !v)}
                          disabled={actionLoading !== null}
                        >
                          <Undo2 className="h-3.5 w-3.5" aria-hidden="true" />
                          打回
                          <kbd className="ml-0.5 rounded bg-danger/10 px-1 font-mono text-[10px]">R</kbd>
                        </Button>
                      </div>
                    </div>

                    {/* Structured Rejection Drawer/Panel */}
                    {showRejectForm && (
                      <div className="space-y-3 rounded-md border border-danger/30 bg-danger/5 p-3.5 text-xs">
                        <div className="font-bold text-rose-900">结构化打回（自动沉淀约束，减少重复出错）</div>
                        <div>
                          <div className="mb-1.5 font-semibold text-foreground">打回原因</div>
                          <div className="flex flex-wrap gap-1.5">
                            {REJECTION_CATEGORIES.map((cat) => (
                              <button
                                key={cat}
                                type="button"
                                onClick={() => setRejectCategory(cat)}
                                className={cn(
                                  "rounded-full border px-2.5 py-1 text-xs font-medium transition-colors",
                                  rejectCategory === cat
                                    ? "border-danger bg-danger text-white"
                                    : "border-border bg-white text-foreground hover:bg-muted",
                                )}
                              >
                                {cat}
                              </button>
                            ))}
                          </div>
                        </div>

                        <div>
                          <label htmlFor="reject-element-select" className="mb-1 block font-semibold text-foreground">
                            指向参考元素
                          </label>
                          <select
                            id="reject-element-select"
                            value={rejectElementId}
                            onChange={(e) => setRejectElementId(e.target.value)}
                            className="w-full rounded-md border border-border bg-white px-2.5 py-1.5 font-mono text-xs"
                          >
                            {deck.right_column.element_breakdown.map((el) => (
                              <option key={el.element_id} value={el.element_id}>
                                {el.element_id} ({el.slot} · {el.role})
                              </option>
                            ))}
                          </select>
                        </div>

                        <div>
                          <label htmlFor="reject-detail-input" className="mb-1 block font-semibold text-foreground">
                            补充说明（可选）
                          </label>
                          <input
                            id="reject-detail-input"
                            value={rejectDetail}
                            onChange={(e) => setRejectDetail(e.target.value)}
                            placeholder="说明哪里生硬或不符合要求…"
                            className="w-full rounded-md border border-border bg-white px-2.5 py-1.5 text-xs"
                          />
                        </div>

                        <div className="flex justify-end gap-2">
                          <Button variant="outline" size="sm" onClick={() => setShowRejectForm(false)}>
                            取消
                          </Button>
                          <Button
                            variant="destructive"
                            size="sm"
                            disabled={actionLoading !== null}
                            onClick={() => void handleReject()}
                          >
                            {actionLoading === "reject" ? "提交中…" : "确认打回"}
                          </Button>
                        </div>
                      </div>
                    )}
                  </div>
                </aside>
              </div>
            )}
          </main>
        </div>
      )}

      {/* Mobile / Tablet Queue Drawer */}
      {mobileQueueOpen && (
        <div className="fixed inset-0 z-50 flex xl:hidden" role="dialog" aria-modal="true" aria-label="待审核队列">
          <div className="fixed inset-0 bg-slate-900/40" onClick={() => setMobileQueueOpen(false)} />
          <div className="relative z-10 flex h-full w-80 max-w-[85vw] flex-col bg-white shadow-md">
            <div className="flex items-center justify-between border-b border-border px-4 py-3">
              <span className="text-sm font-bold text-foreground">待审核队列</span>
              <button
                type="button"
                onClick={() => setMobileQueueOpen(false)}
                aria-label="关闭队列抽屉"
                className="rounded-sm p-1 text-muted-foreground hover:bg-muted"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="min-h-0 flex-1">{renderQueuePanel()}</div>
          </div>
        </div>
      )}

      {/* High-Risk Immediate Publish Confirm Dialog */}
      <ConfirmDialog
        open={confirmImmediateOpen}
        onOpenChange={setConfirmImmediateOpen}
        title={runtimeMode?.publish_dry_run === false ? "确认立即公开发布到 Threads" : "确认执行演练发布"}
        description={(() => {
          const isLive = runtimeMode?.publish_dry_run === false;
          return (
            <div className="space-y-2.5">
              <p>
                目标发布账号：
                <strong className="font-mono text-foreground">
                  {targetAccount ? `${targetAccount.handle} (${targetAccount.display_name})` : selectedAccountId || "未选择"}
                </strong>
              </p>
              <div
                className={cn(
                  "rounded-md border px-3 py-2 text-xs font-semibold",
                  isLive
                    ? "border-danger/40 bg-danger/10 text-danger"
                    : "border-success/30 bg-success/10 text-emerald-800",
                )}
              >
                {isLive
                  ? "当前处于【真实发布模式】：点击确认后将立即调用 Threads 官方接口对外发帖，不可撤回！"
                  : "当前处于【演练模式】：仅模拟走完发布与归因流程，不会向真实 Threads 账号发帖。"}
              </div>
            </div>
          );
        })()}
        tone={runtimeMode?.publish_dry_run === false ? "danger" : "warning"}
        confirmLabel={runtimeMode?.publish_dry_run === false ? "确认立即真实发布" : "确认演练发布"}
        loading={actionLoading === "publish-now"}
        onConfirm={() => handleApprove(true)}
      />

      {/* Batch Approve Eligible Daily Posts Confirm Dialog */}
      <ConfirmDialog
        open={confirmBatchOpen}
        onOpenChange={setConfirmBatchOpen}
        title={`批量通过并排期 ${batchEligibleItems.length} 条纯日常贴`}
        description={
          <div className="space-y-2">
            <p>
              仅处理<strong>全部自动质检通过、且无需核对产品功能的纯日常贴</strong>（PR 贴与门禁未通过稿件会自动排除）。
            </p>
            <p className="text-xs text-muted-foreground">
              每条帖子将自动按对应账号的本地时区与默认发布窗口随机安排排期时间，不会立即对外发布。
            </p>
          </div>
        }
        tone="default"
        confirmLabel={`确认批量排期 (${batchEligibleItems.length} 条)`}
        loading={actionLoading === "batch"}
        onConfirm={handleBatchApproveDaily}
      />

      {/* Mobile Sticky Decision Bar (< lg, sits right above mobile bottom nav) */}
      {deck && (
        <div
          aria-label="移动端快速审核操作栏"
          className="fixed inset-x-0 bottom-14 z-20 flex items-center gap-2 border-t border-border bg-white/95 px-3 py-2.5 shadow-md backdrop-blur lg:hidden"
        >
          <Button
            variant="destructiveOutline"
            size="sm"
            className="flex-1"
            onClick={() => setShowRejectForm((v) => !v)}
            disabled={actionLoading !== null}
          >
            <Undo2 className="h-4 w-4" aria-hidden="true" />
            打回
          </Button>
          <Button
            variant="default"
            size="sm"
            className="flex-[2]"
            onClick={() => void handleApprove(false)}
            disabled={actionLoading !== null || approveBlocked}
          >
            <CalendarClock className="h-4 w-4" aria-hidden="true" />
            {actionLoading === "approve" ? "排期中…" : "通过并排期"}
          </Button>
        </div>
      )}

      {/* Keyboard Shortcuts Help Dialog */}
      <Dialog.Root open={shortcutsOpen} onOpenChange={setShortcutsOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[1px]" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[90vw] max-w-sm -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-white p-5 shadow-md focus:outline-none">
            <div className="flex items-center justify-between">
              <Dialog.Title className="flex items-center gap-2 text-base font-bold text-foreground">
                <Keyboard className="h-4 w-4 text-primary" aria-hidden="true" />
                审核台快捷键
              </Dialog.Title>
              <button
                type="button"
                onClick={() => setShortcutsOpen(false)}
                aria-label="关闭快捷键说明"
                className="rounded-sm p-1 text-muted-foreground hover:bg-muted"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <ul className="mt-4 space-y-2 text-xs">
              {[
                ["J / ↓", "切换到下一条待审稿件"],
                ["K / ↑", "切换到上一条待审稿件"],
                ["A", "通过并排期当前稿件（未阻断时）"],
                ["E", "进入 / 退出正文就地编辑"],
                ["R", "展开 / 收起结构化打回面板"],
                ["?", "打开 / 关闭此快捷键帮助"],
                ["Ctrl K", "打开全局页面快速跳转"],
              ].map(([k, desc]) => (
                <li key={k} className="flex items-center justify-between rounded-sm bg-muted/60 px-3 py-2">
                  <span className="text-foreground">{desc}</span>
                  <kbd className="rounded border border-border bg-white px-2 py-0.5 font-mono font-bold text-foreground">
                    {k}
                  </kbd>
                </li>
              ))}
            </ul>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}
