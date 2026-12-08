"use client";

import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertOctagon,
  Building2,
  Flag,
  Headphones,
  KeyRound,
  Lock,
  LogOut,
  Play,
  RefreshCw,
  RotateCcw,
  Server,
  ShieldAlert,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  fetchPlatformJobsHealth,
  fetchPlatformMetrics,
  fetchPlatformOverview,
  fetchPlatformTenants,
  PlatformAdminCreds,
  retryPlatformJob,
  updatePlatformFeatureFlags,
  updatePlatformKillSwitch,
  updatePlatformTenantStatus,
  verifyPlatformSupportAccess,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";

const STORAGE_KEY_ADMIN = "threads_platform_admin_key";
const STORAGE_KEY_EMAIL = "threads_platform_staff_email";

function fmtTime(iso: string | null | undefined) {
  if (!iso) return "-";
  return new Date(iso).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export default function PlatformOpsView() {
  const queryClient = useQueryClient();
  const { t } = useLocale();

  const [creds, setCreds] = useState<PlatformAdminCreds | null>(null);
  const [keyInput, setKeyInput] = useState("");
  const [emailInput, setEmailInput] = useState("ops@platform.internal");

  const [killReason, setKillReason] = useState("");
  const [updatingKill, setUpdatingKill] = useState(false);

  const [newFlagName, setNewFlagName] = useState("");
  const [updatingFlags, setUpdatingFlags] = useState(false);

  const [supportBanner, setSupportBanner] = useState<string | null>(null);
  const [showMetrics, setShowMetrics] = useState(false);
  const [metricsText, setMetricsText] = useState<string>("");
  const [loadingMetrics, setLoadingMetrics] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const savedKey = sessionStorage.getItem(STORAGE_KEY_ADMIN) || "";
    const savedEmail = sessionStorage.getItem(STORAGE_KEY_EMAIL) || "ops@platform.internal";
    setEmailInput(savedEmail);
    if (savedKey) {
      setCreds({ adminKey: savedKey, staffEmail: savedEmail });
    }
  }, []);

  const enabled = Boolean(creds?.adminKey);

  const overviewQuery = useQuery({
    queryKey: ["platform-overview", creds?.adminKey],
    queryFn: () => fetchPlatformOverview(creds!),
    enabled,
    retry: false,
    staleTime: 15_000,
  });

  const tenantsQuery = useQuery({
    queryKey: ["platform-tenants", creds?.adminKey],
    queryFn: () => fetchPlatformTenants(creds!),
    enabled: enabled && overviewQuery.isSuccess,
    retry: false,
    staleTime: 15_000,
  });

  const jobsQuery = useQuery({
    queryKey: ["platform-jobs", creds?.adminKey],
    queryFn: () => fetchPlatformJobsHealth(creds!, 25),
    enabled: enabled && overviewQuery.isSuccess,
    retry: false,
    staleTime: 15_000,
  });

  const handleUnlock = (e: React.FormEvent) => {
    e.preventDefault();
    const k = keyInput.trim();
    const em = emailInput.trim() || "ops@platform.internal";
    if (!k) return;
    sessionStorage.setItem(STORAGE_KEY_ADMIN, k);
    sessionStorage.setItem(STORAGE_KEY_EMAIL, em);
    setCreds({ adminKey: k, staffEmail: em });
    setKeyInput("");
  };

  const handleLock = () => {
    sessionStorage.removeItem(STORAGE_KEY_ADMIN);
    setCreds(null);
    setSupportBanner(null);
    setMetricsText("");
    queryClient.removeQueries({ queryKey: ["platform-overview"] });
    queryClient.removeQueries({ queryKey: ["platform-tenants"] });
    queryClient.removeQueries({ queryKey: ["platform-jobs"] });
  };

  const handleToggleKillSwitch = async (nextEnabled: boolean) => {
    if (!creds) return;
    setUpdatingKill(true);
    try {
      await updatePlatformKillSwitch(creds, {
        enabled: nextEnabled,
        reason: killReason.trim() || (nextEnabled ? "Platform emergency halt" : "Resume normal operations"),
      });
      await queryClient.invalidateQueries({ queryKey: ["platform-overview"] });
      toast.success(
        nextEnabled
          ? t("已触发全局发布急停！全平台发布任务立即阻断", "Global Publish Kill Switch ENABLED")
          : t("已解除全局发布急停，恢复正常调度", "Global Publish Kill Switch disabled"),
      );
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setUpdatingKill(false);
    }
  };

  const handleToggleFlag = async (flagName: string, currentVal: boolean) => {
    if (!creds || !overviewQuery.data) return;
    setUpdatingFlags(true);
    try {
      const next = { ...overviewQuery.data.feature_flags, [flagName]: !currentVal };
      await updatePlatformFeatureFlags(creds, next);
      await queryClient.invalidateQueries({ queryKey: ["platform-overview"] });
      toast.success(t(`已更新特性开关 ${flagName}`, `Updated flag ${flagName}`));
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setUpdatingFlags(false);
    }
  };

  const handleAddFlag = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!creds || !overviewQuery.data) return;
    const clean = newFlagName.trim().toLowerCase().replace(/[^a-z0-9_.\-]/g, "_");
    if (!clean) return;
    setUpdatingFlags(true);
    try {
      const next = { ...overviewQuery.data.feature_flags, [clean]: true };
      await updatePlatformFeatureFlags(creds, next);
      setNewFlagName("");
      await queryClient.invalidateQueries({ queryKey: ["platform-overview"] });
      toast.success(t(`已新增特性开关 ${clean}`, `Added feature flag ${clean}`));
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setUpdatingFlags(false);
    }
  };

  const handleTenantStatus = async (tenantId: string, nextStatus: "ACTIVE" | "SUSPENDED") => {
    if (!creds) return;
    try {
      await updatePlatformTenantStatus(creds, tenantId, {
        status: nextStatus,
        reason: nextStatus === "SUSPENDED" ? "Suspended by platform admin" : "Reactivated by platform admin",
      });
      await queryClient.invalidateQueries({ queryKey: ["platform-tenants"] });
      toast.success(t(`租户状态已变更为 ${nextStatus}`, `Tenant status updated to ${nextStatus}`));
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  const handleVerifySupportAccess = async (tenantId: string) => {
    if (!creds) return;
    try {
      const res = await verifyPlatformSupportAccess(creds, tenantId);
      setSupportBanner(res.impersonation_banner);
      toast.success(t("限时客服授权校验通过，已写入租户审计日志", "Support grant verified & audited"));
    } catch (err) {
      setSupportBanner(null);
      toast.error(errorMessage(err));
    }
  };

  const handleRetryJob = async (jobId: string) => {
    if (!creds) return;
    try {
      await retryPlatformJob(creds, jobId);
      await queryClient.invalidateQueries({ queryKey: ["platform-jobs"] });
      await queryClient.invalidateQueries({ queryKey: ["platform-overview"] });
      toast.success(t(`已重新入队任务 ${jobId}`, `Job ${jobId} requeued`));
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  const handleLoadMetrics = async () => {
    if (!creds) return;
    setShowMetrics(true);
    setLoadingMetrics(true);
    try {
      const raw = await fetchPlatformMetrics(creds);
      setMetricsText(raw);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setLoadingMetrics(false);
    }
  };

  if (!creds || overviewQuery.isError) {
    return (
      <div className="mx-auto max-w-md space-y-5 py-8">
        <div className="rounded-lg border border-border bg-card p-6 shadow-xs">
          <div className="flex items-center gap-2.5">
            <span className="flex h-10 w-10 items-center justify-center rounded-md bg-primary/10 text-primary">
              <Lock className="h-5 w-5" />
            </span>
            <div>
              <h1 className="text-base font-bold text-foreground">
                {t("平台运营后台（独立鉴权）", "Platform Operations Console")}
              </h1>
              <p className="text-xs text-muted-foreground">
                {t("独立于租户会话，需携带 PLATFORM_ADMIN_SECRET 解锁", "Isolated from tenant auth; requires PLATFORM_ADMIN_SECRET")}
              </p>
            </div>
          </div>

          {overviewQuery.isError && (
            <div className="mt-4 rounded-md border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
              <p className="font-semibold">{t("鉴权未通过或后台未启用", "Authentication failed")}</p>
              <p className="mt-1">{errorMessage(overviewQuery.error)}</p>
              <p className="mt-1.5 text-[11px] opacity-80">
                {t(
                  "提示：请在后端 .env 配置 PLATFORM_ADMIN_SECRET 后重启后端服务。",
                  "Tip: Set PLATFORM_ADMIN_SECRET in backend .env to enable platform ops.",
                )}
              </p>
            </div>
          )}

          <form onSubmit={handleUnlock} className="mt-4 space-y-3 text-xs">
            <div>
              <label className="mb-1 block font-semibold">
                {t("平台运营人员邮箱 (X-Platform-Staff-Email)", "Staff Email")}
              </label>
              <input
                type="email"
                value={emailInput}
                onChange={(e) => setEmailInput(e.target.value)}
                placeholder="ops@platform.internal"
                className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                required
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold">
                {t("平台管理员密钥 (X-Platform-Admin-Key)", "Platform Admin Key")} *
              </label>
              <input
                type="password"
                value={keyInput}
                onChange={(e) => setKeyInput(e.target.value)}
                placeholder="PLATFORM_ADMIN_SECRET"
                className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                required
              />
            </div>
            <Button type="submit" className="w-full">
              <KeyRound className="mr-1.5 h-4 w-4" />
              {t("解锁平台运营后台", "Unlock Platform Console")}
            </Button>
          </form>
        </div>
      </div>
    );
  }

  const overview = overviewQuery.data;
  const killOn = Boolean(overview?.kill_switch?.enabled);
  const tenants = tenantsQuery.data ?? [];
  const jobs = jobsQuery.data;
  const flagEntries = Object.entries(overview?.feature_flags ?? {});

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-foreground">
              {t("平台运营与全局风控控制台", "Platform Ops & Global Risk Console")}
            </h1>
            <Badge tone="info">{creds.staffEmail}</Badge>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "仅展示脱敏聚合元数据、全局发布急停、特性开关与任务队列健康度（默认零租户正文权限）。",
              "Metadata-only global control plane: kill switch, feature flags, tenant lifecycle, queue health & Prometheus metrics.",
            )}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              void overviewQuery.refetch();
              void tenantsQuery.refetch();
              void jobsQuery.refetch();
            }}
          >
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            {t("刷新", "Refresh")}
          </Button>
          <Button variant="outline" size="sm" onClick={handleLock}>
            <LogOut className="mr-1.5 h-3.5 w-3.5" />
            {t("锁定退出", "Lock")}
          </Button>
        </div>
      </div>

      {/* Impersonation Support Banner (if verified) */}
      {supportBanner && (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-amber-400 bg-amber-50 px-4 py-3 text-xs font-semibold text-amber-900 dark:border-amber-800 dark:bg-amber-950/50 dark:text-amber-200">
          <span className="flex items-center gap-2">
            <Headphones className="h-4 w-4 shrink-0" />
            {supportBanner}
          </span>
          <button type="button" onClick={() => setSupportBanner(null)} className="underline">
            {t("关闭提示", "Dismiss")}
          </button>
        </div>
      )}

      {/* Global Publish Kill Switch */}
      <div
        className={`rounded-lg border p-5 shadow-xs ${
          killOn
            ? "border-rose-400 bg-rose-50/70 dark:border-rose-800 dark:bg-rose-950/30"
            : "border-emerald-300 bg-emerald-50/50 dark:border-emerald-900 dark:bg-emerald-950/20"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            {killOn ? (
              <AlertOctagon className="mt-0.5 h-6 w-6 shrink-0 text-rose-600" />
            ) : (
              <ShieldCheck className="mt-0.5 h-6 w-6 shrink-0 text-emerald-600" />
            )}
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-foreground">
                  {t("全局发布急停开关 (Global Publish Kill Switch)", "Global Publish Kill Switch")}
                </h2>
                <Badge tone={killOn ? "danger" : "success"}>
                  {killOn ? t("已熔断停发", "HALTED") : t("正常运行", "NORMAL")}
                </Badge>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                {killOn
                  ? `${t("当前急停原因：", "Reason: ")}${overview?.kill_switch?.reason || "-"} (${overview?.kill_switch?.updated_by || "-"})`
                  : t(
                      "Meta Threads 接口大面积故障或风控告警时，可一键阻断全平台所有发帖任务执行与调度入队。",
                      "Immediately halts all outbound publishing execution and scheduling across every tenant.",
                    )}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              value={killReason}
              onChange={(e) => setKillReason(e.target.value)}
              placeholder={t("急停 / 恢复原因（写入审计）", "Reason (optional)")}
              className="h-9 w-56 rounded-md border border-border bg-background px-3 text-xs"
            />
            {killOn ? (
              <Button
                variant="default"
                size="sm"
                disabled={updatingKill}
                onClick={() => void handleToggleKillSwitch(false)}
              >
                <Play className="mr-1.5 h-3.5 w-3.5" />
                {t("解除急停，恢复发布", "Resume Publishing")}
              </Button>
            ) : (
              <Button
                variant="destructive"
                size="sm"
                disabled={updatingKill}
                onClick={() => void handleToggleKillSwitch(true)}
              >
                <ShieldAlert className="mr-1.5 h-3.5 w-3.5" />
                {t("触发全局停发急停", "Activate Kill Switch")}
              </Button>
            )}
          </div>
        </div>
      </div>

      {/* KPI Row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="rounded-lg border border-border bg-card p-4 shadow-xs">
          <p className="text-xs text-muted-foreground">{t("租户组织", "Organizations")}</p>
          <p className="mt-1 font-mono text-2xl font-bold">{overview?.organizations_count ?? 0}</p>
        </div>
        <div className="rounded-lg border border-border bg-card p-4 shadow-xs">
          <p className="text-xs text-muted-foreground">{t("隔离工作区", "Workspaces")}</p>
          <p className="mt-1 font-mono text-2xl font-bold">{overview?.workspaces_count ?? 0}</p>
        </div>
        <div className="rounded-lg border border-border bg-card p-4 shadow-xs">
          <p className="text-xs text-muted-foreground">{t("已连接 Threads 账号", "Connected Accounts")}</p>
          <p className="mt-1 font-mono text-2xl font-bold">{overview?.connected_accounts_count ?? 0}</p>
        </div>
        <div className="rounded-lg border border-border bg-card p-4 shadow-xs">
          <p className="text-xs text-muted-foreground">{t("Outbox 待派发 / 失败任务", "Outbox / Failed Jobs")}</p>
          <p className="mt-1 font-mono text-2xl font-bold">
            {overview?.outbox_pending_count ?? 0} / {overview?.jobs_by_status?.FAILED ?? 0}
          </p>
        </div>
        <div className="rounded-lg border border-border bg-card p-4 shadow-xs">
          <p className="text-xs text-muted-foreground">{t("全平台 LLM 消耗", "Total LLM Spend")}</p>
          <p className="mt-1 font-mono text-xl font-bold">${(overview?.total_llm_cost_usd ?? 0).toFixed(4)}</p>
          <p className="text-[11px] text-muted-foreground">
            {(overview?.total_llm_tokens ?? 0).toLocaleString()} tokens
          </p>
        </div>
      </div>

      {/* Tenants Metadata Table */}
      <div className="rounded-lg border border-border bg-card shadow-xs">
        <div className="flex items-center justify-between border-b border-border px-5 py-3">
          <h2 className="flex items-center gap-2 text-sm font-bold text-foreground">
            <Building2 className="h-4 w-4 text-primary" />
            {t("租户组织元数据清单（零私密内容）", "Tenants Metadata Directory")} ({tenants.length})
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border bg-muted/50 text-muted-foreground">
              <tr>
                <th className="px-4 py-2.5 font-semibold">{t("组织 / Slug", "Org / Slug")}</th>
                <th className="px-4 py-2.5 font-semibold">{t("状态", "Status")}</th>
                <th className="px-4 py-2.5 font-semibold">{t("套餐", "Plan")}</th>
                <th className="px-4 py-2.5 font-semibold">{t("工作区 / 账号", "WS / Accounts")}</th>
                <th className="px-4 py-2.5 font-semibold">{t("演练模式", "Dry-Run")}</th>
                <th className="px-4 py-2.5 text-right font-semibold">{t("运营操作", "Actions")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {tenants.map((ten) => (
                <tr key={ten.id}>
                  <td className="px-4 py-2.5">
                    <p className="font-semibold text-foreground">{ten.name}</p>
                    <p className="font-mono text-[11px] text-muted-foreground">{ten.slug}</p>
                  </td>
                  <td className="px-4 py-2.5">
                    <Badge
                      tone={
                        ten.status === "ACTIVE"
                          ? "success"
                          : ten.status === "SUSPENDED"
                            ? "warning"
                            : "danger"
                      }
                    >
                      {ten.status}
                    </Badge>
                  </td>
                  <td className="px-4 py-2.5 font-mono">
                    {ten.plan_key} ({ten.subscription_status})
                  </td>
                  <td className="px-4 py-2.5 font-mono">
                    {ten.workspaces_count} / {ten.accounts_count}
                  </td>
                  <td className="px-4 py-2.5">
                    <Badge tone={ten.dry_run_mode ? "muted" : "info"}>
                      {ten.dry_run_mode ? "DRY_RUN" : "LIVE"}
                    </Badge>
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <div className="inline-flex items-center gap-1.5">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => void handleVerifySupportAccess(ten.id)}
                      >
                        <Headphones className="mr-1 h-3 w-3" />
                        {t("校验客服授权", "Verify Support")}
                      </Button>
                      {ten.status === "ACTIVE" ? (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => void handleTenantStatus(ten.id, "SUSPENDED")}
                        >
                          {t("暂停", "Suspend")}
                        </Button>
                      ) : ten.status === "SUSPENDED" ? (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => void handleTenantStatus(ten.id, "ACTIVE")}
                        >
                          {t("恢复", "Activate")}
                        </Button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Feature Flags & Queue Health */}
      <div className="grid gap-6 lg:grid-cols-5">
        <div className="rounded-lg border border-border bg-card p-5 shadow-xs lg:col-span-2">
          <h2 className="flex items-center gap-2 border-b border-border pb-3 text-sm font-bold">
            <Flag className="h-4 w-4 text-primary" />
            {t("全局特性开关 (Feature Flags)", "Feature Flags")}
          </h2>
          <div className="mt-3 space-y-2 text-xs">
            {flagEntries.length === 0 ? (
              <p className="py-3 text-muted-foreground">{t("暂无特性开关", "No flags configured")}</p>
            ) : (
              flagEntries.map(([name, val]) => (
                <div
                  key={name}
                  className="flex items-center justify-between rounded-md border border-border bg-background/60 px-3 py-2"
                >
                  <span className="font-mono font-medium text-foreground">{name}</span>
                  <Button
                    size="sm"
                    variant={val ? "default" : "outline"}
                    disabled={updatingFlags}
                    onClick={() => void handleToggleFlag(name, val)}
                  >
                    {val ? "ON" : "OFF"}
                  </Button>
                </div>
              ))
            )}
          </div>
          <form onSubmit={(e) => void handleAddFlag(e)} className="mt-4 flex gap-2">
            <input
              value={newFlagName}
              onChange={(e) => setNewFlagName(e.target.value)}
              placeholder="enable_video_carousel"
              className="h-8 flex-1 rounded-md border border-border bg-background px-2.5 font-mono text-xs"
            />
            <Button type="submit" size="sm" variant="outline" disabled={updatingFlags}>
              {t("添加", "Add")}
            </Button>
          </form>
        </div>

        <div className="rounded-lg border border-border bg-card p-5 shadow-xs lg:col-span-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
            <h2 className="flex items-center gap-2 text-sm font-bold">
              <Server className="h-4 w-4 text-primary" />
              {t("异步任务队列健康度与失败重试", "Async Queue Health & Failed Job Retry")}
            </h2>
            <div className="flex flex-wrap gap-1.5 text-[11px]">
              {Object.entries(jobs?.counts ?? {}).map(([st, cnt]) => (
                <Badge key={st} tone={st === "FAILED" ? "danger" : st === "SUCCEEDED" ? "success" : "muted"}>
                  {st}: {cnt}
                </Badge>
              ))}
            </div>
          </div>

          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/50 text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-semibold">{t("任务类型 / ID", "Job Type / ID")}</th>
                  <th className="px-3 py-2 font-semibold">{t("错误摘要", "Error")}</th>
                  <th className="px-3 py-2 font-semibold">{t("时间", "Updated")}</th>
                  <th className="px-3 py-2 text-right font-semibold">{t("操作", "Action")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {!jobs || jobs.recent_failed.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="px-3 py-8 text-center text-muted-foreground">
                      <Activity className="mx-auto mb-1 h-4 w-4 text-emerald-500" />
                      {t("当前无失败任务，异步队列运行健康", "No failed jobs — queue is healthy")}
                    </td>
                  </tr>
                ) : (
                  jobs.recent_failed.map((j) => (
                    <tr key={j.id}>
                      <td className="px-3 py-2">
                        <p className="font-mono font-semibold text-foreground">{j.job_type}</p>
                        <p className="font-mono text-[10px] text-muted-foreground">
                          {j.id.slice(0, 12)}… · try #{j.attempts}
                        </p>
                      </td>
                      <td className="max-w-xs truncate px-3 py-2 text-rose-600 dark:text-rose-400">
                        {j.error_message || "-"}
                      </td>
                      <td className="px-3 py-2 font-mono text-muted-foreground">{fmtTime(j.updated_at)}</td>
                      <td className="px-3 py-2 text-right">
                        <Button size="sm" variant="outline" onClick={() => void handleRetryJob(j.id)}>
                          <RotateCcw className="mr-1 h-3 w-3" />
                          {t("重试", "Retry")}
                        </Button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Prometheus Metrics Viewer */}
      <div className="rounded-lg border border-border bg-card p-5 shadow-xs">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-bold text-foreground">
            <Terminal className="h-4 w-4 text-primary" />
            {t("Prometheus 实时监控指标 (/api/v1/platform/metrics)", "Prometheus Metrics Endpoint")}
          </h2>
          <Button size="sm" variant="outline" onClick={() => void handleLoadMetrics()} disabled={loadingMetrics}>
            <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${loadingMetrics ? "animate-spin" : ""}`} />
            {showMetrics ? t("刷新指标", "Refresh Metrics") : t("拉取实时指标", "Load Metrics")}
          </Button>
        </div>
        {showMetrics && (
          <pre className="mt-3 max-h-72 overflow-auto rounded-md bg-slate-950 p-3 font-mono text-[11px] text-emerald-300">
            {metricsText || (loadingMetrics ? "Loading..." : "# Empty")}
          </pre>
        )}
      </div>
    </div>
  );
}
