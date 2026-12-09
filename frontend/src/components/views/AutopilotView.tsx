"use client";

import Link from "next/link";
import { useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  ArrowRightLeft,
  BookOpen,
  CalendarClock,
  CheckCircle2,
  Flame,
  ImagePlus,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Save,
  ScanText,
  Send,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  Wand2,
  X,
} from "lucide-react";

import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { HotTopicSourcesDialog } from "@/components/biz/HotTopicSourcesDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  AutopilotAccountItem,
  AutopilotMode,
  AutopilotQueueItem,
  confirmDailyCandidate,
  createManualHotTopic,
  discardDailyCandidate,
  executePublishTask,
  fetchAutopilotAccounts,
  fetchAutopilotQueue,
  fetchHotTopics,
  fetchHotTopicSources,
  HotTopicItem,
  HotTopicOcrResult,
  ocrHotTopicImage,
  refreshHotTopics,
  rewriteDailyCandidateTopic,
  runAutopilotGenerate,
  saveCandidateDraftVerbatim,
  swapDailyCandidateBackup,
  triggerAutopilotTick,
  updateAccountAutopilot,
  updateHotTopicStatus,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { getStatusMeta, PUBLISH_STATUS } from "@/lib/dictionaries/status";
import { useLocale } from "@/lib/i18n/locale";

const MODE_OPTIONS: Array<{ value: AutopilotMode; label: string; desc: string }> = [
  { value: "off", label: "关闭自动排产", desc: "仅在点击「立即生成」时产出日常贴" },
  { value: "review_required", label: "生成后人工确认（推荐）", desc: "AI 提前生成好日常贴并占好时段，确认后再发" },
  {
    value: "auto_unless_vetoed",
    label: "无人干预自动发",
    desc: "低风险日常贴到期无人否决自动发布；热点贴仍建议人工确认",
  },
];

const TOPIC_SOURCE_LABEL: Record<string, string> = {
  life_pillar: "生活支柱",
  hot_topic: "今日热点",
  manual: "自定义话题",
  weather: "城市天气",
};

const HOT_SOURCE_LABEL: Record<string, string> = {
  google_trends: "Google Trends",
  wikimedia: "Wikimedia",
  manual: "人工录入",
  demo: "离线示例",
};

function riskBadgeProps(level: string): { label: string; tone: "success" | "warning" | "danger" } {
  if (level === "high") return { label: "高风险 · 已拦截", tone: "danger" };
  if (level === "medium") return { label: "中风险 · 建议核对", tone: "warning" };
  return { label: "低风险 · 符合人设", tone: "success" };
}

export default function AutopilotView() {
  const queryClient = useQueryClient();
  const { t } = useLocale();

  const [selectedAccountId, setSelectedAccountId] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<"ALL" | "AWAITING_APPROVAL" | "SCHEDULED" | "PUBLISHED">("ALL");

  // Hot topic radar state
  const [radarOpen, setRadarOpen] = useState(true);
  const [sourcesDialogOpen, setSourcesDialogOpen] = useState(false);
  const [hotMarket, setHotMarket] = useState("US");
  const [showBlockedTopics, setShowBlockedTopics] = useState(false);
  const [refreshingHot, setRefreshingHot] = useState(false);
  const [manualHotTitle, setManualHotTitle] = useState("");
  const [manualHotSummary, setManualHotSummary] = useState("");
  const [addingHot, setAddingHot] = useState(false);
  const [pickedHotTopic, setPickedHotTopic] = useState<HotTopicItem | null>(null);

  // Image OCR state for manual hot topic
  const ocrFileInputRef = useRef<HTMLInputElement | null>(null);
  const [ocrRunning, setOcrRunning] = useState(false);
  const [ocrPreviewUrl, setOcrPreviewUrl] = useState<string | null>(null);
  const [ocrResult, setOcrResult] = useState<HotTopicOcrResult | null>(null);
  const [showRawOcr, setShowRawOcr] = useState(false);

  // Quick generate state
  const [customTopic, setCustomTopic] = useState("");
  const [generating, setGenerating] = useState(false);
  const [runningTick, setRunningTick] = useState(false);

  // Per-account local config edits
  const [modeDrafts, setModeDrafts] = useState<Record<string, AutopilotMode>>({});
  const [allowHotDrafts, setAllowHotDrafts] = useState<Record<string, boolean>>({});
  const [hotApprovalDrafts, setHotApprovalDrafts] = useState<Record<string, boolean>>({});
  const [savingAccId, setSavingAccId] = useState<string | null>(null);

  // Per-candidate inline editor drafts & busy states
  const [bodyDrafts, setBodyDrafts] = useState<Record<string, string>>({});
  const [acceptSettingDrafts, setAcceptSettingDrafts] = useState<Record<string, boolean>>({});
  const [rewriteInputs, setRewriteInputs] = useState<Record<string, string>>({});
  const [openRewriteFor, setOpenRewriteFor] = useState<string | null>(null);
  const [busyCandId, setBusyCandId] = useState<string | null>(null);
  const [confirmDiscard, setConfirmDiscard] = useState<{
    candidateId: string;
    replaceSlot: boolean;
    preview: string;
  } | null>(null);

  const {
    data: accounts = [],
    isLoading: loadingAccounts,
    refetch: refetchAccounts,
  } = useQuery({
    queryKey: ["autopilot-accounts"],
    queryFn: () => fetchAutopilotAccounts(),
    staleTime: 20_000,
  });

  const activeAccount: AutopilotAccountItem | null = useMemo(() => {
    if (!accounts.length) return null;
    return accounts.find((a) => a.id === selectedAccountId) || accounts[0];
  }, [accounts, selectedAccountId]);

  const {
    data: queueData,
    isLoading: loadingQueue,
    isFetching: fetchingQueue,
    refetch: refetchQueue,
  } = useQuery({
    queryKey: ["autopilot-queue", selectedAccountId || "ALL"],
    queryFn: () =>
      fetchAutopilotQueue({
        account_id: selectedAccountId || undefined,
        days: 14,
        include_history: true,
      }),
    staleTime: 10_000,
  });

  const {
    data: hotTopics = [],
    isLoading: loadingHot,
    refetch: refetchHot,
  } = useQuery({
    queryKey: ["hot-topics", hotMarket, showBlockedTopics],
    queryFn: () =>
      fetchHotTopics({
        market: hotMarket,
        include_blocked: showBlockedTopics,
        limit: 24,
      }),
    staleTime: 30_000,
  });

  const { data: hotSources } = useQuery({
    queryKey: ["hot-topic-sources"],
    queryFn: () => fetchHotTopicSources(),
    staleTime: 60_000,
  });

  const activeSourcesSummary = useMemo(() => {
    if (!hotSources) return "Google Trends RSS + Wikimedia 热门词条 + 人工录入";
    const parts: string[] = [];
    if (hotSources.google_trends_enabled) parts.push("Google Trends RSS");
    if (hotSources.wikimedia_enabled) parts.push("Wikimedia");
    const customEnabled = (hotSources.custom_rss_feeds || []).filter((f) => f.enabled);
    if (customEnabled.length > 0) parts.push(`${customEnabled.length} 个自定义 RSS`);
    parts.push("人工/OCR 录入");
    return parts.join(" + ");
  }, [hotSources]);

  const filteredItems = useMemo(() => {
    const items = queueData?.items || [];
    if (statusFilter === "ALL") return items;
    return items.filter((i) => i.status === statusFilter);
  }, [queueData, statusFilter]);

  const invalidateAll = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["autopilot-queue"] }),
      queryClient.invalidateQueries({ queryKey: ["autopilot-accounts"] }),
    ]);
  };

  // --- Handlers ---
  const handleSaveAccountConfig = async (acc: AutopilotAccountItem) => {
    setSavingAccId(acc.id);
    try {
      const mode = modeDrafts[acc.id] ?? acc.autopilot_mode;
      const allowHot = allowHotDrafts[acc.id] ?? acc.autopilot_config?.allow_hot_topics ?? true;
      const hotReqApproval = hotApprovalDrafts[acc.id] ?? acc.autopilot_config?.hot_topic_requires_approval ?? true;
      await updateAccountAutopilot(acc.id, {
        autopilot_mode: mode,
        autopilot_config: {
          ...acc.autopilot_config,
          allow_hot_topics: allowHot,
          hot_topic_requires_approval: hotReqApproval,
        },
      });
      toast.success(`已保存 @${acc.handle.replace(/^@/, "")} 的日常贴自动驾驶配置`);
      await refetchAccounts();
    } catch (err) {
      toast.error(`保存配置失败：${errorMessage(err)}`);
    } finally {
      setSavingAccId(null);
    }
  };

  const handleGenerateNow = async (overrideHotTopic?: HotTopicItem) => {
    const targetAcc = activeAccount;
    if (!targetAcc) {
      toast.error("请先在「Threads 账号」中绑定至少一个账号");
      return;
    }
    const useHot = overrideHotTopic ?? pickedHotTopic;
    setGenerating(true);
    try {
      const item = await runAutopilotGenerate({
        account_id: targetAcc.id,
        hot_topic_id: useHot?.id,
        custom_topic: customTopic.trim() || undefined,
      });
      toast.success(
        `已为 @${targetAcc.handle.replace(/^@/, "")} 生成日常贴（${item.local_time_display || "已排入待确认队列"}）`,
      );
      setCustomTopic("");
      if (overrideHotTopic) setPickedHotTopic(null);
      await invalidateAll();
    } catch (err) {
      toast.error(`生成日常贴失败：${errorMessage(err)}`);
    } finally {
      setGenerating(false);
    }
  };

  const handleRunTick = async () => {
    setRunningTick(true);
    try {
      const res = await triggerAutopilotTick();
      toast.success(
        `自动排产巡检完成：检查 ${res.checked ?? 0} 个账号，新生成 ${res.generated ?? 0} 条，自动放行 ${res.auto_approved ?? 0} 条`,
      );
      await invalidateAll();
    } catch (err) {
      toast.error(`执行排产失败：${errorMessage(err)}`);
    } finally {
      setRunningTick(false);
    }
  };

  const handleRefreshHotTopics = async () => {
    setRefreshingHot(true);
    try {
      const res = await refreshHotTopics(hotMarket);
      const srcText = (res.sources_used || []).length ? `，来源：${res.sources_used.join("、")}` : "";
      toast.success(
        `热点刷新完成（${res.market}）：新增 ${res.added_active ?? res.inserted ?? 0} 条可用，拦截 ${
          res.added_blocked ?? 0
        } 条，去重 ${res.skipped ?? 0} 条${srcText}`,
      );
      await refetchHot();
    } catch (err) {
      toast.error(`拉取热点失败：${errorMessage(err)}`);
    } finally {
      setRefreshingHot(false);
    }
  };

  const runOcrOnImageFile = async (file: File) => {
    if (!file.type.startsWith("image/")) {
      toast.error("请上传 PNG / JPG / WEBP 格式的截图");
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      toast.error("图片超过 8MB 上限，请压缩后再试");
      return;
    }
    setOcrRunning(true);
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("读取图片失败"));
        reader.readAsDataURL(file);
      });
      setOcrPreviewUrl(dataUrl);
      const res = await ocrHotTopicImage({
        image_base64: dataUrl,
        filename: file.name,
      });
      setOcrResult(res);
      if (res.suggested_title) {
        setManualHotTitle(res.suggested_title);
        setManualHotSummary(res.suggested_summary || "");
        toast.success(`OCR 识别完成（引擎：${res.engine}），已自动填充标题与背景，可微调后点击「录入热点」`);
      } else {
        toast.warning("未在图片中识别到清晰的文字内容，请换一张更清晰的截图或手动输入");
      }
    } catch (err) {
      toast.error(`图片 OCR 识别失败：${errorMessage(err)}`);
    } finally {
      setOcrRunning(false);
    }
  };

  const handlePasteImage = (e: React.ClipboardEvent<HTMLInputElement>) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    for (let i = 0; i < items.length; i++) {
      if (items[i].type.startsWith("image/")) {
        const file = items[i].getAsFile();
        if (file) {
          e.preventDefault();
          void runOcrOnImageFile(file);
          return;
        }
      }
    }
  };

  const handleAddManualHotTopic = async () => {
    if (!manualHotTitle.trim()) {
      toast.error("请输入热点标题");
      return;
    }
    setAddingHot(true);
    try {
      const created = await createManualHotTopic({
        title: manualHotTitle.trim(),
        summary: manualHotSummary.trim(),
        market: hotMarket,
      });
      setManualHotTitle("");
      setManualHotSummary("");
      setOcrPreviewUrl(null);
      setOcrResult(null);
      setShowRawOcr(false);
      if (created.safety_level === "blocked") {
        toast.warning("该热点命中敏感安全红线，已自动标记为屏蔽（不会用于自动生成）");
      } else {
        toast.success(`已录入热点「${created.title}」`);
      }
      await refetchHot();
    } catch (err) {
      toast.error(`录入热点失败：${errorMessage(err)}`);
    } finally {
      setAddingHot(false);
    }
  };

  const handleToggleHotStatus = async (topic: HotTopicItem, nextStatus: "approved" | "blocked") => {
    try {
      await updateHotTopicStatus(topic.id, nextStatus);
      toast.success(nextStatus === "blocked" ? "已屏蔽此热点" : "已将此热点标记为优先可用");
      await refetchHot();
    } catch (err) {
      toast.error(`操作失败：${errorMessage(err)}`);
    }
  };

  const getBodyValue = (item: AutopilotQueueItem): string => {
    const cid = item.candidate?.id;
    if (!cid) return "";
    return bodyDrafts[cid] !== undefined ? bodyDrafts[cid] : item.candidate?.body || "";
  };

  const handleSaveVerbatim = async (item: AutopilotQueueItem) => {
    const cand = item.candidate;
    if (!cand) return;
    const text = getBodyValue(item).trim();
    if (!text) {
      toast.error("正文不能为空");
      return;
    }
    setBusyCandId(cand.id);
    try {
      await saveCandidateDraftVerbatim(cand.id, text);
      setBodyDrafts((prev) => {
        const next = { ...prev };
        delete next[cand.id];
        return next;
      });
      toast.success("已原样保存你的修改（未被 AI 改写），并完成一致性复检");
      await invalidateAll();
    } catch (err) {
      toast.error(`保存失败：${errorMessage(err)}`);
    } finally {
      setBusyCandId(null);
    }
  };

  const handleConfirm = async (item: AutopilotQueueItem) => {
    const cand = item.candidate;
    if (!cand) return;
    const edited = bodyDrafts[cand.id];
    setBusyCandId(cand.id);
    try {
      await confirmDailyCandidate(cand.id, {
        body: edited !== undefined ? edited.trim() : undefined,
        accept_setting_changes: Boolean(acceptSettingDrafts[cand.id]),
      });
      setBodyDrafts((prev) => {
        const next = { ...prev };
        delete next[cand.id];
        return next;
      });
      toast.success("已确认排期，将在预定时间自动发布");
      await invalidateAll();
    } catch (err) {
      toast.error(`确认失败：${errorMessage(err)}`);
    } finally {
      setBusyCandId(null);
    }
  };

  const handlePublishNow = async (item: AutopilotQueueItem) => {
    const cand = item.candidate;
    if (!cand) return;
    setBusyCandId(cand.id);
    try {
      // If still awaiting approval or has unsaved edits, confirm/save first
      const edited = bodyDrafts[cand.id];
      if (item.status === "AWAITING_APPROVAL" || edited !== undefined) {
        await confirmDailyCandidate(cand.id, {
          body: edited !== undefined ? edited.trim() : undefined,
          accept_setting_changes: Boolean(acceptSettingDrafts[cand.id]),
        });
      }
      const res = await executePublishTask(item.task_id);
      setBodyDrafts((prev) => {
        const next = { ...prev };
        delete next[cand.id];
        return next;
      });
      toast.success(
        res.status === "PUBLISHED"
          ? "日常贴已发布（已自动沉淀到人设事实账本与记忆库）"
          : `发布任务已执行，当前状态：${res.status}`,
      );
      await invalidateAll();
    } catch (err) {
      toast.error(`立即发布失败：${errorMessage(err)}`);
    } finally {
      setBusyCandId(null);
    }
  };

  const handleSwapBackup = async (item: AutopilotQueueItem) => {
    const cand = item.candidate;
    if (!cand) return;
    setBusyCandId(cand.id);
    try {
      await swapDailyCandidateBackup(cand.id);
      setBodyDrafts((prev) => {
        const next = { ...prev };
        delete next[cand.id];
        return next;
      });
      toast.success("已一键切换至同时段备稿");
      await invalidateAll();
    } catch (err) {
      toast.error(`换备稿失败：${errorMessage(err)}`);
    } finally {
      setBusyCandId(null);
    }
  };

  const handleRewriteTopic = async (item: AutopilotQueueItem) => {
    const cand = item.candidate;
    if (!cand) return;
    setBusyCandId(cand.id);
    try {
      await rewriteDailyCandidateTopic(cand.id, {
        custom_topic: (rewriteInputs[cand.id] || "").trim() || undefined,
      });
      setOpenRewriteFor(null);
      setRewriteInputs((prev) => ({ ...prev, [cand.id]: "" }));
      toast.success("已换话题重新生成本时段日常贴");
      await invalidateAll();
    } catch (err) {
      toast.error(`换话题重写失败：${errorMessage(err)}`);
    } finally {
      setBusyCandId(null);
    }
  };

  const handleConfirmDiscard = async () => {
    if (!confirmDiscard) return;
    setBusyCandId(confirmDiscard.candidateId);
    try {
      const res = await discardDailyCandidate(confirmDiscard.candidateId, {
        reason: confirmDiscard.replaceSlot ? "人工删除并补写新稿" : "人工删除草稿",
        replace_slot: confirmDiscard.replaceSlot,
      });
      setConfirmDiscard(null);
      toast.success(res.replaced ? "已删除原稿并补生成一条新日常贴" : "已删除该条日常贴草稿");
      await invalidateAll();
    } catch (err) {
      toast.error(`删除失败：${errorMessage(err)}`);
    } finally {
      setBusyCandId(null);
    }
  };

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-border bg-card p-5 shadow-xs">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
              <Sparkles className="h-5 w-5 text-primary" aria-hidden="true" />
              {t("AI 日常贴自动发布", "Daily-Life Autopilot")}
            </h1>
            <Badge tone="info">{t("独立功能模块 · 零 PR 植入", "Standalone Module · Zero PR")}</Badge>
          </div>
          <p className="text-sm text-muted-foreground">
            {t(
              "按人设生活设定 + 事实账本 + 今日热点自动构思并排期有活人感的日常分享（与现有约会/PR 创作流程完全独立）；每条均支持人工修改、原样保存、换备稿、删除与立即发布。",
              "Standalone daily-life generator powered by persona Life Bible, Fact Ledger & Hot Topics. Always supports verbatim edits, swap, discard, and instant publish.",
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link href="/personas">
              <BookOpen className="h-4 w-4" aria-hidden="true" />
              {t("管理人设生活设定", "Life Bible & Facts")}
            </Link>
          </Button>
          <Button variant="outline" size="sm" onClick={() => void handleRunTick()} disabled={runningTick}>
            {runningTick ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
            {t("执行自动排产巡检", "Run Autopilot Tick")}
          </Button>
          <Button variant="outline" size="sm" onClick={() => void refetchQueue()} disabled={fetchingQueue}>
            <RefreshCw className={`h-4 w-4 ${fetchingQueue ? "animate-spin" : ""}`} aria-hidden="true" />
            {t("刷新队列", "Refresh")}
          </Button>
        </div>
      </div>

      {/* KPI Summary Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-border bg-card px-4 py-3">
          <div className="text-xs text-muted-foreground">待人工确认</div>
          <div className="mt-1 text-2xl font-bold text-amber-600">{queueData?.awaiting_count ?? 0}</div>
        </div>
        <div className="rounded-lg border border-border bg-card px-4 py-3">
          <div className="text-xs text-muted-foreground">已排期等待发布</div>
          <div className="mt-1 text-2xl font-bold text-primary">{queueData?.scheduled_count ?? 0}</div>
        </div>
        <div className="rounded-lg border border-border bg-card px-4 py-3">
          <div className="text-xs text-muted-foreground">近期已发布</div>
          <div className="mt-1 text-2xl font-bold text-emerald-600">{queueData?.published_count ?? 0}</div>
        </div>
        <div className="rounded-lg border border-border bg-card px-4 py-3">
          <div className="text-xs text-muted-foreground">今日可用热点</div>
          <div className="mt-1 text-2xl font-bold text-foreground">
            {hotTopics.filter((h) => h.status !== "blocked").length}
          </div>
        </div>
      </div>

      {/* Hot Topics Radar */}
      <section className="rounded-xl border border-border bg-card shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-3.5">
          <div className="flex flex-wrap items-center gap-2">
            <Flame className="h-4 w-4 text-orange-500" aria-hidden="true" />
            <h2 className="text-sm font-bold text-foreground">今日热点速览</h2>
            <span className="text-xs text-muted-foreground">
              当前源：{activeSourcesSummary}（已自动拦截灾害/政治敏感词）
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={hotMarket}
              onChange={(e) => setHotMarket(e.target.value)}
              className="h-8 rounded-md border border-border bg-background px-2 text-xs"
            >
              <option value="US">美国 (US)</option>
              <option value="CA">加拿大 (CA)</option>
              <option value="GB">英国 (GB)</option>
              <option value="AU">澳大利亚 (AU)</option>
              <option value="SG">新加坡 (SG)</option>
            </select>
            <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <input
                type="checkbox"
                checked={showBlockedTopics}
                onChange={(e) => setShowBlockedTopics(e.target.checked)}
              />
              显示已屏蔽
            </label>
            <Button variant="outline" size="sm" onClick={() => setSourcesDialogOpen(true)}>
              <Settings2 className="h-3.5 w-3.5" />
              热点源配置
            </Button>
            <Button variant="outline" size="sm" onClick={() => void handleRefreshHotTopics()} disabled={refreshingHot}>
              <RefreshCw className={`h-3.5 w-3.5 ${refreshingHot ? "animate-spin" : ""}`} />
              拉取最新热点
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setRadarOpen((v) => !v)}>
              {radarOpen ? "收起" : "展开"}
            </Button>
          </div>
        </div>

        {radarOpen && (
          <div className="space-y-3 p-4">
            {/* Manual Hot Topic Input + Image OCR Upload */}
            <div className="space-y-2.5 rounded-lg bg-muted/40 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <input
                  value={manualHotTitle}
                  onChange={(e) => setManualHotTitle(e.target.value)}
                  onPaste={handlePasteImage}
                  placeholder="手动录入热点标题，或直接 Ctrl+V 粘贴热点截图自动 OCR 识别…"
                  className="h-8 min-w-[240px] flex-1 rounded-md border border-border bg-card px-3 text-xs"
                />
                <input
                  value={manualHotSummary}
                  onChange={(e) => setManualHotSummary(e.target.value)}
                  onPaste={handlePasteImage}
                  placeholder="补充一句背景（选填，OCR 识别后会自动填入）"
                  className="h-8 min-w-[180px] flex-1 rounded-md border border-border bg-card px-3 text-xs"
                />
                <input
                  ref={ocrFileInputRef}
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) void runOcrOnImageFile(file);
                    e.target.value = "";
                  }}
                />
                <Button
                  size="sm"
                  variant="outline"
                  disabled={ocrRunning}
                  onClick={() => ocrFileInputRef.current?.click()}
                  title="上传热搜榜、新闻或社媒截图，自动 OCR 提取标题与摘要"
                >
                  {ocrRunning ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ImagePlus className="h-3.5 w-3.5" />}
                  {ocrRunning ? "OCR 识别中…" : "上传图片 OCR"}
                </Button>
                <Button size="sm" onClick={() => void handleAddManualHotTopic()} disabled={addingHot || ocrRunning}>
                  <Plus className="h-3.5 w-3.5" />
                  录入热点
                </Button>
              </div>

              {/* OCR Preview Strip */}
              {(ocrPreviewUrl || ocrResult) && (
                <div className="flex flex-wrap items-start justify-between gap-3 rounded-md border border-primary/25 bg-card p-2.5 text-xs">
                  <div className="flex items-start gap-3 min-w-0 flex-1">
                    {ocrPreviewUrl && (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={ocrPreviewUrl}
                        alt="OCR 截图预览"
                        className="h-14 w-14 shrink-0 rounded border border-border object-cover"
                      />
                    )}
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <ScanText className="h-3.5 w-3.5 text-primary" />
                        <span className="font-semibold text-foreground">
                          {ocrRunning ? "正在识别截图文字…" : "OCR 识别结果已填入上方输入框"}
                        </span>
                        {ocrResult && (
                          <>
                            <Badge tone="info">
                              {ocrResult.engine === "windows_winrt_ocr"
                                ? "Windows 本地 OCR"
                                : ocrResult.engine === "vision_llm"
                                  ? "Vision AI"
                                  : ocrResult.engine}
                            </Badge>
                            <Badge
                              tone={
                                ocrResult.safety_level === "blocked"
                                  ? "danger"
                                  : ocrResult.safety_level === "caution"
                                    ? "warning"
                                    : "success"
                              }
                            >
                              {ocrResult.safety_level === "blocked"
                                ? "命中敏感红线"
                                : ocrResult.safety_level === "caution"
                                  ? "谨慎话题"
                                  : "安全可用"}
                            </Badge>
                          </>
                        )}
                      </div>
                      {ocrResult?.raw_text && (
                        <div>
                          <button
                            type="button"
                            onClick={() => setShowRawOcr((v) => !v)}
                            className="text-[11px] text-primary hover:underline"
                          >
                            {showRawOcr ? "收起完整 OCR 原文" : `查看完整 OCR 原文（共 ${ocrResult.lines.length} 行）`}
                          </button>
                          {showRawOcr && (
                            <pre className="mt-1 max-h-28 overflow-y-auto whitespace-pre-wrap rounded bg-muted/60 p-2 font-mono text-[11px] text-foreground">
                              {ocrResult.raw_text}
                            </pre>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-label="清除 OCR 预览"
                    onClick={() => {
                      setOcrPreviewUrl(null);
                      setOcrResult(null);
                      setShowRawOcr(false);
                    }}
                    className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}
            </div>

            {loadingHot ? (
              <div className="h-16 animate-pulse rounded-md bg-muted" />
            ) : hotTopics.length === 0 ? (
              <div className="rounded-md border border-dashed border-border p-4 text-center text-xs text-muted-foreground">
                当前市场暂无热点缓存，点击右上角「拉取最新热点」或手动录入一条热点。
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2 xl:grid-cols-3">
                {hotTopics.slice(0, 9).map((topic) => {
                  const isBlocked = topic.status === "blocked" || topic.safety_level === "blocked";
                  const isPicked = pickedHotTopic?.id === topic.id;
                  return (
                    <div
                      key={topic.id}
                      className={`flex flex-col justify-between gap-2 rounded-lg border p-3 text-xs transition ${
                        isBlocked
                          ? "border-rose-200 bg-rose-50/40 opacity-75"
                          : isPicked
                            ? "border-primary bg-primary/5 ring-1 ring-primary/30"
                            : "border-border bg-card hover:border-primary/40"
                      }`}
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge tone={isBlocked ? "danger" : topic.status === "approved" ? "success" : "default"}>
                            {HOT_SOURCE_LABEL[topic.source] ?? topic.source}
                          </Badge>
                          <span className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground">
                            {topic.category}
                          </span>
                          {isBlocked && <Badge tone="danger">已屏蔽</Badge>}
                        </div>
                        <div className="font-semibold text-foreground line-clamp-1" title={topic.title}>
                          {topic.title}
                        </div>
                        {topic.summary && <p className="line-clamp-2 text-muted-foreground">{topic.summary}</p>}
                      </div>

                      <div className="flex items-center justify-between gap-1.5 border-t border-border/60 pt-2">
                        {!isBlocked ? (
                          <>
                            <Button
                              size="sm"
                              variant={isPicked ? "default" : "outline"}
                              className="h-7 px-2 text-[11px]"
                              disabled={generating || !activeAccount}
                              onClick={() => void handleGenerateNow(topic)}
                            >
                              <Wand2 className="h-3 w-3" />
                              结合此热点生成
                            </Button>
                            <div className="flex items-center gap-1">
                              {topic.status !== "approved" && (
                                <button
                                  type="button"
                                  onClick={() => void handleToggleHotStatus(topic, "approved")}
                                  className="rounded px-1.5 py-0.5 text-[11px] text-emerald-700 hover:bg-emerald-50"
                                >
                                  置顶
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => void handleToggleHotStatus(topic, "blocked")}
                                className="rounded px-1.5 py-0.5 text-[11px] text-rose-600 hover:bg-rose-50"
                              >
                                屏蔽
                              </button>
                            </div>
                          </>
                        ) : (
                          <span className="text-[11px] text-rose-700">命中红线，已禁止用于自动发帖</span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </section>

      {/* Main 2-Column Layout */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Left: Accounts & Quick Generator */}
        <aside className="space-y-4 lg:col-span-4">
          {/* Quick Generate Card */}
          <div className="rounded-xl border border-primary/25 bg-card p-4 shadow-xs space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-1.5 text-sm font-bold text-foreground">
                <Wand2 className="h-4 w-4 text-primary" />
                立即生成一条日常贴
              </h2>
              {activeAccount && (
                <Badge tone="info">@{activeAccount.handle.replace(/^@/, "")}</Badge>
              )}
            </div>
            <p className="text-xs text-muted-foreground">
              不填话题时，AI 会自动从该人设的生活支柱与近期未重复角度挑一个自然日常小事来写，同时附上 1 条备稿。
            </p>
            <input
              value={customTopic}
              onChange={(e) => setCustomTopic(e.target.value)}
              placeholder="可选：指定一个日常小话题（如：下雨天喝冰美式、周末整理书桌）"
              className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
            />
            <Button
              className="w-full"
              size="sm"
              disabled={generating || !activeAccount}
              onClick={() => void handleGenerateNow()}
            >
              {generating ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  AI 正在按人设构思日常贴（主稿 + 备稿）…
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" />
                  为 {activeAccount ? `@${activeAccount.handle.replace(/^@/, "")}` : "当前账号"} 生成日常贴
                </>
              )}
            </Button>
          </div>

          {/* Account List & Autopilot Config */}
          <div className="rounded-xl border border-border bg-card p-4 shadow-xs space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-foreground">账号自动驾驶策略</h2>
              <button
                type="button"
                onClick={() => setSelectedAccountId("")}
                className={`text-xs ${
                  selectedAccountId === "" ? "font-semibold text-primary" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                查看全部账号
              </button>
            </div>

            {loadingAccounts ? (
              <div className="space-y-2">
                {[1, 2].map((n) => (
                  <div key={n} className="h-24 animate-pulse rounded-lg bg-muted" />
                ))}
              </div>
            ) : accounts.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border p-4 text-center text-xs text-muted-foreground">
                暂无 Threads 账号，请先前往{" "}
                <Link href="/settings/accounts" className="text-primary underline">
                  账号管理
                </Link>{" "}
                添加账号。
              </div>
            ) : (
              <div className="space-y-3">
                {accounts.map((acc) => {
                  const isSelected = activeAccount?.id === acc.id && selectedAccountId === acc.id;
                  const modeVal = modeDrafts[acc.id] ?? acc.autopilot_mode;
                  const allowHotVal = allowHotDrafts[acc.id] ?? acc.autopilot_config?.allow_hot_topics ?? true;
                  const hotReqVal =
                    hotApprovalDrafts[acc.id] ?? acc.autopilot_config?.hot_topic_requires_approval ?? true;

                  return (
                    <div
                      key={acc.id}
                      className={`rounded-lg border p-3.5 text-xs space-y-2.5 transition ${
                        isSelected ? "border-primary bg-primary/5" : "border-border bg-background/50"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => setSelectedAccountId(acc.id)}
                          className="text-left min-w-0"
                        >
                          <div className="font-bold text-foreground truncate">
                            @{acc.handle.replace(/^@/, "")}
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            {acc.timezone} · 人设：{acc.persona_name || "未绑定"}
                          </div>
                        </button>
                        <Badge tone={acc.has_life_bible ? "success" : "warning"}>
                          {acc.has_life_bible ? "已配生活设定" : "待补生活设定"}
                        </Badge>
                      </div>

                      <div className="space-y-1.5">
                        <label className="block text-[11px] font-semibold text-muted-foreground">
                          自动发布模式
                        </label>
                        <select
                          value={modeVal}
                          onChange={(e) =>
                            setModeDrafts((prev) => ({ ...prev, [acc.id]: e.target.value as AutopilotMode }))
                          }
                          className="h-8 w-full rounded-md border border-border bg-card px-2 text-xs"
                        >
                          {MODE_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                        <p className="text-[11px] text-muted-foreground">
                          {MODE_OPTIONS.find((o) => o.value === modeVal)?.desc}
                        </p>
                      </div>

                      <div className="flex flex-wrap gap-3 pt-0.5 text-[11px]">
                        <label className="flex items-center gap-1.5">
                          <input
                            type="checkbox"
                            checked={allowHotVal}
                            onChange={(e) =>
                              setAllowHotDrafts((prev) => ({ ...prev, [acc.id]: e.target.checked }))
                            }
                          />
                          自动结合热点
                        </label>
                        <label className="flex items-center gap-1.5">
                          <input
                            type="checkbox"
                            checked={hotReqVal}
                            onChange={(e) =>
                              setHotApprovalDrafts((prev) => ({ ...prev, [acc.id]: e.target.checked }))
                            }
                          />
                          热点贴需人工确认
                        </label>
                      </div>

                      <div className="flex items-center justify-between pt-1">
                        <Link
                          href="/personas"
                          className="text-[11px] text-primary hover:underline"
                        >
                          编辑生活设定 →
                        </Link>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 px-2.5 text-[11px]"
                          disabled={savingAccId === acc.id}
                          onClick={() => void handleSaveAccountConfig(acc)}
                        >
                          {savingAccId === acc.id ? "保存中…" : "保存策略"}
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </aside>

        {/* Right: Daily-Life Queue & Human Rescue Workbench */}
        <section className="space-y-4 lg:col-span-8">
          {/* Filter Tabs */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-card px-4 py-2.5">
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  { key: "ALL", label: `全部 (${queueData?.total ?? 0})` },
                  { key: "AWAITING_APPROVAL", label: `待人工确认 (${queueData?.awaiting_count ?? 0})` },
                  { key: "SCHEDULED", label: `已排期 (${queueData?.scheduled_count ?? 0})` },
                  { key: "PUBLISHED", label: `已发布 (${queueData?.published_count ?? 0})` },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setStatusFilter(tab.key)}
                  className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                    statusFilter === tab.key
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
            <span className="text-xs text-muted-foreground">
              人工修改点击「原样保存」绝不会被 AI 改写
            </span>
          </div>

          {/* Queue Cards */}
          {loadingQueue ? (
            <div className="space-y-3">
              {[1, 2].map((n) => (
                <div key={n} className="h-56 animate-pulse rounded-xl border border-border bg-card" />
              ))}
            </div>
          ) : filteredItems.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border bg-card p-10 text-center space-y-2">
              <Sparkles className="mx-auto h-7 w-7 text-muted-foreground/60" />
              <div className="text-sm font-semibold text-foreground">当前筛选下暂无日常贴</div>
              <p className="text-xs text-muted-foreground">
                点击左侧「立即生成一条日常贴」，或点击上方「今日热点速览」中的任意热点一键生成。
              </p>
            </div>
          ) : (
            <div className="space-y-4">
              {filteredItems.map((item) => {
                const cand = item.candidate;
                if (!cand) return null;
                const statusMeta = getStatusMeta(PUBLISH_STATUS, item.status);
                const riskMeta = riskBadgeProps(cand.risk_level);
                const isEditable = item.status !== "PUBLISHED" && item.status !== "SKIPPED";
                const currentBody = getBodyValue(item);
                const isDirty = bodyDrafts[cand.id] !== undefined && bodyDrafts[cand.id] !== cand.body;
                const isBusy = busyCandId === cand.id;
                const qcChecks = (cand.gate_report?.checks || []).filter((c) => !c.passed).map((c) => ({
                  rule_id: c.rule_id,
                  severity: "BLOCK" as const,
                  message: c.message,
                }));
                const consChecks = (cand.gate_report?.consistency?.checks || [])
                  .filter((c) => !c.passed || c.severity === "high" || c.severity === "medium")
                  .map((c) => ({
                    rule_id: c.rule_id,
                    severity: c.severity === "high" ? ("BLOCK" as const) : ("WARN" as const),
                    message: c.message,
                  }));
                const issues = [...qcChecks, ...consChecks];
                const hasSettingChangeWarn = issues.some((i) => i.rule_id === "CONS-3");
                const hasBlockIssue = issues.some((i) => i.severity === "BLOCK");

                return (
                  <article
                    key={item.task_id}
                    className="rounded-xl border border-border bg-card p-5 shadow-xs space-y-4"
                  >
                    {/* Card Top Metadata */}
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold text-sm text-foreground">
                            @{item.account_handle.replace(/^@/, "")}
                          </span>
                          <span className="text-xs text-muted-foreground">· {item.persona_name || "默认人设"}</span>
                          <Badge tone={statusMeta.tone}>{statusMeta.label}</Badge>
                          <Badge tone={riskMeta.tone}>{riskMeta.label}</Badge>
                          <Badge tone="default">
                            {TOPIC_SOURCE_LABEL[cand.topic_source || "life_pillar"] ?? cand.topic_source}
                          </Badge>
                          {cand.human_edited && <Badge tone="info">人工已精修</Badge>}
                        </div>
                        <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                          <span className="inline-flex items-center gap-1">
                            <CalendarClock className="h-3.5 w-3.5" />
                            排期时间：{item.local_time_display || "未设置"}
                          </span>
                          {cand.topic_label && (
                            <span className="truncate max-w-md">主题：{cand.topic_label}</span>
                          )}
                          {cand.ai_flavor_score !== null && (
                            <span>AI 味评分：{cand.ai_flavor_score}/100</span>
                          )}
                        </div>
                      </div>

                      {item.threads_post_id && (
                        <span className="rounded bg-emerald-50 px-2 py-1 font-mono text-[11px] text-emerald-700">
                          Post ID: {item.threads_post_id}
                        </span>
                      )}
                    </div>

                    {/* Editable Body Area */}
                    <div className="space-y-1.5">
                      <textarea
                        rows={4}
                        disabled={!isEditable || isBusy}
                        value={currentBody}
                        onChange={(e) =>
                          setBodyDrafts((prev) => ({
                            ...prev,
                            [cand.id]: e.target.value,
                          }))
                        }
                        className="w-full rounded-lg border border-border bg-background p-3.5 text-sm leading-relaxed text-foreground focus:border-primary focus:outline-none disabled:bg-muted/40"
                      />
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
                        <span>
                          {isDirty ? (
                            <strong className="text-amber-600">有未保存的人工修改</strong>
                          ) : (
                            "可直接修改文字；点击「原样保存」将逐字保留你的内容，绝不被 AI 改写"
                          )}
                        </span>
                        <span className={currentBody.length > 500 ? "font-bold text-rose-600" : ""}>
                          {currentBody.length} / 500 字符
                        </span>
                      </div>
                    </div>

                    {/* Consistency & Safety Check Report */}
                    {issues.length > 0 ? (
                      <div
                        className={`rounded-lg border p-3 text-xs space-y-1.5 ${
                          hasBlockIssue
                            ? "border-rose-200 bg-rose-50/70 text-rose-900"
                            : "border-amber-200 bg-amber-50/70 text-amber-900"
                        }`}
                      >
                        <div className="flex items-center gap-1.5 font-semibold">
                          {hasBlockIssue ? (
                            <ShieldAlert className="h-4 w-4 text-rose-600" />
                          ) : (
                            <AlertTriangle className="h-4 w-4 text-amber-600" />
                          )}
                          人设一致性与安全质检提示（{issues.length} 项）
                        </div>
                        <ul className="space-y-1 pl-5 list-disc">
                          {issues.map((iss, idx) => (
                            <li key={`${iss.rule_id}-${idx}`}>
                              <span className="font-mono font-semibold">[{iss.rule_id}]</span> {iss.message}
                            </li>
                          ))}
                        </ul>
                        {hasSettingChangeWarn && isEditable && (
                          <label className="mt-1.5 flex items-center gap-1.5 font-medium">
                            <input
                              type="checkbox"
                              checked={Boolean(acceptSettingDrafts[cand.id])}
                              onChange={(e) =>
                                setAcceptSettingDrafts((prev) => ({ ...prev, [cand.id]: e.target.checked }))
                              }
                            />
                            我确认接受此条「长期设定变化」，放行后自动写入人设事实账本
                          </label>
                        )}
                      </div>
                    ) : (
                      <div className="flex items-center gap-1.5 rounded-lg border border-emerald-200/70 bg-emerald-50/50 px-3 py-2 text-xs text-emerald-800">
                        <ShieldCheck className="h-4 w-4 text-emerald-600" />
                        已通过人设硬设定（CONS-1）、历史记忆（CONS-2）、时间/天气（CONS-4）、零品牌植入（BRAND-0）及防重复检查
                      </div>
                    )}

                    {/* Introduced facts preview */}
                    {cand.introduced_facts && cand.introduced_facts.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
                        <span>发布后将自动记入事实账本：</span>
                        {cand.introduced_facts.map((f, i) => (
                          <span key={i} className="rounded bg-muted px-2 py-0.5 text-foreground">
                            {f.statement}
                          </span>
                        ))}
                      </div>
                    )}

                    {/* Backup Preview if available */}
                    {item.backups.length > 0 && isEditable && (
                      <div className="rounded-lg border border-dashed border-border bg-muted/30 px-3 py-2 text-xs text-muted-foreground">
                        <span className="font-semibold text-foreground">同时段备稿预览：</span>
                        <span className="ml-1">{item.backups[0].body}</span>
                      </div>
                    )}

                    {/* Inline Rewrite Topic Input */}
                    {openRewriteFor === cand.id && isEditable && (
                      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-muted/30 p-2.5">
                        <input
                          value={rewriteInputs[cand.id] || ""}
                          onChange={(e) =>
                            setRewriteInputs((prev) => ({ ...prev, [cand.id]: e.target.value }))
                          }
                          placeholder="输入想换的新日常话题（留空则由 AI 自动换一个生活支柱重写）"
                          className="h-8 flex-1 rounded-md border border-border bg-card px-3 text-xs"
                        />
                        <Button size="sm" onClick={() => void handleRewriteTopic(item)} disabled={isBusy}>
                          确认重写
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => setOpenRewriteFor(null)}>
                          取消
                        </Button>
                      </div>
                    )}

                    {/* Action Bar — Human Rescue Controls */}
                    {isEditable && (
                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={isBusy}
                            onClick={() => void handleSaveVerbatim(item)}
                          >
                            <Save className="h-3.5 w-3.5" />
                            原样保存
                          </Button>

                          {item.status === "AWAITING_APPROVAL" && (
                            <Button
                              size="sm"
                              disabled={isBusy || hasBlockIssue}
                              onClick={() => void handleConfirm(item)}
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" />
                              保存并确认排期
                            </Button>
                          )}

                          <Button
                            size="sm"
                            variant={item.status === "SCHEDULED" ? "default" : "outline"}
                            disabled={isBusy || hasBlockIssue}
                            onClick={() => void handlePublishNow(item)}
                          >
                            <Send className="h-3.5 w-3.5" />
                            立即发布
                          </Button>
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          {item.backups.length > 0 && (
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={isBusy}
                              onClick={() => void handleSwapBackup(item)}
                            >
                              <ArrowRightLeft className="h-3.5 w-3.5" />
                              换备稿
                            </Button>
                          )}

                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={isBusy}
                            onClick={() => setOpenRewriteFor(openRewriteFor === cand.id ? null : cand.id)}
                          >
                            <Wand2 className="h-3.5 w-3.5" />
                            换话题重写
                          </Button>

                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={isBusy}
                            className="text-rose-600 hover:bg-rose-50 hover:text-rose-700"
                            onClick={() =>
                              setConfirmDiscard({
                                candidateId: cand.id,
                                replaceSlot: false,
                                preview: currentBody.slice(0, 80),
                              })
                            }
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                            删除
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={isBusy}
                            className="text-amber-700 hover:bg-amber-50"
                            onClick={() =>
                              setConfirmDiscard({
                                candidateId: cand.id,
                                replaceSlot: true,
                                preview: currentBody.slice(0, 80),
                              })
                            }
                          >
                            删并补写
                          </Button>
                        </div>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </div>

      {/* Hot Topic Sources Config Dialog */}
      <HotTopicSourcesDialog
        open={sourcesDialogOpen}
        onOpenChange={setSourcesDialogOpen}
        currentMarket={hotMarket}
        onRefreshed={() => void refetchHot()}
      />

      {/* Discard Confirm Dialog */}
      <ConfirmDialog
        open={Boolean(confirmDiscard)}
        onOpenChange={(open) => {
          if (!open) setConfirmDiscard(null);
        }}
        title={confirmDiscard?.replaceSlot ? "删除此条并补写一条新日常贴？" : "确认删除此条日常贴草稿？"}
        description={
          confirmDiscard?.replaceSlot
            ? `原草稿「${confirmDiscard.preview}…」将被丢弃，系统会立刻为同一时段生成一条新话题日常贴。`
            : `草稿「${confirmDiscard?.preview ?? ""}…」将被标记为已删除，并取消其对应待发排期，不会发布到 Threads。`
        }
        confirmLabel={confirmDiscard?.replaceSlot ? "删除并补写" : "确认删除"}
        tone="danger"
        onConfirm={() => void handleConfirmDiscard()}
      />
    </main>
  );
}
