"use client";

import * as React from "react";
import Link from "next/link";
import {
  BookOpen,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Cpu,
  GitCompare,
  HelpCircle,
  IdCard,
  Layers,
  Loader2,
  MessageSquare,
  RefreshCw,
  Send,
  ShieldAlert,
  Sparkles,
  Wand2,
} from "lucide-react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { VersionDiffViewer } from "@/components/biz/DiffViewer";
import { useRuntimeMode } from "@/components/biz/EnvModeBadge";
import { ScoreMeter } from "@/components/biz/ScoreMeter";
import { StatusBadge } from "@/components/biz/StatusBadge";
import { ThreadsPostPreview } from "@/components/biz/ThreadsPostPreview";
import { Button } from "@/components/ui/button";
import { TermHint } from "@/components/ui/tooltip";
import {
  API_BASE,
  AccountItem,
  AsyncGenerationJob,
  BrandItem,
  GenerationExecuteResponse,
  GenerationPlan,
  LlmGatewayConfig,
  PersonaItem,
  approveCandidate,
  createGenerationPlan,
  enqueueGenerationJob,
  executePublishTask,
  fetchAccounts,
  fetchBrands,
  fetchGenerationJob,
  fetchGenerationJobs,
  fetchLlmGatewayConfig,
  fetchPersonas,
  recommendPublishSlot,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";
import { CANDIDATE_STATUS, POST_TYPE_META } from "@/lib/dictionaries/status";
import { TERMS } from "@/lib/dictionaries/terms";
import { cn } from "@/lib/utils";

type GenreKey = "short-story" | "chat-log" | "profile-card" | "ask";

const GENRE_CARDS: Array<{
  key: GenreKey;
  label: string;
  desc: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { key: "short-story", label: "短故事", desc: "第一人称约会经历与反差细节", icon: BookOpen },
  { key: "chat-log", label: "聊天截图", desc: "短文配拟真聊天记录截图", icon: MessageSquare },
  { key: "profile-card", label: "资料卡截图", desc: "配个人资料卡视觉资产", icon: IdCard },
  { key: "ask", label: "互动提问", desc: "低门槛提问激发评论区共鸣", icon: HelpCircle },
];

const TOPIC_SUGGESTIONS = [
  "第一次见面对方记得我随口提过的小众书店",
  "周末练完泰拳去吃夜宵偶遇有趣的人",
  "约会全程手机反扣桌面不刷消息的细节",
  "刚重新开始认真约会，发现审美变了",
];

const FIT_POINT_SUGGESTIONS = ["muay thai", "vinyl collecting", "late-night ramen spots", "bouldering"];

const GENERATION_STAGES = [
  "检索高匹配参考案例",
  "按人设语气撰写初稿",
  "真人化润色与去 AI 味",
  "执行发布前四层自动质检",
  "确定性渲染帖子配图",
];

const STAGE_TO_INDEX: Record<string, number> = {
  queued: 0,
  retrieving: 0,
  drafting: 1,
  humanizing: 2,
  gating: 3,
  rendering: 4,
  done: 4,
};

function makeIdempotencyKey(prefix: string): string {
  const rand =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
  return `${prefix}-${rand}`;
}

async function waitForAsyncJob(
  jobId: string,
  onProgress: (snap: { status: string; stage: string; progress: number }) => void,
): Promise<AsyncGenerationJob> {
  // Prefer SSE live stage updates; fall back to polling if SSE closes early or fails.
  const terminal = new Set(["SUCCEEDED", "FAILED", "CANCELED"]);
  if (typeof window !== "undefined" && typeof EventSource !== "undefined") {
    await new Promise<void>((resolve) => {
      let settled = false;
      const finish = () => {
        if (settled) return;
        settled = true;
        es.close();
        resolve();
      };
      const es = new EventSource(
        `${API_BASE}/api/v1/generation-jobs/${encodeURIComponent(jobId)}/events?max_polls=120&poll_interval=0.25`,
        { withCredentials: true },
      );
      const timer = window.setTimeout(finish, 45_000);
      es.addEventListener("stage", (evt) => {
        try {
          const data = JSON.parse((evt as MessageEvent).data) as {
            status: string;
            stage: string;
            progress: number;
          };
          onProgress(data);
          if (terminal.has(data.status)) {
            window.clearTimeout(timer);
            finish();
          }
        } catch {
          /* ignore malformed event */
        }
      });
      es.onerror = () => {
        window.clearTimeout(timer);
        finish();
      };
    });
  }

  for (let i = 0; i < 60; i++) {
    const job = await fetchGenerationJob(jobId);
    onProgress({ status: job.status, stage: job.stage, progress: job.progress });
    if (terminal.has(job.status)) {
      return job;
    }
    await new Promise((r) => window.setTimeout(r, 500));
  }
  return fetchGenerationJob(jobId);
}

const RECENT_TOPICS_KEY = "threads_studio_recent_topics_v1";

export default function StudioPage() {
  const { t } = useLocale();
  const [brands, setBrands] = React.useState<BrandItem[]>([]);
  const [personas, setPersonas] = React.useState<PersonaItem[]>([]);
  const [accounts, setAccounts] = React.useState<AccountItem[]>([]);
  const { data: runtimeMode } = useRuntimeMode();

  // Left inputs
  const [brandId, setBrandId] = React.useState("duet-us");
  const [personaKey, setPersonaKey] = React.useState("persona-ny-maya-01");
  const [genre, setGenre] = React.useState<GenreKey>("short-story");
  const [topic, setTopic] = React.useState(TOPIC_SUGGESTIONS[0]);
  const [recentTopics, setRecentTopics] = React.useState<string[]>([]);
  const [wantPr, setWantPr] = React.useState(false);
  const [fitPoint, setFitPoint] = React.useState("muay thai");
  const [advancedOpen, setAdvancedOpen] = React.useState(false);

  // Plan & outputs
  const [plan, setPlan] = React.useState<GenerationPlan | null>(null);
  const [execResult, setExecResult] = React.useState<GenerationExecuteResponse | null>(null);
  const [variants, setVariants] = React.useState<
    Array<{ variant_index: number; plan: GenerationPlan; result: GenerationExecuteResponse }>
  >([]);
  const [activeVariantIdx, setActiveVariantIdx] = React.useState(0);
  const [showVariantDiff, setShowVariantDiff] = React.useState(false);

  // Publish target
  const [selectedAccountId, setSelectedAccountId] = React.useState<string>("");
  const [allowAccountMismatch, setAllowAccountMismatch] = React.useState(false);
  const [confirmImmediateOpen, setConfirmImmediateOpen] = React.useState(false);

  // Staged progress feedback (backed by real Phase 3 Async Job Queue + SSE)
  const [loadingStep, setLoadingStep] = React.useState<"plan" | "execute" | "variants" | "schedule" | "publish" | null>(
    null,
  );
  const [stageIdx, setStageIdx] = React.useState(0);
  const [activeJobMeta, setActiveJobMeta] = React.useState<{
    id: string;
    stage: string;
    progress: number;
    status: string;
  } | null>(null);
  const [recentJobs, setRecentJobs] = React.useState<AsyncGenerationJob[]>([]);
  const [llmConfig, setLlmConfig] = React.useState<LlmGatewayConfig | null>(null);

  const refreshRecentJobs = React.useCallback(async () => {
    try {
      const jobs = await fetchGenerationJobs(8);
      setRecentJobs(jobs);
    } catch {
      /* ignore */
    }
  }, []);

  React.useEffect(() => {
    try {
      const saved = localStorage.getItem(RECENT_TOPICS_KEY);
      if (saved) setRecentTopics(JSON.parse(saved));
    } catch {
      /* ignore */
    }
    Promise.all([fetchBrands(), fetchPersonas(), fetchAccounts("ACTIVE")])
      .then(([b, p, a]) => {
        setBrands(b);
        setPersonas(p);
        setAccounts(a);
        if (b.length > 0) setBrandId(b[0].brand_id);
        if (p.length > 0) setPersonaKey(p[0].persona_key);
        if (a.length > 0) setSelectedAccountId((prev) => prev || a[0].id);
      })
      .catch((err) => toast.error(`初始化创作工作台失败：${errorMessage(err)}`));

    fetchLlmGatewayConfig()
      .then((cfg) => setLlmConfig(cfg))
      .catch(() => {
        /* ignore */
      });
    void refreshRecentJobs();
  }, [refreshRecentJobs]);

  const rememberTopic = (t: string) => {
    const clean = t.trim();
    if (!clean) return;
    setRecentTopics((prev) => {
      const next = [clean, ...prev.filter((x) => x !== clean)].slice(0, 5);
      try {
        localStorage.setItem(RECENT_TOPICS_KEY, JSON.stringify(next));
      } catch {
        /* ignore */
      }
      return next;
    });
  };

  const syncAccountFromPlan = (p: GenerationPlan) => {
    setAllowAccountMismatch(false);
    if (p.account_id && accounts.some((a) => a.id === p.account_id)) {
      setSelectedAccountId(p.account_id);
    }
  };

  const handleBuildPlan = async (openAdvanced = true) => {
    if (!topic.trim()) {
      toast.error("请先输入帖子主题");
      return null;
    }
    setLoadingStep("plan");
    try {
      const res = await createGenerationPlan({
        brand_id: brandId,
        persona_key: personaKey,
        genre,
        topic: topic.trim(),
        want_pr: wantPr && genre !== "ask",
        fit_point: wantPr && genre !== "ask" ? fitPoint.trim() || null : null,
      });
      setPlan(res);
      syncAccountFromPlan(res);
      if (openAdvanced) setAdvancedOpen(true);
      toast.success(`已切换参考骨架 ${res.skeleton_case_id}（含 ${res.elements.length} 个元素）`);
      return res;
    } catch (err) {
      toast.error(`检索参考骨架失败：${errorMessage(err)}`);
      return null;
    } finally {
      setLoadingStep(null);
    }
  };

  const handleGenerateSingle = async () => {
    if (!topic.trim()) {
      toast.error("请先输入帖子主题");
      return;
    }
    rememberTopic(topic);
    setLoadingStep("execute");
    setStageIdx(0);
    setVariants([]);
    setShowVariantDiff(false);
    try {
      let activePlan = plan;
      if (
        !activePlan ||
        activePlan.topic !== topic.trim() ||
        activePlan.persona_key !== personaKey ||
        activePlan.genre !== genre
      ) {
        activePlan = await createGenerationPlan({
          brand_id: brandId,
          persona_key: personaKey,
          genre,
          topic: topic.trim(),
          want_pr: wantPr && genre !== "ask",
          fit_point: wantPr && genre !== "ask" ? fitPoint.trim() || null : null,
        });
        setPlan(activePlan);
        syncAccountFromPlan(activePlan);
      }

      const enqueued = await enqueueGenerationJob(
        {
          mode: "single",
          plan: activePlan,
          render_asset: true,
          persist: true,
        },
        makeIdempotencyKey("studio-single"),
      );
      setActiveJobMeta({
        id: enqueued.id,
        stage: enqueued.stage,
        progress: enqueued.progress,
        status: enqueued.status,
      });

      const completed = await waitForAsyncJob(enqueued.id, (snap) => {
        setActiveJobMeta({ id: enqueued.id, ...snap });
        setStageIdx(STAGE_TO_INDEX[snap.stage] ?? 0);
      });

      void refreshRecentJobs();

      if (completed.status !== "SUCCEEDED" || !completed.result) {
        throw new Error(completed.error_message || `异步任务执行失败 (${completed.status})`);
      }

      const res = completed.result as unknown as GenerationExecuteResponse;
      setExecResult(res);
      if (res.gate_report?.passed) {
        toast.success(`异步任务 ${completed.id.slice(0, 8)} 完成且通过质检，已加入待审核队列`);
      } else {
        toast.warning("异步任务已生成成稿，但部分自动质检项未通过，可前往「待审核」修改润色");
      }
    } catch (err) {
      toast.error(`生成文案失败：${errorMessage(err)}`);
    } finally {
      setLoadingStep(null);
      setActiveJobMeta(null);
    }
  };

  const handleGenerate3Variants = async () => {
    if (!topic.trim()) {
      toast.error("请先输入帖子主题");
      return;
    }
    rememberTopic(topic);
    setLoadingStep("variants");
    setStageIdx(0);
    setShowVariantDiff(false);
    try {
      const enqueued = await enqueueGenerationJob(
        {
          mode: "variants",
          variants_request: {
            brand_id: brandId,
            persona_key: personaKey,
            genre,
            topic: topic.trim(),
            want_pr: wantPr && genre !== "ask",
            fit_point: wantPr && genre !== "ask" ? fitPoint.trim() || null : null,
            variant_count: 3,
          },
        },
        makeIdempotencyKey("studio-variants"),
      );
      setActiveJobMeta({
        id: enqueued.id,
        stage: enqueued.stage,
        progress: enqueued.progress,
        status: enqueued.status,
      });

      const completed = await waitForAsyncJob(enqueued.id, (snap) => {
        setActiveJobMeta({ id: enqueued.id, ...snap });
        setStageIdx(STAGE_TO_INDEX[snap.stage] ?? 0);
      });

      void refreshRecentJobs();

      if (completed.status !== "SUCCEEDED" || !completed.result) {
        throw new Error(completed.error_message || `多版本异步任务失败 (${completed.status})`);
      }

      const res = completed.result as unknown as {
        variant_count: number;
        variants: Array<{ variant_index: number; plan: GenerationPlan; result: GenerationExecuteResponse }>;
      };
      setVariants(res.variants || []);
      setActiveVariantIdx(0);
      if (res.variants && res.variants.length > 0) {
        setPlan(res.variants[0].plan);
        setExecResult(res.variants[0].result);
        syncAccountFromPlan(res.variants[0].plan);
      }
      toast.success(`异步任务完成：已生成 ${res.variant_count} 个不同骨架版本供并排对比`);
    } catch (err) {
      toast.error(`多版本生成失败：${errorMessage(err)}`);
    } finally {
      setLoadingStep(null);
      setActiveJobMeta(null);
    }
  };

  const handleScheduleSelected = async () => {
    if (!execResult?.candidate) return;
    setLoadingStep("schedule");
    try {
      let slotIso: string | undefined;
      let slotDisplay = "";
      if (selectedAccountId) {
        try {
          const slot = await recommendPublishSlot(selectedAccountId);
          slotIso = slot.recommended_at;
          slotDisplay = slot.local_display;
        } catch {
          slotIso = undefined;
        }
      }
      await approveCandidate(execResult.candidate.id, {
        product_check_confirmed: true,
        schedule_publish: true,
        scheduled_at: slotIso,
        account_id: selectedAccountId || undefined,
        allow_account_mismatch: allowAccountMismatch,
      });
      toast.success(slotDisplay ? `已通过并自动排期至 ${slotDisplay}` : "已通过并加入排期日历");
    } catch (err) {
      toast.error(`排期失败：${errorMessage(err)}`);
    } finally {
      setLoadingStep(null);
    }
  };

  const handleImmediatePublish = async () => {
    if (!execResult?.candidate) return;
    setLoadingStep("publish");
    try {
      const approved = await approveCandidate(execResult.candidate.id, {
        product_check_confirmed: true,
        schedule_publish: true,
        account_id: selectedAccountId || undefined,
        allow_account_mismatch: allowAccountMismatch,
      });
      if (!approved.publish_task) throw new Error("未创建发布任务");
      const pub = await executePublishTask(approved.publish_task.id);
      setConfirmImmediateOpen(false);
      if (pub.status === "PUBLISHED") {
        toast.success(`发布成功！帖子 ID：${pub.threads_post_id}`);
      } else {
        toast.error(`发布未成功：${pub.error_message ?? pub.status}`);
      }
    } catch (err) {
      toast.error(`发布失败：${errorMessage(err)}`);
    } finally {
      setLoadingStep(null);
    }
  };

  const activePersona = personas.find((p) => p.persona_key === personaKey) ?? null;
  const targetAccount = accounts.find((a) => a.id === selectedAccountId) ?? accounts[0] ?? null;
  const boundAccountId = plan?.account_id ?? activePersona?.account_id ?? null;
  const hasAccountMismatch = Boolean(boundAccountId && selectedAccountId && boundAccountId !== selectedAccountId);
  const aiScore100 =
    execResult?.gate_report.ai_flavor_score_100 ?? Math.round((execResult?.gate_report.ai_flavor_score ?? 0) * 100);
  const isGenerating = loadingStep === "variants" || loadingStep === "execute";

  return (
    <main className="space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-lg font-bold text-foreground">{t("内容创作工作台", "Content Studio")}</h1>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {t(
              "左侧配置主题、人设与题材，右侧实时对比多个不同参考骨架的版本并一键送审或排期。",
              "Configure topic, persona, and genre on the left; compare multi-variant drafts and send to review on the right.",
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {llmConfig && (
            <Link
              href="/settings/llm"
              title={t("点击切换租户 LLM 模型或配置 BYOK", "Click to configure LLM routing & BYOK")}
              className="inline-flex items-center gap-1.5 rounded-md border border-border bg-muted/60 px-2.5 py-1.5 font-mono text-xs text-foreground transition hover:border-primary/50 hover:bg-muted"
            >
              <Cpu className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
              <span>
                {llmConfig.provider}/{llmConfig.model}
              </span>
              {llmConfig.use_byok && (
                <span className="rounded bg-emerald-100 px-1 py-0.2 text-[10px] font-semibold text-emerald-700">
                  BYOK
                </span>
              )}
            </Link>
          )}
          <Button variant="outline" size="sm" asChild>
            <Link href="/review">{t("前往待审核 →", "Review Desk →")}</Link>
          </Button>
          <Button variant="outline" size="sm" asChild>
            <Link href="/library/cases">{t("浏览案例库", "Case Library")}</Link>
          </Button>
        </div>
      </div>

      {/* 2-Column Workspace: Left Input (5) | Right Output (7) */}
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
        {/* ==================== LEFT INPUT PANEL ==================== */}
        <section className="space-y-5 rounded-lg border border-border bg-white p-5 shadow-sm lg:col-span-5">
          {/* 1. Topic + Recent / Suggested chips */}
          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <label htmlFor="studio-topic-input" className="text-xs font-bold text-foreground">
                1. 帖子主题 *
              </label>
              <select
                aria-label="选择品牌"
                value={brandId}
                onChange={(e) => setBrandId(e.target.value)}
                className="rounded-sm border border-border bg-muted/50 px-2 py-0.5 text-xs font-medium text-foreground"
              >
                {brands.map((b) => (
                  <option key={b.brand_id} value={b.brand_id}>
                    {b.name} · {b.market}
                  </option>
                ))}
              </select>
            </div>
            <textarea
              id="studio-topic-input"
              rows={2}
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="输入想写的经历、反差细节或约会观察…"
              className="w-full rounded-md border border-border bg-white px-3 py-2 text-sm text-foreground focus:border-primary focus:outline-none"
            />
            <div className="mt-2 flex flex-wrap gap-1.5">
              {(recentTopics.length > 0 ? recentTopics.slice(0, 2) : TOPIC_SUGGESTIONS.slice(0, 2)).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setTopic(t)}
                  className="max-w-full truncate rounded-full border border-border bg-muted/60 px-2.5 py-0.5 text-[11px] text-muted-foreground transition hover:border-primary/40 hover:text-foreground"
                >
                  {t}
                </button>
              ))}
            </div>
          </div>

          {/* 2. Persona Visual Cards */}
          <div>
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-bold text-foreground">2. 选择写作人设</span>
              <Link href="/personas" className="text-xs font-semibold text-primary hover:underline">
                管理人设 →
              </Link>
            </div>
            <div className="grid max-h-56 grid-cols-1 gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
              {personas.map((p) => {
                const selected = p.persona_key === personaKey;
                const shortName = p.name.split("/")[0].trim();
                const initials = shortName.slice(0, 2).toUpperCase();
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => {
                      setPersonaKey(p.persona_key);
                      if (p.account_id && accounts.some((a) => a.id === p.account_id)) {
                        setSelectedAccountId(p.account_id);
                      }
                    }}
                    className={cn(
                      "flex items-start gap-2.5 rounded-md border p-2.5 text-left transition-all",
                      selected
                        ? "border-primary bg-primary/5 ring-1 ring-primary/30"
                        : "border-border bg-white hover:border-slate-300 hover:bg-muted/40",
                    )}
                  >
                    <div
                      className={cn(
                        "flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-bold",
                        selected ? "bg-primary text-white" : "bg-slate-900 text-white",
                      )}
                    >
                      {initials}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-1">
                        <span className="truncate text-xs font-bold text-foreground">{shortName}</span>
                        <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
                          PR≤{Math.round(p.pr_ratio_cap * 100)}%
                        </span>
                      </div>
                      <p className="mt-0.5 line-clamp-2 text-[11px] leading-snug text-muted-foreground">
                        {p.backstory || p.name}
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* 3. Genre 4 Visual Cards */}
          <div>
            <span className="mb-2 block text-xs font-bold text-foreground">3. 选择题材形式</span>
            <div className="grid grid-cols-2 gap-2">
              {GENRE_CARDS.map((g) => {
                const Icon = g.icon;
                const active = genre === g.key;
                return (
                  <button
                    key={g.key}
                    type="button"
                    onClick={() => {
                      setGenre(g.key);
                      if (g.key === "ask") setWantPr(false);
                    }}
                    className={cn(
                      "flex items-start gap-2.5 rounded-md border p-3 text-left transition-all",
                      active
                        ? "border-primary bg-primary/5 ring-1 ring-primary/30"
                        : "border-border bg-white hover:border-slate-300 hover:bg-muted/40",
                    )}
                  >
                    <Icon
                      className={cn("mt-0.5 h-4 w-4 shrink-0", active ? "text-primary" : "text-muted-foreground")}
                      aria-hidden="true"
                    />
                    <div className="min-w-0">
                      <div className="text-xs font-bold text-foreground">{g.label}</div>
                      <div className="mt-0.5 text-[11px] leading-snug text-muted-foreground">{g.desc}</div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* 4. PR Embedding Switch & Fit Point */}
          <div className="rounded-md border border-border bg-muted/40 p-3.5">
            <label className="flex cursor-pointer items-center justify-between gap-2 text-xs font-semibold text-foreground">
              <span className="flex items-center gap-1.5">
                <Sparkles className="h-3.5 w-3.5 text-accent-pr" aria-hidden="true" />
                开启品牌自然植入（生成 PR 贴）
              </span>
              <input
                type="checkbox"
                checked={wantPr && genre !== "ask"}
                disabled={genre === "ask"}
                onChange={(e) => setWantPr(e.target.checked)}
                className="h-4 w-4 accent-primary"
              />
            </label>
            {genre === "ask" && (
              <p className="mt-1 text-[11px] text-muted-foreground">互动提问题材默认作为日常互动贴，不做品牌植入。</p>
            )}
            {wantPr && genre !== "ask" && (
              <div className="mt-3 space-y-2">
                <label htmlFor="studio-fit-point" className="block text-xs font-semibold text-foreground">
                  <TermHint label={TERMS.fit_point.label} hint={TERMS.fit_point.hint} />（须为具体兴趣/场景）
                </label>
                <input
                  id="studio-fit-point"
                  value={fitPoint}
                  onChange={(e) => setFitPoint(e.target.value)}
                  placeholder="例如：muay thai / vinyl collecting"
                  className="w-full rounded-md border border-border bg-white px-3 py-1.5 text-xs text-foreground"
                />
                <div className="flex flex-wrap gap-1.5">
                  {FIT_POINT_SUGGESTIONS.map((fp) => (
                    <button
                      key={fp}
                      type="button"
                      onClick={() => setFitPoint(fp)}
                      className="rounded-full border border-accent-pr/25 bg-white px-2 py-0.5 text-[11px] text-purple-900 hover:bg-accent-pr/10"
                    >
                      {fp}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* 5. Collapsible Advanced Assembly Plan */}
          <div className="overflow-hidden rounded-md border border-border">
            <button
              type="button"
              onClick={() => setAdvancedOpen((v) => !v)}
              aria-expanded={advancedOpen}
              className="flex w-full items-center justify-between bg-muted/30 px-3.5 py-2.5 text-xs font-semibold text-muted-foreground hover:text-foreground"
            >
              <span className="flex items-center gap-1.5">
                {advancedOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                高级：参考骨架与组装计划
              </span>
              {plan && <span className="font-mono text-[11px] text-primary">{plan.skeleton_case_id}</span>}
            </button>

            {advancedOpen && (
              <div className="space-y-3 border-t border-border bg-white p-3.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">
                    {plan ? `当前骨架：${plan.skeleton_case_id} · 判定：${plan.post_type}` : "尚未手动抽取骨架"}
                  </span>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={loadingStep !== null}
                    onClick={() => void handleBuildPlan(true)}
                  >
                    <RefreshCw className={cn("h-3 w-3", loadingStep === "plan" && "animate-spin")} />
                    {plan ? "换一个骨架" : "预览骨架计划"}
                  </Button>
                </div>

                {plan && (
                  <div className="space-y-2">
                    {plan.downgrade_reason && (
                      <p className="rounded-sm bg-warning/15 px-2.5 py-1.5 text-[11px] text-amber-950">
                        自动降级：{plan.downgrade_reason}
                      </p>
                    )}
                    <div className="space-y-1.5">
                      {plan.elements.map((el) => (
                        <div key={el.element_id} className="rounded-sm border border-border bg-muted/30 p-2">
                          <div className="flex items-center justify-between font-mono text-[11px]">
                            <strong className="text-foreground">{el.element_id}</strong>
                            <span className="text-muted-foreground">
                              {el.slot} · {el.role}
                            </span>
                          </div>
                          <p className="mt-1 text-[11px] text-slate-600">{el.mechanism}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Primary Action Buttons */}
          <div className="flex flex-col gap-2 pt-1 sm:flex-row">
            <Button
              variant="default"
              size="lg"
              className="flex-1"
              disabled={loadingStep !== null}
              onClick={() => void handleGenerate3Variants()}
            >
              {loadingStep === "variants" ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Layers className="h-4 w-4" aria-hidden="true" />
              )}
              {loadingStep === "variants" ? "正在生成 3 个对比版本…" : "生成 3 个对比版本"}
            </Button>
            <Button
              variant="outline"
              size="lg"
              disabled={loadingStep !== null}
              onClick={() => void handleGenerateSingle()}
            >
              {loadingStep === "execute" ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Wand2 className="h-4 w-4" aria-hidden="true" />
              )}
              生成单条
            </Button>
          </div>
        </section>

        {/* ==================== RIGHT OUTPUT PANEL ==================== */}
        <section className="space-y-4 lg:col-span-7">
          {/* Staged Progress Bar while Generating (Real Async Job + SSE Stream) */}
          {isGenerating && (
            <div className="rounded-lg border border-primary/30 bg-white p-5 shadow-sm">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs font-bold text-primary">
                <span className="inline-flex items-center gap-2">
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  {loadingStep === "variants"
                    ? "异步队列实时流：正在创作 3 个差异化版本…"
                    : "异步队列实时流：正在创作并执行发布前质检…"}
                </span>
                <span className="font-mono text-[11px]">
                  {activeJobMeta
                    ? `Job ${activeJobMeta.id.slice(0, 8)} · ${activeJobMeta.stage} (${activeJobMeta.progress}%)`
                    : `${stageIdx + 1} / ${GENERATION_STAGES.length}`}
                </span>
              </div>
              {activeJobMeta && (
                <div className="mb-3 h-1.5 w-full overflow-hidden rounded-full bg-muted">
                  <div
                    className="h-full rounded-full bg-primary transition-all duration-300"
                    style={{ width: `${Math.max(8, activeJobMeta.progress)}%` }}
                  />
                </div>
              )}
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-5">
                {GENERATION_STAGES.map((label, idx) => {
                  const done = idx < stageIdx;
                  const current = idx === stageIdx;
                  return (
                    <div
                      key={label}
                      className={cn(
                        "rounded-md border px-2.5 py-2 text-[11px] font-medium transition-colors",
                        done
                          ? "border-success/30 bg-success/10 text-emerald-900"
                          : current
                            ? "border-primary bg-primary/10 font-bold text-primary"
                            : "border-border bg-muted/40 text-muted-foreground",
                      )}
                    >
                      {done ? "✓ " : current ? "● " : `${idx + 1}. `}
                      {label}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Side-by-Side Variants Comparison */}
          {variants.length > 0 && (
            <div className="space-y-3 rounded-lg border border-border bg-white p-4 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-bold text-foreground">
                  <TermHint label={TERMS.gen5.label} hint={TERMS.gen5.hint} />（点选下方任意版本预览与排期）
                </h2>
                {variants.length > 1 && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setShowVariantDiff((v) => !v)}
                  >
                    <GitCompare className="h-3.5 w-3.5" aria-hidden="true" />
                    {showVariantDiff ? "收起差异高亮" : "对比与版本 1 差异"}
                  </Button>
                )}
              </div>

              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                {variants.map((v, idx) => {
                  const selected = idx === activeVariantIdx;
                  const vScore =
                    v.result.gate_report.ai_flavor_score_100 ?? Math.round(v.result.gate_report.ai_flavor_score * 100);
                  const passed = v.result.gate_report.passed;
                  return (
                    <button
                      key={v.variant_index}
                      type="button"
                      onClick={() => {
                        setActiveVariantIdx(idx);
                        setPlan(v.plan);
                        setExecResult(v.result);
                        syncAccountFromPlan(v.plan);
                      }}
                      className={cn(
                        "flex flex-col justify-between rounded-md border p-3 text-left transition-all",
                        selected
                          ? "border-primary bg-primary/5 ring-1 ring-primary/30"
                          : "border-border bg-white hover:border-slate-300 hover:bg-muted/30",
                      )}
                    >
                      <div>
                        <div className="flex items-center justify-between gap-1 text-xs">
                          <span className="font-bold text-foreground">版本 {v.variant_index}</span>
                          <span
                            className={cn(
                              "inline-flex items-center gap-1 font-semibold",
                              passed ? "text-emerald-700" : "text-danger",
                            )}
                          >
                            {passed ? <CheckCircle2 className="h-3.5 w-3.5" /> : <ShieldAlert className="h-3.5 w-3.5" />}
                            {passed ? "通过" : "阻断"}
                          </span>
                        </div>
                        <div className="mt-1 font-mono text-[11px] text-muted-foreground">
                          骨架 {v.plan.skeleton_case_id} · {v.plan.post_type}
                        </div>
                        <p className="mt-2 line-clamp-4 text-xs leading-relaxed text-slate-700">
                          {v.result.draft.body}
                        </p>
                      </div>
                      <div className="mt-3 pt-2">
                        <ScoreMeter label="AI 味" score={vScore} threshold={40} />
                      </div>
                    </button>
                  );
                })}
              </div>

              {showVariantDiff && variants.length > 1 && (
                <div className="border-t border-border pt-3">
                  <VersionDiffViewer
                    oldLabel="版本 1"
                    oldText={variants[0].result.draft.body}
                    newLabel={`版本 ${activeVariantIdx === 0 ? 2 : activeVariantIdx + 1}`}
                    newText={variants[activeVariantIdx === 0 ? 1 : activeVariantIdx].result.draft.body}
                  />
                </div>
              )}
            </div>
          )}

          {/* Selected Draft Threads Preview + Action Strip */}
          {!execResult && !isGenerating ? (
            <div className="flex min-h-[420px] flex-col items-center justify-center rounded-lg border border-dashed border-border bg-white p-10 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-full bg-primary/10 text-primary">
                <Wand2 className="h-6 w-6" aria-hidden="true" />
              </div>
              <h2 className="mt-4 text-base font-bold text-foreground">准备就绪，开始创作</h2>
              <p className="mt-1 max-w-md text-sm text-muted-foreground">
                在左侧输入主题并选择人设与题材，点击「生成 3 个对比版本」即可并排查看不同参考骨架的成稿与自动质检结果。
              </p>
            </div>
          ) : (
            execResult && (
              <div className="space-y-4">
                {/* Summary Strip */}
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-white px-4 py-3 shadow-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge
                      dict={CANDIDATE_STATUS}
                      value={execResult.candidate?.review_status ?? (execResult.gate_report.passed ? "PENDING_REVIEW" : "GATE_BLOCKED")}
                    />
                    {plan && <StatusBadge dict={POST_TYPE_META} value={plan.post_type} />}
                    {plan && (
                      <span className="font-mono text-xs text-muted-foreground">参考骨架：{plan.skeleton_case_id}</span>
                    )}
                  </div>
                  <div className="w-40">
                    <ScoreMeter label="AI 味" score={aiScore100} threshold={40} />
                  </div>
                </div>

                {/* Threads Native Preview */}
                <ThreadsPostPreview
                  handle={targetAccount?.handle || "@demo_account"}
                  displayName={targetAccount?.display_name || activePersona?.name}
                  avatarUrl={targetAccount?.avatar_url}
                  body={execResult.draft.body}
                  renderedAssetUrl={execResult.rendered_asset_url}
                  apiBase={API_BASE}
                  isEditing={false}
                  editedBody={execResult.draft.body}
                  onEditedBodyChange={() => {}}
                  onStartEdit={() => toast.info("请点击下方「前往待审核细审」进行就地改字与局部重写")}
                  onCancelEdit={() => {}}
                  onSaveEdit={() => {}}
                  fitPoint={execResult.draft.fit_point}
                />

                {/* Next Step Decision Strip */}
                {execResult.gate_report.passed && execResult.candidate ? (
                  <div className="space-y-3 rounded-lg border border-border bg-white p-4 shadow-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-bold text-foreground">选定此版本 · 后续操作</span>
                      <Link href="/settings/accounts" className="text-xs font-semibold text-primary hover:underline">
                        管理 Threads 账号 →
                      </Link>
                    </div>

                    {hasAccountMismatch && (
                      <label className="flex cursor-pointer items-start gap-2 rounded-md border border-warning/40 bg-warning/15 p-2.5 text-xs text-amber-950">
                        <input
                          type="checkbox"
                          className="mt-0.5"
                          checked={allowAccountMismatch}
                          onChange={(e) => setAllowAccountMismatch(e.target.checked)}
                        />
                        <span>所选账号与当前人设默认绑定账号不一致，勾选以确认跨账号排期/发布。</span>
                      </label>
                    )}

                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        aria-label="选择目标发布账号"
                        value={selectedAccountId}
                        onChange={(e) => {
                          setSelectedAccountId(e.target.value);
                          setAllowAccountMismatch(false);
                        }}
                        className="min-w-[220px] flex-1 rounded-md border border-border bg-white px-3 py-2 text-xs font-medium"
                      >
                        {accounts.map((acc) => (
                          <option key={acc.id} value={acc.id}>
                            {acc.handle} · {acc.display_name}（{acc.timezone}）
                          </option>
                        ))}
                      </select>

                      <Button asChild variant="default">
                        <Link href="/review">送去待审核细审 →</Link>
                      </Button>

                      <Button
                        variant="outline"
                        disabled={loadingStep !== null || !selectedAccountId || (hasAccountMismatch && !allowAccountMismatch)}
                        onClick={() => void handleScheduleSelected()}
                      >
                        <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" />
                        {loadingStep === "schedule" ? "排期中…" : "一键按时区排期"}
                      </Button>

                      <Button
                        variant={runtimeMode?.publish_dry_run === false ? "destructiveOutline" : "ghost"}
                        disabled={loadingStep !== null || !selectedAccountId || (hasAccountMismatch && !allowAccountMismatch)}
                        onClick={() => setConfirmImmediateOpen(true)}
                      >
                        <Send className="h-3.5 w-3.5" aria-hidden="true" />
                        立即发布…
                      </Button>
                    </div>
                  </div>
                ) : (
                  <div className="rounded-lg border border-danger/30 bg-danger/5 p-4 text-xs text-rose-900">
                    <div className="flex items-center justify-between gap-2">
                      <strong>自动质检未通过，已阻断直接发布</strong>
                      <Button variant="outline" size="sm" asChild>
                        <Link href="/review">去待审核修改并复检 →</Link>
                      </Button>
                    </div>
                    <ul className="mt-2 space-y-1">
                      {execResult.gate_report.checks
                        .filter((c) => !c.passed)
                        .map((c, idx) => (
                          <li key={idx}>• {c.message}</li>
                        ))}
                    </ul>
                  </div>
                )}
              </div>
            )
          )}

          {/* Recent Async Generation Jobs Strip */}
          {recentJobs.length > 0 && (
            <div className="rounded-lg border border-border bg-white p-4 shadow-sm">
              <div className="mb-2.5 flex items-center justify-between">
                <span className="text-xs font-bold text-foreground">
                  {t("最近异步生成任务队列 (Async Jobs)", "Recent Async Generation Jobs")} ({recentJobs.length})
                </span>
                <button
                  type="button"
                  onClick={() => void refreshRecentJobs()}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-primary hover:underline"
                >
                  <RefreshCw className="h-3 w-3" />
                  {t("刷新队列", "Refresh")}
                </button>
              </div>
              <div className="space-y-1.5">
                {recentJobs.slice(0, 5).map((job) => {
                  const canLoad = job.status === "SUCCEEDED" && Boolean(job.result);
                  return (
                    <div
                      key={job.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border/80 bg-muted/30 px-3 py-2 text-xs"
                    >
                      <div className="flex items-center gap-2">
                        <span
                          className={cn(
                            "rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold",
                            job.status === "SUCCEEDED"
                              ? "bg-emerald-100 text-emerald-800"
                              : job.status === "FAILED"
                                ? "bg-rose-100 text-rose-800"
                                : "bg-amber-100 text-amber-800",
                          )}
                        >
                          {job.status}
                        </span>
                        <span className="font-mono text-[11px] text-foreground">
                          {job.job_type === "generation_variants" ? "3-Variants" : "Single"} · {job.id.slice(0, 8)}
                        </span>
                        <span className="text-[11px] text-muted-foreground">
                          {job.stage} ({job.progress}%)
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[11px] text-muted-foreground">
                          {new Date(job.created_at).toLocaleTimeString("zh-CN", { hour12: false })}
                        </span>
                        {canLoad && (
                          <button
                            type="button"
                            onClick={() => {
                              if (job.job_type === "generation_variants" && job.result) {
                                const r = job.result as unknown as {
                                  variants?: Array<{
                                    variant_index: number;
                                    plan: GenerationPlan;
                                    result: GenerationExecuteResponse;
                                  }>;
                                };
                                if (r.variants && r.variants.length > 0) {
                                  setVariants(r.variants);
                                  setActiveVariantIdx(0);
                                  setPlan(r.variants[0].plan);
                                  setExecResult(r.variants[0].result);
                                  toast.success(`已载入历史异步任务 ${job.id.slice(0, 8)} 的对比结果`);
                                }
                              } else if (job.result) {
                                setVariants([]);
                                setExecResult(job.result as unknown as GenerationExecuteResponse);
                                toast.success(`已载入历史异步任务 ${job.id.slice(0, 8)} 的生成结果`);
                              }
                            }}
                            className="rounded border border-primary/40 px-2 py-0.5 text-[11px] font-medium text-primary hover:bg-primary/10"
                          >
                            {t("载入预览", "Load")}
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </section>
      </div>

      {/* High-Risk Immediate Publish Confirm Dialog */}
      <ConfirmDialog
        open={confirmImmediateOpen}
        onOpenChange={setConfirmImmediateOpen}
        title={runtimeMode?.publish_dry_run === false ? "确认跳过审核并立即公开发布" : "确认跳过审核执行演练发布"}
        description={
          <div className="space-y-2">
            <p>
              目标发布账号：
              <strong className="font-mono text-foreground">
                {targetAccount ? `${targetAccount.handle} (${targetAccount.display_name})` : selectedAccountId}
              </strong>
            </p>
            <div
              className={cn(
                "rounded-md border px-3 py-2 text-xs font-semibold",
                runtimeMode?.publish_dry_run === false
                  ? "border-danger/40 bg-danger/10 text-danger"
                  : "border-success/30 bg-success/10 text-emerald-800",
              )}
            >
              {runtimeMode?.publish_dry_run === false
                ? "当前处于【真实发布模式】：将立即调用 Threads 官方接口对外发帖，不可撤回！"
                : "当前处于【演练模式】：不会向真实 Threads 账号发帖。"}
            </div>
          </div>
        }
        tone={runtimeMode?.publish_dry_run === false ? "danger" : "warning"}
        confirmLabel={runtimeMode?.publish_dry_run === false ? "确认立即真实发布" : "确认演练发布"}
        loading={loadingStep === "publish"}
        onConfirm={handleImmediatePublish}
      />
    </main>
  );
}
