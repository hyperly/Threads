"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import * as Dialog from "@radix-ui/react-dialog";
import { toast } from "sonner";
import {
  CheckCircle2,
  Clock,
  Edit3,
  KeyRound,
  Link2,
  RefreshCw,
  ShieldCheck,
  Trash2,
  UserCheck,
  X,
} from "lucide-react";

import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { OAuthConnectWizard } from "@/components/biz/OAuthConnectWizard";
import { StatusBadge } from "@/components/biz/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  AccountItem,
  createAccount,
  deleteAccount,
  fetchAccounts,
  fetchBrands,
  refreshAccountToken,
  updateAccount,
  verifyAccount,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { ACCOUNT_STATUS } from "@/lib/dictionaries/status";
import { useLocale } from "@/lib/i18n/locale";

const TIMEZONE_PRESETS: Array<{ value: string; label: string }> = [
  { value: "America/New_York", label: "美东 · 纽约 (America/New_York)" },
  { value: "America/Chicago", label: "美中 · 芝加哥 (America/Chicago)" },
  { value: "America/Denver", label: "美山 · 丹佛 (America/Denver)" },
  { value: "America/Los_Angeles", label: "美西 · 洛杉矶 (America/Los_Angeles)" },
  { value: "Europe/London", label: "英国 · 伦敦 (Europe/London)" },
  { value: "Asia/Shanghai", label: "中国 · 北京 (Asia/Shanghai)" },
];

const accountFormSchema = z.object({
  handle: z.string().min(1, "请填写 Threads 账号 handle"),
  display_name: z.string().min(1, "请填写展示名称"),
  role: z.enum(["日常号", "PR号"]),
  status: z.enum(["ACTIVE", "SUSPENDED", "CHALLENGE"]),
  tester_invite_status: z.enum(["未邀请", "已邀请", "已接受"]),
  brand_id: z.string(),
  timezone: z.string().min(1, "请选择目标时区"),
  posts_per_day: z.number().int().min(1, "至少 1 篇").max(20, "最多 20 篇"),
  window_start: z.string().regex(/^\d{2}:\d{2}$/, "格式需为 HH:mm"),
  window_end: z.string().regex(/^\d{2}:\d{2}$/, "格式需为 HH:mm"),
  oauth_access_token: z.string(),
  verify_before_save: z.boolean(),
});

type AccountFormValues = z.infer<typeof accountFormSchema>;

function fmtHandle(h: string) {
  return h.startsWith("@") ? h : `@${h}`;
}

export default function AccountsView() {
  const queryClient = useQueryClient();
  const { t } = useLocale();
  const [modalOpen, setModalOpen] = useState(false);
  const [oauthWizardOpen, setOauthWizardOpen] = useState(false);
  const [reauthAccount, setReauthAccount] = useState<AccountItem | null>(null);
  const [editing, setEditing] = useState<AccountItem | null>(null);
  const [confirmDeleteAcc, setConfirmDeleteAcc] = useState<AccountItem | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  // Handle OAuth callback redirect query (?oauth=success&handle=... or ?oauth=error&reason=...)
  useEffect(() => {
    if (typeof window === "undefined") return;
    const sp = new URLSearchParams(window.location.search);
    const oauthState = sp.get("oauth");
    if (!oauthState) return;

    if (oauthState === "success") {
      const h = sp.get("handle") || "";
      const mode = sp.get("mode") === "updated" ? "重新授权续期" : "授权绑定";
      toast.success(`Threads OAuth ${mode}成功：@${h.replace(/^@/, "")}（60 天长效令牌已加密保存）`);
      void queryClient.invalidateQueries({ queryKey: ["accounts"] });
      void queryClient.invalidateQueries({ queryKey: ["overview"] });
    } else if (oauthState === "error") {
      const reason = sp.get("reason") || "未知原因";
      toast.error(`Threads OAuth 授权未完成：${reason}`);
    }

    sp.delete("oauth");
    sp.delete("handle");
    sp.delete("mode");
    sp.delete("reason");
    const nextUrl = `${window.location.pathname}${sp.toString() ? `?${sp.toString()}` : ""}`;
    window.history.replaceState({}, "", nextUrl);
  }, [queryClient]);

  const {
    data: accounts = [],
    isLoading,
    isFetching,
    refetch,
  } = useQuery({
    queryKey: ["accounts"],
    queryFn: () => fetchAccounts(),
    staleTime: 30_000,
  });

  const { data: brands = [] } = useQuery({
    queryKey: ["brands"],
    queryFn: () => fetchBrands(),
    staleTime: 60_000,
  });

  const form = useForm<AccountFormValues>({
    resolver: zodResolver(accountFormSchema),
    defaultValues: {
      handle: "",
      display_name: "",
      role: "日常号",
      status: "ACTIVE",
      tester_invite_status: "已接受",
      brand_id: "duet-us",
      timezone: "America/New_York",
      posts_per_day: 1,
      window_start: "19:00",
      window_end: "21:00",
      oauth_access_token: "",
      verify_before_save: true,
    },
  });

  const openCreate = () => {
    setEditing(null);
    form.reset({
      handle: "",
      display_name: "",
      role: "日常号",
      status: "ACTIVE",
      tester_invite_status: "已接受",
      brand_id: brands[0]?.brand_id || "duet-us",
      timezone: "America/New_York",
      posts_per_day: 1,
      window_start: "19:00",
      window_end: "21:00",
      oauth_access_token: "",
      verify_before_save: true,
    });
    setModalOpen(true);
  };

  const openEdit = (acc: AccountItem) => {
    setEditing(acc);
    form.reset({
      handle: acc.handle,
      display_name: acc.display_name,
      role: acc.role,
      status: acc.status,
      tester_invite_status: acc.tester_invite_status,
      brand_id: acc.brand_id || "",
      timezone: acc.timezone || "America/New_York",
      posts_per_day: acc.schedule_config?.posts_per_day ?? 1,
      window_start: acc.schedule_config?.window_start ?? "19:00",
      window_end: acc.schedule_config?.window_end ?? "21:00",
      oauth_access_token: "",
      verify_before_save: true,
    });
    setModalOpen(true);
  };

  const invalidateAll = async () => {
    await queryClient.invalidateQueries({ queryKey: ["accounts"] });
    await queryClient.invalidateQueries({ queryKey: ["overview"] });
  };

  const onSubmit = async (values: AccountFormValues) => {
    const schedule_config = {
      posts_per_day: values.posts_per_day,
      window_start: values.window_start,
      window_end: values.window_end,
      randomize_in_window: true,
    };

    try {
      if (editing) {
        await updateAccount(editing.id, {
          display_name: values.display_name.trim(),
          status: values.status,
          role: values.role,
          tester_invite_status: values.tester_invite_status,
          timezone: values.timezone,
          schedule_config,
          brand_id: values.brand_id || null,
          oauth_access_token: values.oauth_access_token.trim() || undefined,
          verify_before_save: values.verify_before_save,
        });
        toast.success(`已更新账号 ${fmtHandle(editing.handle)}`);
      } else {
        if (!values.oauth_access_token.trim()) {
          form.setError("oauth_access_token", { message: "新建账号时请填写 OAuth 访问令牌" });
          return;
        }
        await createAccount({
          handle: values.handle.trim().replace(/^@/, ""),
          display_name: values.display_name.trim(),
          oauth_access_token: values.oauth_access_token.trim(),
          verify_before_save: values.verify_before_save,
          role: values.role,
          tester_invite_status: values.tester_invite_status,
          timezone: values.timezone,
          schedule_config,
          brand_id: values.brand_id || null,
        });
        toast.success(`已添加账号 ${fmtHandle(values.handle)}`);
      }
      setModalOpen(false);
      await invalidateAll();
    } catch (err) {
      toast.error(`保存账号失败：${errorMessage(err)}`);
    }
  };

  const handleVerify = async (acc: AccountItem) => {
    setBusyId(`verify-${acc.id}`);
    try {
      await verifyAccount(acc.id);
      await invalidateAll();
      toast.success(`账号 ${fmtHandle(acc.handle)} 权限连通性检验通过`);
    } catch (err) {
      toast.error(`校验失败：${errorMessage(err)}`);
    } finally {
      setBusyId(null);
    }
  };

  const handleRefreshToken = async (acc: AccountItem) => {
    setBusyId(`refresh-${acc.id}`);
    try {
      const updated = await refreshAccountToken(acc.id);
      await invalidateAll();
      toast.success(`凭证已续期，剩余有效 ${updated.token_expires_in_days} 天`);
    } catch (err) {
      toast.error(`续期失败：${errorMessage(err)}`);
    } finally {
      setBusyId(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!confirmDeleteAcc) return;
    setBusyId(`del-${confirmDeleteAcc.id}`);
    try {
      await deleteAccount(confirmDeleteAcc.id);
      setConfirmDeleteAcc(null);
      await invalidateAll();
      toast.success(`已删除账号 ${fmtHandle(confirmDeleteAcc.handle)}`);
    } catch (err) {
      toast.error(`删除失败：${errorMessage(err)}`);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <UserCheck className="h-5 w-5 text-primary" aria-hidden="true" />
            {t("Threads 账号管理", "Threads Accounts")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "管理运营账号的授权凭证、有效期续期、目标时区、每日排期窗口与关联品牌",
              "Manage OAuth tokens, renewals, target timezones, daily schedule windows, and bound brands",
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link href="/settings/integrations">{t("接口诊断 →", "Diagnostics →")}</Link>
          </Button>
          <Button variant="outline" size="sm" onClick={() => void refetch()} disabled={isFetching}>
            <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
            {t("刷新", "Refresh")}
          </Button>
          <Button variant="outline" size="sm" onClick={openCreate}>
            <KeyRound className="h-4 w-4" aria-hidden="true" />
            {t("手动粘贴 Token", "Paste Token")}
          </Button>
          <Button
            size="sm"
            onClick={() => {
              setReauthAccount(null);
              setOauthWizardOpen(true);
            }}
          >
            <Link2 className="h-4 w-4" aria-hidden="true" />
            {t("一键 OAuth 绑定", "Connect via OAuth")}
          </Button>
        </div>
      </div>

      {/* Accounts Grid */}
      {isLoading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {[1, 2].map((n) => (
            <div key={n} className="h-52 animate-pulse rounded-lg border border-border bg-white" />
          ))}
        </div>
      ) : accounts.length === 0 ? (
        <div className="rounded-lg border border-dashed border-border bg-white p-12 text-center text-sm text-muted-foreground">
          尚未接入任何 Threads 账号，点击右上角「添加账号」开始配置。
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {accounts.map((acc) => {
            const daysLeft = acc.token_expires_in_days ?? 0;
            const tokenTone = daysLeft <= 1 ? "danger" : daysLeft <= 7 ? "warning" : "success";
            const sc = acc.schedule_config;

            return (
              <article
                key={acc.id}
                className="flex flex-col justify-between rounded-lg border border-border bg-white p-5 shadow-sm transition hover:border-primary/40"
              >
                <div className="space-y-3.5">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-base font-bold text-foreground">{fmtHandle(acc.handle)}</h2>
                        <StatusBadge dict={ACCOUNT_STATUS} value={acc.status} />
                        <Badge tone={acc.role === "PR号" ? "pr" : "muted"}>{acc.role}</Badge>
                      </div>
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        {acc.display_name} · 关联品牌 {acc.brand_id || "未绑定"} · 测试员：{acc.tester_invite_status}
                      </p>
                    </div>
                    <Badge tone={tokenTone}>
                      <KeyRound className="h-3 w-3" aria-hidden="true" />
                      凭证剩 {daysLeft} 天
                    </Badge>
                  </div>

                  <div className="grid grid-cols-1 gap-2 rounded-md bg-muted/50 p-3 text-xs sm:grid-cols-2">
                    <div className="flex items-center gap-1.5 text-foreground">
                      <Clock className="h-3.5 w-3.5 text-primary shrink-0" aria-hidden="true" />
                      <span>
                        时区 <strong>{acc.timezone}</strong>
                      </span>
                    </div>
                    <div className="text-foreground">
                      默认窗口：
                      <strong className="font-mono">
                        {sc?.window_start ?? "19:00"}–{sc?.window_end ?? "21:00"}
                      </strong>{" "}
                      ({sc?.posts_per_day ?? 1} 篇/日)
                    </div>
                    <div className="truncate font-mono text-muted-foreground">
                      Token：{acc.token_masked || "未配置"}
                    </div>
                    <div className="text-muted-foreground">
                      上次校验：
                      {acc.last_permission_check_at
                        ? new Date(acc.last_permission_check_at).toLocaleString("zh-CN")
                        : "从未"}
                    </div>
                  </div>
                </div>

                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={busyId === `verify-${acc.id}`}
                      onClick={() => void handleVerify(acc)}
                    >
                      <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                      {busyId === `verify-${acc.id}` ? "检验中…" : "连通校验"}
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={busyId === `refresh-${acc.id}`}
                      onClick={() => void handleRefreshToken(acc)}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                      {busyId === `refresh-${acc.id}` ? "续期中…" : "续期凭证"}
                    </Button>
                    <Button
                      variant={daysLeft <= 7 ? "default" : "outline"}
                      size="sm"
                      onClick={() => {
                        setReauthAccount(acc);
                        setOauthWizardOpen(true);
                      }}
                    >
                      <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
                      OAuth 重授
                    </Button>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <Button variant="outline" size="sm" onClick={() => openEdit(acc)}>
                      <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                      编辑
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`删除账号 ${acc.handle}`}
                      onClick={() => setConfirmDeleteAcc(acc)}
                      className="text-rose-600 hover:bg-rose-50 hover:text-rose-700"
                    >
                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                    </Button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Threads OAuth 2.0 One-Click Connect Wizard */}
      <OAuthConnectWizard
        open={oauthWizardOpen}
        onOpenChange={setOauthWizardOpen}
        brands={brands}
        reauthAccount={reauthAccount}
        onFallbackManual={() => {
          if (reauthAccount) {
            openEdit(reauthAccount);
          } else {
            openCreate();
          }
        }}
      />

      {/* Add / Edit Account Modal (Manual Token Paste - react-hook-form + zod) */}
      <Dialog.Root open={modalOpen} onOpenChange={setModalOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-[92vw] max-w-xl -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-lg border border-border bg-white p-6 shadow-md focus:outline-none">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <Dialog.Title className="text-base font-bold text-foreground">
                {editing ? `编辑账号 ${fmtHandle(editing.handle)}` : "添加 Threads 账号"}
              </Dialog.Title>
              <Dialog.Close asChild>
                <button type="button" aria-label="关闭弹窗" className="rounded p-1 text-muted-foreground hover:bg-muted">
                  <X className="h-4 w-4" />
                </button>
              </Dialog.Close>
            </div>

            <form onSubmit={form.handleSubmit(onSubmit)} className="mt-4 space-y-3.5 text-sm">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="acc-handle" className="mb-1 block text-xs font-semibold text-foreground">
                    账号 Handle *
                  </label>
                  <input
                    id="acc-handle"
                    disabled={Boolean(editing)}
                    {...form.register("handle")}
                    placeholder="如：maya_nyc"
                    className="h-9 w-full rounded-md border border-border px-3 font-mono text-xs disabled:bg-muted"
                  />
                  {form.formState.errors.handle && (
                    <p className="mt-1 text-xs text-danger">{form.formState.errors.handle.message}</p>
                  )}
                </div>
                <div>
                  <label htmlFor="acc-display" className="mb-1 block text-xs font-semibold text-foreground">
                    展示名称 *
                  </label>
                  <input
                    id="acc-display"
                    {...form.register("display_name")}
                    placeholder="如：Maya Lin"
                    className="h-9 w-full rounded-md border border-border px-3 text-sm"
                  />
                  {form.formState.errors.display_name && (
                    <p className="mt-1 text-xs text-danger">{form.formState.errors.display_name.message}</p>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label htmlFor="acc-role" className="mb-1 block text-xs font-semibold text-foreground">
                    账号定位
                  </label>
                  <select
                    id="acc-role"
                    {...form.register("role")}
                    className="h-9 w-full rounded-md border border-border bg-white px-2.5 text-xs"
                  >
                    <option value="日常号">日常号</option>
                    <option value="PR号">PR号</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="acc-status" className="mb-1 block text-xs font-semibold text-foreground">
                    运行状态
                  </label>
                  <select
                    id="acc-status"
                    {...form.register("status")}
                    className="h-9 w-full rounded-md border border-border bg-white px-2.5 text-xs"
                  >
                    <option value="ACTIVE">正常</option>
                    <option value="SUSPENDED">已停用</option>
                    <option value="CHALLENGE">需处理风控</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="acc-brand" className="mb-1 block text-xs font-semibold text-foreground">
                    关联品牌
                  </label>
                  <select
                    id="acc-brand"
                    {...form.register("brand_id")}
                    className="h-9 w-full rounded-md border border-border bg-white px-2.5 text-xs"
                  >
                    <option value="">不绑定</option>
                    {brands.map((b) => (
                      <option key={b.brand_id} value={b.brand_id}>
                        {b.name} ({b.market})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="acc-tz" className="mb-1 block text-xs font-semibold text-foreground">
                    目标受众时区
                  </label>
                  <select
                    id="acc-tz"
                    {...form.register("timezone")}
                    className="h-9 w-full rounded-md border border-border bg-white px-2.5 text-xs"
                  >
                    {TIMEZONE_PRESETS.map((tz) => (
                      <option key={tz.value} value={tz.value}>
                        {tz.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="acc-tester" className="mb-1 block text-xs font-semibold text-foreground">
                    Meta 测试员邀请状态
                  </label>
                  <select
                    id="acc-tester"
                    {...form.register("tester_invite_status")}
                    className="h-9 w-full rounded-md border border-border bg-white px-2.5 text-xs"
                  >
                    <option value="未邀请">未邀请</option>
                    <option value="已邀请">已邀请</option>
                    <option value="已接受">已接受</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label htmlFor="acc-ppd" className="mb-1 block text-xs font-semibold text-foreground">
                    每日推荐篇数
                  </label>
                  <input
                    id="acc-ppd"
                    type="number"
                    min={1}
                    max={20}
                    {...form.register("posts_per_day", { valueAsNumber: true })}
                    className="h-9 w-full rounded-md border border-border px-3 font-mono text-xs"
                  />
                  {form.formState.errors.posts_per_day && (
                    <p className="mt-1 text-xs text-danger">{form.formState.errors.posts_per_day.message}</p>
                  )}
                </div>
                <div>
                  <label htmlFor="acc-wstart" className="mb-1 block text-xs font-semibold text-foreground">
                    窗口开始 (HH:mm)
                  </label>
                  <input
                    id="acc-wstart"
                    {...form.register("window_start")}
                    placeholder="19:00"
                    className="h-9 w-full rounded-md border border-border px-3 font-mono text-xs"
                  />
                  {form.formState.errors.window_start && (
                    <p className="mt-1 text-xs text-danger">{form.formState.errors.window_start.message}</p>
                  )}
                </div>
                <div>
                  <label htmlFor="acc-wend" className="mb-1 block text-xs font-semibold text-foreground">
                    窗口结束 (HH:mm)
                  </label>
                  <input
                    id="acc-wend"
                    {...form.register("window_end")}
                    placeholder="21:00"
                    className="h-9 w-full rounded-md border border-border px-3 font-mono text-xs"
                  />
                  {form.formState.errors.window_end && (
                    <p className="mt-1 text-xs text-danger">{form.formState.errors.window_end.message}</p>
                  )}
                </div>
              </div>

              <div>
                <label htmlFor="acc-token" className="mb-1 block text-xs font-semibold text-foreground">
                  {editing ? "更换 OAuth 访问令牌（留空则保持原凭证）" : "OAuth 访问令牌 *"}
                </label>
                <input
                  id="acc-token"
                  type="password"
                  autoComplete="off"
                  {...form.register("oauth_access_token")}
                  placeholder={editing ? "如需轮换凭证请粘贴新 Token" : "粘贴 Threads 长效访问令牌"}
                  className="h-9 w-full rounded-md border border-border px-3 font-mono text-xs"
                />
                {form.formState.errors.oauth_access_token && (
                  <p className="mt-1 text-xs text-danger">{form.formState.errors.oauth_access_token.message}</p>
                )}
              </div>

              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                <input type="checkbox" {...form.register("verify_before_save")} />
                保存前立即验证凭证可用性（演练模式下自动通过）
              </label>

              <div className="flex justify-end gap-2 border-t border-border pt-4">
                <Button type="button" variant="outline" size="sm" onClick={() => setModalOpen(false)}>
                  取消
                </Button>
                <Button type="submit" size="sm" disabled={form.formState.isSubmitting}>
                  {form.formState.isSubmitting ? "保存中…" : editing ? "保存更改" : "确认添加"}
                </Button>
              </div>
            </form>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      <ConfirmDialog
        open={Boolean(confirmDeleteAcc)}
        onOpenChange={(open) => {
          if (!open) setConfirmDeleteAcc(null);
        }}
        title={`确认删除账号 ${confirmDeleteAcc ? fmtHandle(confirmDeleteAcc.handle) : ""}？`}
        description="删除后该账号的凭证与配置将被移除，关联排期将无法继续自动发布。"
        confirmLabel="确认删除"
        tone="danger"
        onConfirm={() => void handleConfirmDelete()}
      />
    </main>
  );
}
