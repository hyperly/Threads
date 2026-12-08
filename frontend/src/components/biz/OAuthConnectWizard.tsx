"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import { toast } from "sonner";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  FlaskConical,
  KeyRound,
  Link2,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  AccountItem,
  BrandItem,
  fetchThreadsOAuthStatus,
  mockCompleteThreadsOAuth,
  startThreadsOAuth,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";

const SCOPE_DESCRIPTIONS: Record<string, string> = {
  threads_basic: "读取账号基础资料（@handle、昵称、头像）",
  threads_content_publish: "按排期发布文字与配图帖子",
  threads_manage_insights: "拉取 D1/D3/D7 浏览量、点赞、转发与粉丝数",
  threads_read_replies: "同步帖子下方读者评论至互动收件箱",
  threads_manage_replies: "发送经人工确认的评论回复",
};

const TIMEZONE_PRESETS = [
  { value: "America/New_York", label: "美东 · 纽约 (America/New_York)" },
  { value: "America/Chicago", label: "美中 · 芝加哥 (America/Chicago)" },
  { value: "America/Denver", label: "美山 · 丹佛 (America/Denver)" },
  { value: "America/Los_Angeles", label: "美西 · 洛杉矶 (America/Los_Angeles)" },
  { value: "Europe/London", label: "英国 · 伦敦 (Europe/London)" },
  { value: "Asia/Shanghai", label: "中国 · 北京 (Asia/Shanghai)" },
];

export function OAuthConnectWizard({
  open,
  onOpenChange,
  brands,
  reauthAccount,
  onFallbackManual,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  brands: BrandItem[];
  reauthAccount: AccountItem | null;
  onFallbackManual: () => void;
}) {
  const queryClient = useQueryClient();
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [brandId, setBrandId] = useState("duet-us");
  const [role, setRole] = useState<"日常号" | "PR号">("日常号");
  const [timezone, setTimezone] = useState("America/New_York");
  const [postsPerDay, setPostsPerDay] = useState(1);
  const [windowStart, setWindowStart] = useState("19:00");
  const [windowEnd, setWindowEnd] = useState("21:00");
  const [mockHandle, setMockHandle] = useState("");
  const [mockDisplayName, setMockDisplayName] = useState("");
  const [busy, setBusy] = useState(false);
  const [completedInfo, setCompletedInfo] = useState<{
    handle: string;
    mode: string;
    days: number;
  } | null>(null);

  const { data: preflight, isLoading: preflightLoading } = useQuery({
    queryKey: ["threads-oauth-status"],
    queryFn: () => fetchThreadsOAuthStatus(),
    enabled: open,
    staleTime: 10_000,
  });

  useEffect(() => {
    if (!open) return;
    setStep(1);
    setCompletedInfo(null);
    if (reauthAccount) {
      setBrandId(reauthAccount.brand_id || brands[0]?.brand_id || "duet-us");
      setRole(reauthAccount.role);
      setTimezone(reauthAccount.timezone || "America/New_York");
      setPostsPerDay(reauthAccount.schedule_config?.posts_per_day ?? 1);
      setWindowStart(reauthAccount.schedule_config?.window_start ?? "19:00");
      setWindowEnd(reauthAccount.schedule_config?.window_end ?? "21:00");
      setMockHandle(reauthAccount.handle);
      setMockDisplayName(reauthAccount.display_name);
    } else {
      setBrandId(brands[0]?.brand_id || "duet-us");
      setRole("日常号");
      setTimezone("America/New_York");
      setPostsPerDay(1);
      setWindowStart("19:00");
      setWindowEnd("21:00");
      setMockHandle("");
      setMockDisplayName("");
    }
  }, [open, reauthAccount, brands]);

  const schedulePayload = {
    posts_per_day: Math.max(1, Math.min(20, Number(postsPerDay) || 1)),
    window_start: windowStart,
    window_end: windowEnd,
    randomize_in_window: true,
  };

  const handleStartLiveOAuth = async () => {
    setBusy(true);
    try {
      const res = await startThreadsOAuth({
        account_id: reauthAccount?.id || null,
        brand_id: brandId || null,
        role,
        timezone,
        schedule_config: schedulePayload,
      });
      toast.info("正在跳转至 Meta Threads 官方授权页…");
      window.location.href = res.authorize_url;
    } catch (err) {
      toast.error(`发起 OAuth 授权失败：${errorMessage(err)}`);
      setBusy(false);
    }
  };

  const handleMockComplete = async () => {
    const clean = mockHandle.trim().replace(/^@/, "");
    if (!clean) {
      toast.error("请输入用于演练模拟的 Threads handle");
      return;
    }
    setBusy(true);
    try {
      const res = await mockCompleteThreadsOAuth({
        handle: clean,
        display_name: mockDisplayName.trim() || clean,
        account_id: reauthAccount?.id || null,
        brand_id: brandId || null,
        role,
        timezone,
        schedule_config: schedulePayload,
      });
      setCompletedInfo({
        handle: res.handle,
        mode: res.mode,
        days: res.token_expires_in_days,
      });
      setStep(3);
      await queryClient.invalidateQueries({ queryKey: ["accounts"] });
      await queryClient.invalidateQueries({ queryKey: ["overview"] });
      toast.success(`演练 OAuth 绑定成功：@${res.handle}`);
    } catch (err) {
      toast.error(`模拟绑定失败：${errorMessage(err)}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-[94vw] max-w-2xl -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-lg border border-border bg-white p-6 shadow-md focus:outline-none">
          {/* Header */}
          <div className="flex items-start justify-between gap-3 border-b border-border pb-4">
            <div>
              <Dialog.Title className="flex items-center gap-2 text-base font-bold text-foreground">
                <Link2 className="h-5 w-5 text-primary" aria-hidden="true" />
                {reauthAccount
                  ? `重新 OAuth 授权：@${reauthAccount.handle.replace(/^@/, "")}`
                  : "Threads OAuth 一键授权绑定向导"}
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-xs text-muted-foreground">
                通过 Meta 官方 OAuth 2.0 自动换取 60 天长效令牌并同步主页资料，也可随时切换手动粘贴 Token
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button type="button" aria-label="关闭向导" className="rounded p-1 text-muted-foreground hover:bg-muted">
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>

          {/* Stepper */}
          <div className="mt-4 flex items-center gap-2 text-xs">
            {[
              { n: 1 as const, label: "1. 前置检查与账号预设" },
              { n: 2 as const, label: "2. 确认权限并跳转授权" },
              { n: 3 as const, label: "3. 绑定完成" },
            ].map((s) => (
              <div
                key={s.n}
                className={`flex-1 rounded-md border px-3 py-2 text-center font-semibold transition ${
                  step === s.n
                    ? "border-primary bg-primary/10 text-primary"
                    : step > s.n
                      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                      : "border-border bg-muted/40 text-muted-foreground"
                }`}
              >
                {s.label}
              </div>
            ))}
          </div>

          {/* STEP 1: Preflight & Account Presets */}
          {step === 1 && (
            <div className="mt-5 space-y-4">
              {/* Meta App Preflight Checklist */}
              <div className="rounded-lg border border-border bg-slate-50/70 p-4 space-y-2.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-foreground">Meta 开放平台应用前置检查</span>
                  {preflightLoading ? (
                    <Badge tone="muted">检查中…</Badge>
                  ) : preflight?.ready_for_live_oauth ? (
                    <Badge tone="success">已就绪，可发起真实 OAuth</Badge>
                  ) : (
                    <Badge tone="warning">待补齐 Meta 应用配置</Badge>
                  )}
                </div>

                {preflight && (
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <div className="flex items-center gap-2 rounded-md border border-border bg-white px-3 py-2">
                      {preflight.app_id_configured ? (
                        <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                      ) : (
                        <XCircle className="h-4 w-4 shrink-0 text-rose-500" />
                      )}
                      <span>Threads App ID：{preflight.app_id_configured ? "已配置" : "未配置"}</span>
                    </div>
                    <div className="flex items-center gap-2 rounded-md border border-border bg-white px-3 py-2">
                      {preflight.app_secret_configured ? (
                        <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                      ) : (
                        <XCircle className="h-4 w-4 shrink-0 text-rose-500" />
                      )}
                      <span>Threads App Secret：{preflight.app_secret_configured ? "已加密存储" : "未配置"}</span>
                    </div>
                    <div className="flex items-center gap-2 rounded-md border border-border bg-white px-3 py-2 sm:col-span-2">
                      {preflight.redirect_uri_is_https ? (
                        <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                      ) : (
                        <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
                      )}
                      <span className="truncate">
                        HTTPS 回调地址：
                        <code className="ml-1 font-mono text-[11px]">{preflight.redirect_uri || "未配置"}</code>
                      </span>
                    </div>
                  </div>
                )}

                {preflight && !preflight.ready_for_live_oauth && (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-200 bg-amber-50/70 px-3 py-2 text-amber-900">
                    <span>缺少：{preflight.missing_items.join("；")}</span>
                    <Link
                      href="/settings/integrations"
                      onClick={() => onOpenChange(false)}
                      className="font-semibold text-primary hover:underline"
                    >
                      去「集成与诊断」配置 →
                    </Link>
                  </div>
                )}

                <p className="text-[11px] text-muted-foreground">
                  提示：应用未通过 Meta 正式审核上线前，目标运营号需先在 Threads App「设置 → 网站权限 → 测试员邀请」中点“接受”。
                </p>
              </div>

              {/* Account Default Settings */}
              <div className="space-y-3 rounded-lg border border-border p-4">
                <p className="text-xs font-bold text-foreground">授权后写入的默认运营配置</p>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 text-xs">
                  <div>
                    <label className="mb-1 block font-semibold text-foreground">关联品牌</label>
                    <select
                      value={brandId}
                      onChange={(e) => setBrandId(e.target.value)}
                      className="h-9 w-full rounded-md border border-border bg-white px-2.5"
                    >
                      <option value="">暂不绑定</option>
                      {brands.map((b) => (
                        <option key={b.brand_id} value={b.brand_id}>
                          {b.name} ({b.market})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block font-semibold text-foreground">账号定位</label>
                    <select
                      value={role}
                      onChange={(e) => setRole(e.target.value as "日常号" | "PR号")}
                      className="h-9 w-full rounded-md border border-border bg-white px-2.5"
                    >
                      <option value="日常号">日常号</option>
                      <option value="PR号">PR号</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block font-semibold text-foreground">目标受众时区</label>
                    <select
                      value={timezone}
                      onChange={(e) => setTimezone(e.target.value)}
                      className="h-9 w-full rounded-md border border-border bg-white px-2.5"
                    >
                      {TIMEZONE_PRESETS.map((tz) => (
                        <option key={tz.value} value={tz.value}>
                          {tz.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-3 text-xs">
                  <div>
                    <label className="mb-1 block font-semibold text-foreground">每日推荐篇数</label>
                    <input
                      type="number"
                      min={1}
                      max={20}
                      value={postsPerDay}
                      onChange={(e) => setPostsPerDay(Number(e.target.value) || 1)}
                      className="h-9 w-full rounded-md border border-border px-3 font-mono"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block font-semibold text-foreground">窗口开始</label>
                    <input
                      value={windowStart}
                      onChange={(e) => setWindowStart(e.target.value)}
                      className="h-9 w-full rounded-md border border-border px-3 font-mono"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block font-semibold text-foreground">窗口结束</label>
                    <input
                      value={windowEnd}
                      onChange={(e) => setWindowEnd(e.target.value)}
                      className="h-9 w-full rounded-md border border-border px-3 font-mono"
                    />
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-4">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    onOpenChange(false);
                    onFallbackManual();
                  }}
                >
                  <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
                  改用手动粘贴 Token
                </Button>
                <Button type="button" size="sm" onClick={() => setStep(2)}>
                  下一步：确认权限
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </div>
            </div>
          )}

          {/* STEP 2: Scope Review & Authorize Redirect / Dry-Run Simulator */}
          {step === 2 && (
            <div className="mt-5 space-y-4">
              <div className="rounded-lg border border-border p-4">
                <h3 className="flex items-center gap-2 text-sm font-bold text-foreground">
                  <ShieldCheck className="h-4 w-4 text-primary" aria-hidden="true" />
                  即将向 Meta Threads 申请的 5 项权限
                </h3>
                <ul className="mt-3 space-y-2 text-xs">
                  {(preflight?.required_scopes ?? Object.keys(SCOPE_DESCRIPTIONS)).map((sc) => (
                    <li
                      key={sc}
                      className="flex items-center justify-between gap-2 rounded-md bg-muted/50 px-3 py-2"
                    >
                      <span className="text-foreground">{SCOPE_DESCRIPTIONS[sc] ?? sc}</span>
                      <code className="rounded bg-white px-2 py-0.5 font-mono text-[11px] text-muted-foreground border border-border">
                        {sc}
                      </code>
                    </li>
                  ))}
                </ul>
              </div>

              {/* Official Meta OAuth Launch */}
              <div className="rounded-lg border border-primary/25 bg-primary/5 p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-bold text-foreground">正式 Meta Threads OAuth 授权</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      跳转至 threads.net 登录并同意权限后，系统会自动换取 60 天长效令牌并跳回本页。
                    </p>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    disabled={busy || !preflight?.ready_for_live_oauth}
                    onClick={() => void handleStartLiveOAuth()}
                  >
                    <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                    {busy ? "正在跳转…" : "前往 Threads 授权"}
                  </Button>
                </div>
                {preflight && !preflight.ready_for_live_oauth && (
                  <p className="mt-2 text-xs text-amber-800">
                    尚未配置完整 HTTPS Meta 应用凭据，请先前往「集成与诊断」填写，或使用下方演练模拟绑定。
                  </p>
                )}
              </div>

              {/* Dry-run Simulator (only shown when backend is in dry-run mode) */}
              {preflight?.dry_run_mode && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="flex items-center gap-1.5 text-xs font-bold text-emerald-900">
                      <FlaskConical className="h-4 w-4 text-emerald-600" aria-hidden="true" />
                      演练模式本地体验：模拟 OAuth 一键绑定
                    </span>
                    <Badge tone="success">演练模式可用</Badge>
                  </div>
                  <p className="text-xs text-emerald-800">
                    无需配置公网 HTTPS 回调即可走完「换取 60 天令牌 → 写入账号 → 记录审计日志」完整流程。
                  </p>
                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    <input
                      value={mockHandle}
                      onChange={(e) => setMockHandle(e.target.value)}
                      placeholder="模拟 handle，如：maya_oauth_demo"
                      aria-label="模拟 handle"
                      className="h-9 rounded-md border border-emerald-300 bg-white px-3 font-mono text-xs"
                    />
                    <input
                      value={mockDisplayName}
                      onChange={(e) => setMockDisplayName(e.target.value)}
                      placeholder="展示名称（选填），如：Maya Demo"
                      aria-label="模拟展示名称"
                      className="h-9 rounded-md border border-emerald-300 bg-white px-3 text-xs"
                    />
                  </div>
                  <Button
                    type="button"
                    variant="success"
                    size="sm"
                    disabled={busy || !mockHandle.trim()}
                    onClick={() => void handleMockComplete()}
                  >
                    <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
                    {busy ? "模拟绑定中…" : "一键模拟完成 OAuth 绑定"}
                  </Button>
                </div>
              )}

              <div className="flex items-center justify-between border-t border-border pt-4">
                <Button type="button" variant="outline" size="sm" onClick={() => setStep(1)}>
                  <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                  上一步
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    onOpenChange(false);
                    onFallbackManual();
                  }}
                >
                  改用手动粘贴 Token
                </Button>
              </div>
            </div>
          )}

          {/* STEP 3: Done */}
          {step === 3 && completedInfo && (
            <div className="mt-6 flex flex-col items-center rounded-lg border border-emerald-200 bg-emerald-50/60 p-6 text-center">
              <CheckCircle2 className="h-10 w-10 text-emerald-600" aria-hidden="true" />
              <h3 className="mt-3 text-base font-bold text-emerald-950">
                @{completedInfo.handle} {completedInfo.mode === "created" ? "绑定成功" : "重新授权成功"}！
              </h3>
              <p className="mt-1 text-xs text-emerald-800">
                已自动加密写入 60 天长效令牌（剩余 {completedInfo.days} 天）、同步测试员状态并记录审计日志。
              </p>
              <Button type="button" size="sm" className="mt-4" onClick={() => onOpenChange(false)}>
                完成并查看账号列表
              </Button>
            </div>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
