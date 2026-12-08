"use client";

import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Cpu,
  DollarSign,
  FileCode2,
  KeyRound,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  createPromptTemplate,
  fetchLlmGatewayConfig,
  fetchLlmUsage,
  fetchPromptTemplates,
  LlmProviderKey,
  updateLlmGatewayConfig,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";

const PROVIDERS: Array<{ key: LlmProviderKey; label: string; region: string }> = [
  { key: "openai", label: "OpenAI", region: "US" },
  { key: "anthropic", label: "Anthropic Claude", region: "US" },
  { key: "azure", label: "Azure OpenAI", region: "US / EU" },
  { key: "deepseek", label: "DeepSeek", region: "CN / Global" },
  { key: "mock", label: "Rule-Based Mock", region: "Local" },
];

function fmtTime(iso: string) {
  return new Date(iso).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export default function LlmGatewayView() {
  const queryClient = useQueryClient();
  const { t } = useLocale();
  const [usageDays, setUsageDays] = useState<7 | 30 | 90>(30);
  const [savingConfig, setSavingConfig] = useState(false);

  // Gateway form state
  const [provider, setProvider] = useState<LlmProviderKey>("deepseek");
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [fallbackProvider, setFallbackProvider] = useState<string>("");
  const [fallbackModel, setFallbackModel] = useState("");
  const [useByok, setUseByok] = useState(false);
  const [byokApiKey, setByokApiKey] = useState("");
  const [dailyTokenLimit, setDailyTokenLimit] = useState("");
  const [monthlyBudgetUsd, setMonthlyBudgetUsd] = useState("");

  // Prompt template creator state
  const [tplKey, setTplKey] = useState("draft_generation");
  const [tplDescription, setTplDescription] = useState("");
  const [tplBody, setTplBody] = useState("");
  const [creatingTpl, setCreatingTpl] = useState(false);
  const [expandedTplId, setExpandedTplId] = useState<string | null>(null);

  const {
    data: config,
    isLoading: configLoading,
    refetch: refetchConfig,
  } = useQuery({
    queryKey: ["llm-gateway-config"],
    queryFn: () => fetchLlmGatewayConfig(),
    staleTime: 20_000,
  });

  const {
    data: usage,
    isFetching: usageFetching,
    refetch: refetchUsage,
  } = useQuery({
    queryKey: ["llm-gateway-usage", usageDays],
    queryFn: () => fetchLlmUsage(usageDays),
    staleTime: 20_000,
  });

  const {
    data: templates = [],
    refetch: refetchTemplates,
  } = useQuery({
    queryKey: ["prompt-templates"],
    queryFn: () => fetchPromptTemplates(),
    staleTime: 20_000,
  });

  useEffect(() => {
    if (!config) return;
    setProvider(config.provider);
    setModel(config.model);
    setBaseUrl(config.base_url);
    setFallbackProvider(config.fallback_provider ?? "");
    setFallbackModel(config.fallback_model ?? "");
    setUseByok(config.use_byok);
    setDailyTokenLimit(config.daily_token_limit ? String(config.daily_token_limit) : "");
    setMonthlyBudgetUsd(config.monthly_budget_usd ? String(config.monthly_budget_usd) : "");
  }, [config]);

  const handleProviderSelect = (next: LlmProviderKey) => {
    setProvider(next);
    const meta = config?.available_providers?.[next];
    if (meta) {
      setModel(meta.model);
      setBaseUrl(meta.base_url);
    }
  };

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingConfig(true);
    try {
      const parsedTokens = dailyTokenLimit.trim() ? Math.round(Number(dailyTokenLimit)) : null;
      const parsedBudget = monthlyBudgetUsd.trim() ? Number(monthlyBudgetUsd) : null;
      await updateLlmGatewayConfig({
        provider,
        model: model.trim(),
        base_url: baseUrl.trim(),
        fallback_provider: fallbackProvider ? (fallbackProvider as LlmProviderKey) : null,
        fallback_model: fallbackModel.trim() || null,
        use_byok: useByok,
        byok_api_key: byokApiKey.trim() || null,
        daily_token_limit: parsedTokens && Number.isFinite(parsedTokens) ? parsedTokens : null,
        monthly_budget_usd: parsedBudget && Number.isFinite(parsedBudget) ? parsedBudget : null,
      });
      setByokApiKey("");
      await queryClient.invalidateQueries({ queryKey: ["llm-gateway-config"] });
      toast.success(t("LLM 网关与预算策略已保存", "LLM gateway routing & budget saved"));
    } catch (err) {
      toast.error(t(`保存失败：${errorMessage(err)}`, `Save failed: ${errorMessage(err)}`));
    } finally {
      setSavingConfig(false);
    }
  };

  const handleCreateTemplate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (tplBody.trim().length < 20) {
      toast.error(t("提示词正文至少需要 20 个字符", "Prompt body must be at least 20 characters"));
      return;
    }
    setCreatingTpl(true);
    try {
      const created = await createPromptTemplate({
        key: tplKey.trim().toLowerCase(),
        body: tplBody.trim(),
        description: tplDescription.trim(),
        is_active: true,
      });
      setTplBody("");
      setTplDescription("");
      await queryClient.invalidateQueries({ queryKey: ["prompt-templates"] });
      toast.success(
        t(
          `已发布提示词模板 ${created.key} v${created.version}`,
          `Published prompt template ${created.key} v${created.version}`,
        ),
      );
    } catch (err) {
      toast.error(t(`发布失败：${errorMessage(err)}`, `Publish failed: ${errorMessage(err)}`));
    } finally {
      setCreatingTpl(false);
    }
  };

  const activeMeta = config?.available_providers?.[provider];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-foreground">
            {t("LLM 网关、BYOK 与提示词版本管理", "LLM Gateway, BYOK & Prompt Versions")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "按租户配置海外合规模型（OpenAI / Anthropic / Azure / DeepSeek）、企业自带密钥（BYOK）、日/月预算熔断与提示词模板版本。",
              "Configure regional LLM providers, encrypted BYOK keys, token/USD budget caps, and versioned prompt templates.",
            )}
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => {
            void refetchConfig();
            void refetchUsage();
            void refetchTemplates();
          }}
        >
          <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${usageFetching ? "animate-spin" : ""}`} />
          {t("刷新", "Refresh")}
        </Button>
      </div>

      {/* Usage KPI Summary */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-1.5 text-sm font-semibold text-foreground">
            <Activity className="h-4 w-4 text-primary" aria-hidden="true" />
            {t("租户 LLM 实时计量统计", "Tenant LLM Metering")}
          </h2>
          <div className="flex items-center gap-1 rounded-md border border-border bg-card p-0.5 text-xs">
            {([7, 30, 90] as const).map((d) => (
              <button
                key={d}
                type="button"
                onClick={() => setUsageDays(d)}
                className={`rounded px-2.5 py-1 font-medium transition ${
                  usageDays === d ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {d}d
              </button>
            ))}
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-lg border border-border bg-card p-4 shadow-xs">
            <p className="text-xs text-muted-foreground">{t("累计请求次数", "Total Requests")}</p>
            <p className="mt-1 font-mono text-2xl font-bold text-foreground">
              {(usage?.total_requests ?? 0).toLocaleString()}
            </p>
            <p className="mt-1 text-[11px] text-muted-foreground">
              {t(`近 ${usageDays} 天`, `Last ${usageDays} days`)}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-4 shadow-xs">
            <p className="text-xs text-muted-foreground">{t("累计 Token 消耗", "Total Tokens")}</p>
            <p className="mt-1 font-mono text-2xl font-bold text-foreground">
              {(usage?.total_tokens ?? 0).toLocaleString()}
            </p>
            <p className="mt-1 text-[11px] text-muted-foreground">
              {config?.daily_token_limit
                ? t(`日上限 ${config.daily_token_limit.toLocaleString()}`, `Daily cap ${config.daily_token_limit.toLocaleString()}`)
                : t("未设置日上限", "No daily cap")}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-4 shadow-xs">
            <p className="flex items-center gap-1 text-xs text-muted-foreground">
              <DollarSign className="h-3.5 w-3.5" aria-hidden="true" />
              {t("预估费用 (USD)", "Estimated Spend (USD)")}
            </p>
            <p className="mt-1 font-mono text-2xl font-bold text-foreground">
              ${(usage?.total_cost_usd ?? 0).toFixed(4)}
            </p>
            <p className="mt-1 text-[11px] text-muted-foreground">
              {config?.monthly_budget_usd
                ? t(`月预算上限 $${config.monthly_budget_usd}`, `Monthly budget $${config.monthly_budget_usd}`)
                : t("未设置月预算上限", "No monthly cap")}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-4 shadow-xs">
            <p className="text-xs text-muted-foreground">{t("BYOK 自带密钥调用", "BYOK Calls")}</p>
            <p className="mt-1 font-mono text-2xl font-bold text-foreground">
              {(usage?.byok_requests ?? 0).toLocaleString()}
            </p>
            <p className="mt-1 text-[11px] text-muted-foreground">
              {config?.use_byok
                ? t("当前已启用 BYOK 路由", "BYOK active")
                : t("当前使用平台托管密钥", "Using platform key")}
            </p>
          </div>
        </div>

        {usage && usage.breakdown.length > 0 && (
          <div className="overflow-x-auto rounded-lg border border-border bg-card shadow-xs">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/50 text-muted-foreground">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">{t("供应商 / 模型", "Provider / Model")}</th>
                  <th className="px-4 py-2.5 text-right font-semibold">{t("请求数", "Requests")}</th>
                  <th className="px-4 py-2.5 text-right font-semibold">Tokens</th>
                  <th className="px-4 py-2.5 text-right font-semibold">{t("预估费用", "Est. Cost")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {usage.breakdown.map((row) => (
                  <tr key={`${row.provider}/${row.model}`}>
                    <td className="px-4 py-2.5 font-mono font-medium text-foreground">
                      {row.provider} / {row.model}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono">{row.requests.toLocaleString()}</td>
                    <td className="px-4 py-2.5 text-right font-mono">{row.tokens.toLocaleString()}</td>
                    <td className="px-4 py-2.5 text-right font-mono">${row.cost_usd.toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Main Config Form */}
      <form
        onSubmit={(e) => void handleSaveConfig(e)}
        className="rounded-lg border border-border bg-card p-5 shadow-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <Cpu className="h-4 w-4 text-primary" aria-hidden="true" />
            <h2 className="text-sm font-bold text-foreground">
              {t("模型供应商路由与 BYOK 密钥配置", "Provider Routing & Enterprise BYOK")}
            </h2>
          </div>
          {config?.byok_key_configured && (
            <Badge tone="success" className="text-[11px]">
              <ShieldCheck className="mr-1 h-3 w-3" />
              {t("BYOK 密钥已加密落库", "BYOK Key Encrypted")}
            </Badge>
          )}
        </div>

        {configLoading ? (
          <div className="py-8 text-center text-xs text-muted-foreground">{t("加载配置中…", "Loading…")}</div>
        ) : (
          <div className="mt-4 space-y-5 text-sm">
            <div>
              <label className="mb-2 block text-xs font-semibold text-foreground">
                {t("主供应商选择（支持美区/欧区数据合规）", "Primary Provider")}
              </label>
              <div className="grid gap-2.5 sm:grid-cols-3 lg:grid-cols-5">
                {PROVIDERS.map((p) => {
                  const selected = provider === p.key;
                  const meta = config?.available_providers?.[p.key];
                  return (
                    <button
                      key={p.key}
                      type="button"
                      onClick={() => handleProviderSelect(p.key)}
                      className={`rounded-md border p-3 text-left transition ${
                        selected
                          ? "border-primary bg-primary/5 ring-1 ring-primary"
                          : "border-border bg-background hover:bg-muted/50"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="text-xs font-bold text-foreground">{p.label}</span>
                        <Badge tone="muted" className="px-1.5 py-0 text-[10px]">
                          {meta?.region || p.region}
                        </Badge>
                      </div>
                      <p className="mt-1 truncate font-mono text-[11px] text-muted-foreground">
                        {meta?.model || p.key}
                      </p>
                    </button>
                  );
                })}
              </div>
              {activeMeta && (
                <p className="mt-2 text-xs text-muted-foreground">
                  {t(
                    `参考定价：输入 $${activeMeta.input_per_1m_usd} / 1M tokens · 输出 $${activeMeta.output_per_1m_usd} / 1M tokens`,
                    `Reference pricing: $${activeMeta.input_per_1m_usd} in / $${activeMeta.output_per_1m_usd} out per 1M tokens`,
                  )}
                </p>
              )}
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-semibold">{t("主模型 ID", "Primary Model")} *</label>
                <input
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold">{t("API Base URL", "API Base URL")}</label>
                <input
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder="https://api.openai.com/v1"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                />
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-semibold">
                  {t("故障降级备用供应商 (Fallback)", "Fallback Provider")}
                </label>
                <select
                  value={fallbackProvider}
                  onChange={(e) => setFallbackProvider(e.target.value)}
                  className="h-9 w-full rounded-md border border-border bg-background px-2.5 text-xs"
                >
                  <option value="">{t("不启用自动降级", "Disabled")}</option>
                  {PROVIDERS.map((p) => (
                    <option key={p.key} value={p.key}>
                      {p.label} ({p.region})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold">
                  {t("备用模型 ID", "Fallback Model")}
                </label>
                <input
                  value={fallbackModel}
                  onChange={(e) => setFallbackModel(e.target.value)}
                  placeholder="gpt-4o-mini / claude-3-5-haiku-latest"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                />
              </div>
            </div>

            <div className="rounded-md border border-border bg-muted/30 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-foreground">
                  <input
                    type="checkbox"
                    checked={useByok}
                    onChange={(e) => setUseByok(e.target.checked)}
                    className="h-4 w-4 rounded border-border accent-primary"
                  />
                  <KeyRound className="h-3.5 w-3.5 text-primary" />
                  {t("启用企业自带密钥 (BYOK — Bring Your Own Key)", "Enable Enterprise BYOK")}
                </label>
                <span className="text-[11px] text-muted-foreground">
                  {t("服务端使用 Fernet 加密落库，永不明文回显", "Encrypted at rest via Fernet; never returned in plaintext")}
                </span>
              </div>
              {useByok && (
                <div className="mt-3">
                  <label className="mb-1 block text-xs font-medium text-muted-foreground">
                    {config?.byok_key_configured
                      ? t("更新 BYOK API Key（留空则保留现有加密密钥）", "Rotate BYOK API Key (leave blank to keep current)")
                      : t("输入 BYOK API Key", "Enter BYOK API Key")}
                  </label>
                  <input
                    type="password"
                    value={byokApiKey}
                    onChange={(e) => setByokApiKey(e.target.value)}
                    placeholder="sk-..."
                    className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                  />
                </div>
              )}
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-semibold">
                  {t("每日 Token 消耗上限（熔断保护，留空不限）", "Daily Token Cap (optional)")}
                </label>
                <input
                  type="number"
                  min={100}
                  max={100000000}
                  value={dailyTokenLimit}
                  onChange={(e) => setDailyTokenLimit(e.target.value)}
                  placeholder="500000"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold">
                  {t("每月预估预算上限 USD（留空不限）", "Monthly Budget Cap USD (optional)")}
                </label>
                <input
                  type="number"
                  step="0.01"
                  min={0.01}
                  max={100000}
                  value={monthlyBudgetUsd}
                  onChange={(e) => setMonthlyBudgetUsd(e.target.value)}
                  placeholder="50.00"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                />
              </div>
            </div>

            <div className="flex justify-end">
              <Button type="submit" disabled={savingConfig}>
                <Save className="mr-1.5 h-4 w-4" aria-hidden="true" />
                {savingConfig ? t("保存中…", "Saving…") : t("保存 LLM 网关配置", "Save Gateway Config")}
              </Button>
            </div>
          </div>
        )}
      </form>

      {/* Prompt Template Versioning */}
      <div className="grid gap-6 lg:grid-cols-5">
        <form
          onSubmit={(e) => void handleCreateTemplate(e)}
          className="rounded-lg border border-border bg-card p-5 shadow-xs lg:col-span-2"
        >
          <div className="flex items-center gap-2 border-b border-border pb-3">
            <Sparkles className="h-4 w-4 text-primary" aria-hidden="true" />
            <h2 className="text-sm font-bold text-foreground">
              {t("发布新提示词模板版本", "Publish Prompt Version")}
            </h2>
          </div>

          <div className="mt-4 space-y-3 text-xs">
            <div>
              <label className="mb-1 block font-semibold">{t("模板 Key", "Template Key")} *</label>
              <input
                value={tplKey}
                onChange={(e) => setTplKey(e.target.value)}
                pattern="^[a-z0-9_\-]+$"
                placeholder="draft_generation"
                className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                required
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold">{t("版本说明", "Changelog / Notes")}</label>
              <input
                value={tplDescription}
                onChange={(e) => setTplDescription(e.target.value)}
                placeholder={t("例如：加强去 AI 味口语化约束", "e.g. Stricter anti-AI tone rules")}
                className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold">
                {t("模板正文（≥20字符，版本号自动递增）", "Prompt Body (20+ chars)")} *
              </label>
              <textarea
                rows={7}
                value={tplBody}
                onChange={(e) => setTplBody(e.target.value)}
                placeholder={t(
                  "输入系统提示词模板正文，支持变量占位符如 {{brand_name}}、{{persona_tone}}…",
                  "Write system prompt template body with variables such as {{brand_name}}...",
                )}
                className="w-full rounded-md border border-border bg-background p-3 font-mono text-xs"
                required
              />
            </div>
            <Button type="submit" className="w-full" disabled={creatingTpl}>
              <Plus className="mr-1.5 h-4 w-4" aria-hidden="true" />
              {creatingTpl ? t("发布中…", "Publishing…") : t("发布新版本", "Publish New Version")}
            </Button>
          </div>
        </form>

        <div className="rounded-lg border border-border bg-card p-5 shadow-xs lg:col-span-3">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <div className="flex items-center gap-2">
              <FileCode2 className="h-4 w-4 text-primary" aria-hidden="true" />
              <h2 className="text-sm font-bold text-foreground">
                {t("提示词模板版本库", "Prompt Template Registry")} ({templates.length})
              </h2>
            </div>
          </div>

          {templates.length === 0 ? (
            <div className="py-10 text-center text-xs text-muted-foreground">
              {t(
                "尚未发布自定义提示词模板版本，可在左侧发布首个版本（版本号自动递增）。",
                "No prompt template versions yet. Publish your first version on the left.",
              )}
            </div>
          ) : (
            <div className="mt-3 space-y-2.5">
              {templates.map((tpl) => {
                const expanded = expandedTplId === tpl.id;
                return (
                  <div
                    key={tpl.id}
                    className="rounded-md border border-border bg-background/60 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-bold text-foreground">{tpl.key}</span>
                        <Badge tone="info">v{tpl.version}</Badge>
                        {tpl.is_active && <Badge tone="success">{t("生效中", "Active")}</Badge>}
                        {tpl.tenant_id === null && <Badge tone="muted">{t("平台公共", "Shared")}</Badge>}
                      </div>
                      <div className="flex items-center gap-2 text-muted-foreground">
                        <span>
                          {tpl.created_by} · {fmtTime(tpl.created_at)}
                        </span>
                        <button
                          type="button"
                          onClick={() => setExpandedTplId(expanded ? null : tpl.id)}
                          className="font-medium text-primary hover:underline"
                        >
                          {expanded ? t("收起", "Hide") : t("查看正文", "Inspect")}
                        </button>
                      </div>
                    </div>
                    {tpl.description && (
                      <p className="mt-1 text-muted-foreground">{tpl.description}</p>
                    )}
                    {expanded && (
                      <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap rounded bg-muted p-2.5 font-mono text-[11px] text-foreground">
                        {tpl.body}
                      </pre>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
