"use client";

import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Check,
  Clock,
  Cpu,
  CreditCard,
  ExternalLink,
  RefreshCw,
  RotateCcw,
  Save,
  Send,
  ShieldAlert,
  Sparkles,
  UserCheck,
  Users,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  BillingPlanTier,
  createBillingCheckoutSession,
  createBillingPortalSession,
  fetchBillingCommercialTiers,
  fetchBillingSummary,
  StripeCheckoutResponse,
  updateBillingSubscription,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";

const METER_ICONS: Record<string, typeof Sparkles> = {
  llm_generations: Sparkles,
  accounts: UserCheck,
  published_posts: Send,
  members: Users,
};

interface TooltipProps {
  active?: boolean;
  label?: string;
  payload?: Array<{ name?: string; value?: number | string; color?: string }>;
}

function UsageTooltip({ active, label, payload }: TooltipProps) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="rounded-md border border-border bg-white/95 p-2.5 text-xs shadow-md">
      <p className="mb-1 font-semibold text-foreground">{label}</p>
      {payload.map((entry, idx) => (
        <div key={idx} className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-muted-foreground">
            <span
              className="inline-block h-2 w-2 rounded-full"
              style={{ backgroundColor: entry.color || "#4f46e5" }}
            />
            {entry.name}
          </span>
          <span className="font-mono font-semibold text-foreground">{entry.value}</span>
        </div>
      ))}
    </div>
  );
}

function fmtDate(iso: string) {
  return new Date(iso).toLocaleDateString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
}

export default function BillingView() {
  const queryClient = useQueryClient();
  const { t } = useLocale();
  const [viewCycle, setViewCycle] = useState<"monthly" | "yearly">("monthly");
  const [confirmPlan, setConfirmPlan] = useState<BillingPlanTier | null>(null);
  const [saving, setSaving] = useState(false);
  const [checkoutBusy, setCheckoutBusy] = useState<string | null>(null);
  const [portalBusy, setPortalBusy] = useState(false);
  const [checkoutResult, setCheckoutResult] = useState<StripeCheckoutResponse | null>(null);

  // Admin policy form state
  const [enforceHardLimits, setEnforceHardLimits] = useState(false);
  const [billingEmail, setBillingEmail] = useState("");
  const [customLlm, setCustomLlm] = useState("");
  const [customAccounts, setCustomAccounts] = useState("");
  const [customPublish, setCustomPublish] = useState("");

  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ["billing-summary"],
    queryFn: () => fetchBillingSummary(),
    staleTime: 20_000,
  });

  const { data: tiersData } = useQuery({
    queryKey: ["billing-commercial-tiers"],
    queryFn: () => fetchBillingCommercialTiers(),
    staleTime: 60_000,
  });

  useEffect(() => {
    if (!data) return;
    const sub = data.subscription;
    setViewCycle(sub.billing_cycle);
    setEnforceHardLimits(sub.enforce_hard_limits);
    setBillingEmail(sub.billing_email || "");
    setCustomLlm(sub.custom_llm_quota !== null ? String(sub.custom_llm_quota) : "");
    setCustomAccounts(sub.custom_accounts_limit !== null ? String(sub.custom_accounts_limit) : "");
    setCustomPublish(sub.custom_publish_quota !== null ? String(sub.custom_publish_quota) : "");
  }, [data]);

  const parseOptionalInt = (raw: string): number | undefined => {
    const trimmed = raw.trim();
    if (!trimmed) return undefined;
    const n = Number(trimmed);
    if (!Number.isFinite(n) || n < 1) return undefined;
    return Math.round(n);
  };

  const handleConfirmSwitchPlan = async () => {
    if (!confirmPlan) return;
    setSaving(true);
    try {
      await updateBillingSubscription({
        plan_key: confirmPlan.plan_key,
        billing_cycle: viewCycle,
        clear_custom_overrides: true,
      });
      setConfirmPlan(null);
      await queryClient.invalidateQueries({ queryKey: ["billing-summary"] });
      toast.success(`已切换套餐至「${confirmPlan.name}」（${viewCycle === "yearly" ? "年付" : "月付"}）`);
    } catch (err) {
      toast.error(`切换套餐失败：${errorMessage(err)}`);
    } finally {
      setSaving(false);
    }
  };

  const handleSavePolicy = async () => {
    setSaving(true);
    try {
      await updateBillingSubscription({
        enforce_hard_limits: enforceHardLimits,
        billing_email: billingEmail.trim() || undefined,
        custom_llm_quota: parseOptionalInt(customLlm),
        custom_accounts_limit: parseOptionalInt(customAccounts),
        custom_publish_quota: parseOptionalInt(customPublish),
      });
      await queryClient.invalidateQueries({ queryKey: ["billing-summary"] });
      toast.success("配额策略与账单设置已保存");
    } catch (err) {
      toast.error(`保存配额设置失败：${errorMessage(err)}`);
    } finally {
      setSaving(false);
    }
  };

  const handleResetOverrides = async () => {
    setSaving(true);
    try {
      await updateBillingSubscription({ clear_custom_overrides: true });
      await queryClient.invalidateQueries({ queryKey: ["billing-summary"] });
      toast.success("已恢复为当前套餐默认配额上限");
    } catch (err) {
      toast.error(`重置失败：${errorMessage(err)}`);
    } finally {
      setSaving(false);
    }
  };

  const handleStripeCheckout = async (planKey: "pro" | "business" | "enterprise") => {
    setCheckoutBusy(planKey);
    try {
      const res = await createBillingCheckoutSession({
        plan_key: planKey,
        billing_cycle: viewCycle,
      });
      setCheckoutResult(res);
      toast.success(
        res.mode === "dry_run"
          ? `已生成 Stripe 模拟结账会话（${planKey.toUpperCase()} · ${viewCycle}）`
          : `Stripe 真实结账会话已创建 (${res.session_id || "live"})`,
      );
    } catch (err) {
      toast.error(`创建 Stripe 结账会话失败：${errorMessage(err)}`);
    } finally {
      setCheckoutBusy(null);
    }
  };

  const handleOpenStripePortal = async () => {
    setPortalBusy(true);
    try {
      const res = await createBillingPortalSession();
      if (res.mode === "live" && res.portal_url) {
        window.open(res.portal_url, "_blank", "noopener,noreferrer");
        toast.success("已打开 Stripe 客户账单门户");
      } else {
        toast.info(`当前未配置 STRIPE_SECRET_KEY，返回模拟门户地址：${res.portal_url}`);
      }
    } catch (err) {
      toast.error(`打开账单门户失败：${errorMessage(err)}`);
    } finally {
      setPortalBusy(false);
    }
  };

  const sub = data?.subscription;
  const isTrial = Boolean(sub && (sub.plan_key === "trial" || sub.status === "TRIAL"));
  const trialDaysLeft = sub
    ? Math.max(0, Math.ceil((new Date(sub.cycle_renews_at).getTime() - Date.now()) / 86_400_000))
    : 0;
  const displayPlans: BillingPlanTier[] =
    tiersData?.tiers && tiersData.tiers.length > 0 ? tiersData.tiers : (data?.plans ?? []);
  const chartData = (data?.daily_usage ?? []).map((d) => ({
    ...d,
    label: d.date.slice(5),
  }));

  return (
    <main className="mx-auto max-w-[1440px] space-y-6 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <CreditCard className="h-5 w-5 text-primary" aria-hidden="true" />
            {t("套餐与用量管理", "Billing & Usage")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "实时监控本月 LLM 生成额度、Threads 账号席位、发帖用量与成员配额，支持管理员按需升级套餐或开启超额硬限流",
              "Monitor monthly LLM generations, Threads account seats, publish quotas, and plan tiers",
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => void handleOpenStripePortal()}
            disabled={portalBusy}
          >
            <ExternalLink className="h-4 w-4" aria-hidden="true" />
            {portalBusy ? t("打开中…", "Opening…") : t("Stripe 账单门户", "Billing Portal")}
          </Button>
          <Button variant="outline" size="sm" onClick={() => void refetch()} disabled={isFetching}>
            <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
            {isFetching ? t("刷新中…", "Refreshing…") : t("刷新用量", "Refresh Usage")}
          </Button>
        </div>
      </div>

      {/* 14-Day Trial Countdown Banner */}
      {isTrial && sub && (
        <section className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-amber-300 bg-amber-50 p-4 text-xs text-amber-950">
          <div className="flex items-start gap-2.5">
            <Clock className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <div>
              <p className="text-sm font-bold">
                {t(
                  `当前处于 14 天免费试用期（剩余约 ${trialDaysLeft} 天）`,
                  `14-Day Free Trial Active (${trialDaysLeft} days remaining)`,
                )}
              </p>
              <p className="mt-0.5 text-amber-800">
                {t(
                  "试用期到期前升级至 Pro / Business / Enterprise 即可保留全部品牌包、账号与历史记忆库，零数据中断。",
                  "Upgrade to Pro, Business, or Enterprise before trial expiry to keep all brands, accounts, and post history.",
                )}
              </p>
            </div>
          </div>
          <Button
            size="sm"
            onClick={() => void handleStripeCheckout("pro")}
            disabled={checkoutBusy !== null}
          >
            <CreditCard className="mr-1.5 h-3.5 w-3.5" />
            {checkoutBusy === "pro" ? t("创建结账会话…", "Creating checkout…") : t("Stripe 一键升级 Pro", "Upgrade to Pro via Stripe")}
          </Button>
        </section>
      )}

      {/* Stripe Checkout Session Preview Banner */}
      {checkoutResult && (
        <section className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-emerald-300 bg-emerald-50 p-4 text-xs text-emerald-950">
          <div className="min-w-0">
            <p className="font-bold">
              Stripe Checkout 会话已就绪（{checkoutResult.plan_key.toUpperCase()} · {checkoutResult.billing_cycle} · 模式：{checkoutResult.mode}
              {checkoutResult.session_id ? ` · ${checkoutResult.session_id}` : ""}）
            </p>
            <p className="mt-0.5 truncate font-mono text-[11px] text-emerald-800">
              {checkoutResult.checkout_url}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <a
              href={checkoutResult.checkout_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-md bg-emerald-700 px-3 py-1.5 font-semibold text-white hover:bg-emerald-800"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              {t("打开结账页", "Open Checkout")}
            </a>
            <button
              type="button"
              onClick={() => setCheckoutResult(null)}
              className="text-emerald-800 underline"
            >
              {t("关闭", "Dismiss")}
            </button>
          </div>
        </section>
      )}

      {/* Active Subscription Banner */}
      {sub && (
        <section className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-primary/25 bg-primary/5 p-5">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-base font-bold text-foreground">当前方案：{sub.plan_name}</span>
              <Badge tone="success">{sub.status}</Badge>
              <Badge tone="info">{sub.billing_cycle === "yearly" ? "年付计费" : "月付计费"}</Badge>
              {sub.enforce_hard_limits ? (
                <Badge tone="warning">已开启超额硬限流</Badge>
              ) : (
                <Badge tone="muted">软提醒模式</Badge>
              )}
            </div>
            <p className="text-xs text-muted-foreground">
              计费周期：{fmtDate(sub.cycle_started_at)} 至 {fmtDate(sub.cycle_renews_at)} · 账单邮箱：
              <span className="font-mono text-foreground">{sub.billing_email}</span>
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-5">
            <div className="text-right">
              <p className="text-xs text-muted-foreground">当前模型 / 本月估算消耗</p>
              <p className="mt-0.5 flex items-center justify-end gap-1.5 font-mono text-xs font-semibold text-foreground">
                <Cpu className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                {data.llm_runtime.provider} ({data.llm_runtime.model}) · ~
                {data.llm_runtime.estimated_tokens_month.toLocaleString()} tokens ($
                {data.llm_runtime.estimated_llm_cost_usd.toFixed(4)})
              </p>
            </div>
            <div className="border-l border-border pl-5 text-right">
              <p className="text-xs text-muted-foreground">订阅费用</p>
              <p className="font-mono text-2xl font-bold text-primary">
                ${sub.price_usd_per_month}
                <span className="text-xs font-normal text-muted-foreground"> / 月</span>
              </p>
            </div>
          </div>
        </section>
      )}

      {/* 4 Real-Time Quota Meter Cards */}
      <section aria-label="当月核心用量统计" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {isLoading
          ? [1, 2, 3, 4].map((n) => (
              <div key={n} className="h-36 animate-pulse rounded-lg border border-border bg-white" />
            ))
          : (data?.meters ?? []).map((m) => {
              const Icon = METER_ICONS[m.key] ?? Sparkles;
              const barColor =
                m.status === "exceeded"
                  ? "bg-danger"
                  : m.status === "warning"
                    ? "bg-warning"
                    : "bg-primary";
              const badgeTone =
                m.status === "exceeded"
                  ? "danger"
                  : m.status === "warning"
                    ? "warning"
                    : "success";

              return (
                <div
                  key={m.key}
                  className="rounded-lg border border-border bg-white p-5 shadow-sm space-y-3"
                >
                  <div className="flex items-center justify-between">
                    <span className="flex items-center gap-2 text-sm font-semibold text-foreground">
                      <Icon className="h-4 w-4 text-primary" aria-hidden="true" />
                      {m.label}
                    </span>
                    <Badge tone={badgeTone}>{m.percent}%</Badge>
                  </div>

                  <div className="flex items-baseline gap-1.5">
                    <span className="font-mono text-2xl font-bold text-foreground">
                      {m.used.toLocaleString()}
                    </span>
                    <span className="font-mono text-xs text-muted-foreground">
                      / {m.limit.toLocaleString()} {m.unit}
                    </span>
                  </div>

                  <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${barColor}`}
                      style={{ width: `${Math.max(m.percent, m.used > 0 ? 4 : 0)}%` }}
                    />
                  </div>

                  <p className="text-xs text-muted-foreground">
                    {m.key === "published_posts"
                      ? `另有 ${data?.scheduled_pending_count ?? 0} 篇待发排期`
                      : m.status === "exceeded"
                        ? "已达额度上限，建议升级套餐"
                        : m.status === "warning"
                          ? "用量已超 80%，请关注剩余额度"
                          : "额度充足，运行正常"}
                  </p>
                </div>
              );
            })}
      </section>

      {/* 14-day Daily Usage Chart (8 cols) + Quota Control Panel (4 cols) */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="rounded-lg border border-border bg-white p-5 shadow-sm lg:col-span-8">
          <div className="mb-4">
            <h2 className="text-base font-bold text-foreground">近 14 日 LLM 生成与发帖用量分布</h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              统计每日候选稿/回复草稿 AI 生成次数与正式发帖数量，便于预估月度配额水位
            </p>
          </div>
          <div className="h-[280px] w-full">
            {isLoading ? (
              <div className="h-full w-full animate-pulse rounded bg-muted/40" />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                  <XAxis dataKey="label" tick={{ fontSize: 12, fill: "#64748b" }} tickLine={false} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#64748b" }} axisLine={false} tickLine={false} width={34} />
                  <Tooltip content={<UsageTooltip />} />
                  <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
                  <Bar
                    dataKey="llm_generations"
                    name="LLM 生成次数"
                    fill="#4f46e5"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={20}
                  />
                  <Bar
                    dataKey="published_posts"
                    name="发帖篇数"
                    fill="#10b981"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={20}
                  />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </section>

        <section className="rounded-lg border border-border bg-white p-5 shadow-sm space-y-4 lg:col-span-4">
          <div>
            <h2 className="flex items-center gap-2 text-base font-bold text-foreground">
              <ShieldAlert className="h-4 w-4 text-primary" aria-hidden="true" />
              配额策略与自定义上限
            </h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              仅管理员可调整；留空自定义项则沿用当前套餐默认额度
            </p>
          </div>

          <label className="flex items-start gap-2.5 rounded-md border border-border bg-muted/40 p-3 text-xs">
            <input
              type="checkbox"
              checked={enforceHardLimits}
              onChange={(e) => setEnforceHardLimits(e.target.checked)}
              className="mt-0.5"
            />
            <span>
              <strong className="block text-foreground">开启超额硬限流保护</strong>
              <span className="text-muted-foreground">
                开启后，达到 LLM 额度或账号数上限时将返回 402 并阻断继续创建。
              </span>
            </span>
          </label>

          <div className="space-y-2.5 text-xs">
            <div>
              <label htmlFor="bill-email" className="mb-1 block font-semibold text-foreground">
                账单接收邮箱
              </label>
              <input
                id="bill-email"
                type="email"
                value={billingEmail}
                onChange={(e) => setBillingEmail(e.target.value)}
                className="h-9 w-full rounded-md border border-border px-3 font-mono text-xs"
              />
            </div>

            <div className="grid grid-cols-3 gap-2">
              <div>
                <label htmlFor="custom-llm" className="mb-1 block font-semibold text-foreground">
                  LLM 上限
                </label>
                <input
                  id="custom-llm"
                  type="number"
                  min={1}
                  value={customLlm}
                  onChange={(e) => setCustomLlm(e.target.value)}
                  placeholder="默认"
                  className="h-9 w-full rounded-md border border-border px-2 font-mono text-xs"
                />
              </div>
              <div>
                <label htmlFor="custom-acc" className="mb-1 block font-semibold text-foreground">
                  账号上限
                </label>
                <input
                  id="custom-acc"
                  type="number"
                  min={1}
                  value={customAccounts}
                  onChange={(e) => setCustomAccounts(e.target.value)}
                  placeholder="默认"
                  className="h-9 w-full rounded-md border border-border px-2 font-mono text-xs"
                />
              </div>
              <div>
                <label htmlFor="custom-pub" className="mb-1 block font-semibold text-foreground">
                  发帖上限
                </label>
                <input
                  id="custom-pub"
                  type="number"
                  min={1}
                  value={customPublish}
                  onChange={(e) => setCustomPublish(e.target.value)}
                  placeholder="默认"
                  className="h-9 w-full rounded-md border border-border px-2 font-mono text-xs"
                />
              </div>
            </div>
          </div>

          <div className="flex items-center justify-between gap-2 border-t border-border pt-3">
            <Button variant="ghost" size="sm" onClick={() => void handleResetOverrides()} disabled={saving}>
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              恢复默认
            </Button>
            <Button size="sm" onClick={() => void handleSavePolicy()} disabled={saving}>
              <Save className="h-3.5 w-3.5" aria-hidden="true" />
              {saving ? "保存中…" : "保存策略"}
            </Button>
          </div>
        </section>
      </div>

      {/* SaaS Plan Tier Selector */}
      <section aria-label="套餐方案选择" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-foreground">套餐方案与升级</h2>
            <p className="text-xs text-muted-foreground">
              随时升级或切换计费周期，新配额立即生效并写入全站审计日志
            </p>
          </div>

          <div className="inline-flex rounded-md border border-border bg-white p-1 text-xs shadow-sm">
            <button
              type="button"
              onClick={() => setViewCycle("monthly")}
              className={`rounded px-3 py-1 font-semibold transition ${
                viewCycle === "monthly"
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              按月付费
            </button>
            <button
              type="button"
              onClick={() => setViewCycle("yearly")}
              className={`rounded px-3 py-1 font-semibold transition ${
                viewCycle === "yearly"
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              按年付费（立省 20%）
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-4">
          {displayPlans.map((plan) => {
            const isCurrent =
              sub?.plan_key === plan.plan_key && sub?.billing_cycle === viewCycle;
            const isSameTier = sub?.plan_key === plan.plan_key;
            const price =
              viewCycle === "yearly" ? plan.yearly_price_usd : plan.monthly_price_usd;
            const isStripeTier =
              plan.plan_key === "pro" || plan.plan_key === "business" || plan.plan_key === "enterprise";

            return (
              <article
                key={plan.plan_key}
                className={`flex flex-col justify-between rounded-lg border bg-white p-6 shadow-sm transition ${
                  isSameTier
                    ? "border-primary ring-1 ring-primary/30"
                    : "border-border hover:border-primary/40"
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-base font-bold text-foreground">{plan.name}</h3>
                    {isSameTier && <Badge tone="default">当前套餐</Badge>}
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">
                    {plan.tagline}
                  </p>

                  <div className="mt-4 flex items-baseline gap-1">
                    <span className="font-mono text-3xl font-bold text-foreground">${price}</span>
                    <span className="text-xs text-muted-foreground">
                      / 月{viewCycle === "yearly" && price > 0 ? "（按年结算）" : ""}
                    </span>
                  </div>

                  <div className="mt-4 grid grid-cols-2 gap-2 rounded-md bg-muted/50 p-3 text-xs">
                    <div>
                      <span className="text-muted-foreground">LLM 额度：</span>
                      <strong className="font-mono">{plan.llm_generations_limit.toLocaleString()}</strong>
                    </div>
                    <div>
                      <span className="text-muted-foreground">账号上限：</span>
                      <strong className="font-mono">{plan.accounts_limit}</strong>
                    </div>
                    <div>
                      <span className="text-muted-foreground">月发帖数：</span>
                      <strong className="font-mono">{plan.published_posts_limit.toLocaleString()}</strong>
                    </div>
                    <div>
                      <span className="text-muted-foreground">成员席位：</span>
                      <strong className="font-mono">{plan.members_limit}</strong>
                    </div>
                  </div>

                  <ul className="mt-4 space-y-2 text-xs text-foreground">
                    {plan.features.map((f) => (
                      <li key={f} className="flex items-start gap-2">
                        <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" aria-hidden="true" />
                        <span>{f}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="mt-6 space-y-2 border-t border-border pt-4">
                  <Button
                    variant={isCurrent ? "outline" : "default"}
                    size="sm"
                    className="w-full"
                    disabled={isCurrent || saving}
                    onClick={() => setConfirmPlan(plan)}
                  >
                    {isCurrent
                      ? "当前生效方案"
                      : isSameTier
                        ? `切换为${viewCycle === "yearly" ? "年付" : "月付"}`
                        : `切换至 ${plan.name}`}
                  </Button>
                  {isStripeTier && !isCurrent && (
                    <Button
                      variant="outline"
                      size="sm"
                      className="w-full"
                      disabled={checkoutBusy !== null}
                      onClick={() =>
                        void handleStripeCheckout(plan.plan_key as "pro" | "business" | "enterprise")
                      }
                    >
                      <CreditCard className="mr-1.5 h-3.5 w-3.5" />
                      {checkoutBusy === plan.plan_key ? "生成 Stripe 会话…" : "Stripe 在线订阅"}
                    </Button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      </section>

      <ConfirmDialog
        open={Boolean(confirmPlan)}
        onOpenChange={(open) => {
          if (!open) setConfirmPlan(null);
        }}
        title={`确认切换套餐至「${confirmPlan?.name ?? ""}」？`}
        description={
          confirmPlan
            ? `计费周期将设为${viewCycle === "yearly" ? "年付" : "月付"}（$${
                viewCycle === "yearly" ? confirmPlan.yearly_price_usd : confirmPlan.monthly_price_usd
              }/月），配额上限（LLM ${confirmPlan.llm_generations_limit.toLocaleString()} 次/月、账号 ${
                confirmPlan.accounts_limit
              } 个）将立即生效并记录审计日志。`
            : ""
        }
        confirmLabel="确认切换"
        loading={saving}
        onConfirm={() => void handleConfirmSwitchPlan()}
      />
    </main>
  );
}
