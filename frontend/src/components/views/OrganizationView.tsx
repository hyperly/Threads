"use client";

import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Building2,
  Check,
  Copy,
  Download,
  Headphones,
  KeyRound,
  MailPlus,
  Plug,
  RefreshCw,
  Save,
  ShieldAlert,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  createApiKey,
  createInvitation,
  createSupportGrant,
  deleteOrganization,
  exportOrganizationData,
  fetchApiKeys,
  fetchAuthStatus,
  fetchInvitations,
  fetchOrganization,
  fetchSupportGrants,
  fetchTenantMetaApp,
  revokeApiKey,
  revokeSupportGrant,
  updateOrganization,
  updateTenantMetaApp,
  WorkspaceApiKeyCreated,
  WorkspaceInvitationCreated,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";

function fmtDate(iso: string | null | undefined) {
  if (!iso) return "-";
  return new Date(iso).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

type OrgTab = "governance" | "api-keys" | "invitations" | "support" | "compliance";

export default function OrganizationView() {
  const queryClient = useQueryClient();
  const { t } = useLocale();
  const [activeTab, setActiveTab] = useState<OrgTab>("governance");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  // Governance form
  const [orgName, setOrgName] = useState("");
  const [dryRunMode, setDryRunMode] = useState(true);
  const [requireFourEyes, setRequireFourEyes] = useState(false);
  const [requireFourEyesPr, setRequireFourEyesPr] = useState(false);
  const [savingOrg, setSavingOrg] = useState(false);

  // Enterprise BYO Meta App form
  const [metaAppName, setMetaAppName] = useState("");
  const [metaAppId, setMetaAppId] = useState("");
  const [metaAppSecret, setMetaAppSecret] = useState("");
  const [metaRedirectUri, setMetaRedirectUri] = useState("");
  const [metaActive, setMetaActive] = useState(true);
  const [savingMeta, setSavingMeta] = useState(false);

  // API Key creation
  const [keyName, setKeyName] = useState("");
  const [keyRole, setKeyRole] = useState<"admin" | "operator">("operator");
  const [keyDays, setKeyDays] = useState("90");
  const [creatingKey, setCreatingKey] = useState(false);
  const [newKeyBanner, setNewKeyBanner] = useState<WorkspaceApiKeyCreated | null>(null);

  // Invitation creation
  const [invEmail, setInvEmail] = useState("");
  const [invRole, setInvRole] = useState<"admin" | "operator">("operator");
  const [invHours, setInvHours] = useState("72");
  const [creatingInv, setCreatingInv] = useState(false);
  const [newInvBanner, setNewInvBanner] = useState<WorkspaceInvitationCreated | null>(null);

  // Support grant creation
  const [supportEmail, setSupportEmail] = useState("");
  const [supportReason, setSupportReason] = useState("");
  const [supportHours, setSupportHours] = useState("24");
  const [creatingGrant, setCreatingGrant] = useState(false);

  // Compliance export / delete
  const [exporting, setExporting] = useState(false);
  const [deleteConfirmText, setDeleteConfirmText] = useState("");
  const [deletingOrg, setDeletingOrg] = useState(false);

  const { data: auth } = useQuery({
    queryKey: ["auth-status"],
    queryFn: () => fetchAuthStatus(),
    staleTime: 60_000,
  });

  const { data: org, refetch: refetchOrg } = useQuery({
    queryKey: ["organization"],
    queryFn: () => fetchOrganization(),
    staleTime: 20_000,
  });

  const { data: metaApp, refetch: refetchMetaApp } = useQuery({
    queryKey: ["tenant-meta-app"],
    queryFn: () => fetchTenantMetaApp(),
    staleTime: 20_000,
    retry: false,
  });

  const { data: apiKeys = [], refetch: refetchKeys } = useQuery({
    queryKey: ["workspace-api-keys"],
    queryFn: () => fetchApiKeys(),
    staleTime: 20_000,
    retry: false,
  });

  const { data: invitations = [], refetch: refetchInvitations } = useQuery({
    queryKey: ["workspace-invitations"],
    queryFn: () => fetchInvitations(),
    staleTime: 20_000,
    retry: false,
  });

  const { data: supportGrants = [], refetch: refetchGrants } = useQuery({
    queryKey: ["support-grants"],
    queryFn: () => fetchSupportGrants(),
    staleTime: 20_000,
    retry: false,
  });

  useEffect(() => {
    if (!org) return;
    setOrgName(org.name);
    setDryRunMode(org.dry_run_mode);
    setRequireFourEyes(org.require_four_eyes);
    setRequireFourEyesPr(org.require_four_eyes_pr);
  }, [org]);

  useEffect(() => {
    if (!metaApp) return;
    setMetaAppName(metaApp.app_name || "");
    setMetaAppId(metaApp.threads_app_id || "");
    setMetaRedirectUri(metaApp.redirect_uri || "");
    setMetaActive(metaApp.is_active ?? true);
  }, [metaApp]);

  const copyText = async (text: string, id: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      toast.success(t("已复制到剪贴板", "Copied to clipboard"));
      setTimeout(() => setCopiedId((prev) => (prev === id ? null : prev)), 2000);
    } catch {
      toast.error(t("复制失败，请手动选中复制", "Copy failed"));
    }
  };

  const handleSaveOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingOrg(true);
    try {
      await updateOrganization({
        name: orgName.trim(),
        dry_run_mode: dryRunMode,
        require_four_eyes: requireFourEyes,
        require_four_eyes_pr: requireFourEyesPr,
      });
      await queryClient.invalidateQueries({ queryKey: ["organization"] });
      await queryClient.invalidateQueries({ queryKey: ["runtime-mode"] });
      toast.success(t("组织治理策略已更新并写入审计日志", "Organization governance updated"));
    } catch (err) {
      toast.error(t(`保存失败：${errorMessage(err)}`, `Save failed: ${errorMessage(err)}`));
    } finally {
      setSavingOrg(false);
    }
  };

  const handleSaveMetaApp = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingMeta(true);
    try {
      await updateTenantMetaApp({
        app_name: metaAppName.trim(),
        threads_app_id: metaAppId.trim(),
        threads_app_secret: metaAppSecret.trim() || null,
        redirect_uri: metaRedirectUri.trim(),
        is_active: metaActive,
      });
      setMetaAppSecret("");
      await queryClient.invalidateQueries({ queryKey: ["tenant-meta-app"] });
      toast.success(t("企业自带 Meta App 配置已保存", "Enterprise BYO Meta App saved"));
    } catch (err) {
      toast.error(t(`保存失败：${errorMessage(err)}`, `Save failed: ${errorMessage(err)}`));
    } finally {
      setSavingMeta(false);
    }
  };

  const handleCreateApiKey = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreatingKey(true);
    try {
      const days = keyDays.trim() ? Number(keyDays) : null;
      const created = await createApiKey({
        name: keyName.trim(),
        role: keyRole,
        expires_in_days: days && Number.isFinite(days) ? Math.round(days) : null,
      });
      setNewKeyBanner(created);
      setKeyName("");
      await queryClient.invalidateQueries({ queryKey: ["workspace-api-keys"] });
      toast.success(t("API Key 创建成功，请立即保存明文", "API Key created — copy it now"));
    } catch (err) {
      toast.error(t(`创建失败：${errorMessage(err)}`, `Create failed: ${errorMessage(err)}`));
    } finally {
      setCreatingKey(false);
    }
  };

  const handleRevokeApiKey = async (keyId: string) => {
    try {
      await revokeApiKey(keyId);
      await queryClient.invalidateQueries({ queryKey: ["workspace-api-keys"] });
      toast.success(t("API Key 已吊销", "API Key revoked"));
    } catch (err) {
      toast.error(t(`吊销失败：${errorMessage(err)}`, `Revoke failed: ${errorMessage(err)}`));
    }
  };

  const handleCreateInvitation = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreatingInv(true);
    try {
      const created = await createInvitation({
        email: invEmail.trim(),
        role: invRole,
        expires_in_hours: Math.max(1, Math.min(168, Number(invHours) || 72)),
      });
      setNewInvBanner(created);
      setInvEmail("");
      await queryClient.invalidateQueries({ queryKey: ["workspace-invitations"] });
      toast.success(
        created.email_sent
          ? t(
              `邀请链接已生成并通过 ${created.email_provider?.toUpperCase()} 自动发送至 ${created.email}`,
              `Invitation emailed to ${created.email} via ${created.email_provider}`,
            )
          : t("一次性邀请链接已生成（可复制下方链接发送）", "One-time invitation generated"),
      );
    } catch (err) {
      toast.error(t(`创建邀请失败：${errorMessage(err)}`, `Invite failed: ${errorMessage(err)}`));
    } finally {
      setCreatingInv(false);
    }
  };

  const handleCreateSupportGrant = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreatingGrant(true);
    try {
      await createSupportGrant({
        support_staff_email: supportEmail.trim(),
        reason: supportReason.trim(),
        duration_hours: Math.max(1, Math.min(72, Number(supportHours) || 24)),
      });
      setSupportEmail("");
      setSupportReason("");
      await queryClient.invalidateQueries({ queryKey: ["support-grants"] });
      toast.success(t("已授予平台客服限时访问权限", "Support access grant issued"));
    } catch (err) {
      toast.error(t(`授权失败：${errorMessage(err)}`, `Grant failed: ${errorMessage(err)}`));
    } finally {
      setCreatingGrant(false);
    }
  };

  const handleRevokeGrant = async (grantId: string) => {
    try {
      await revokeSupportGrant(grantId);
      await queryClient.invalidateQueries({ queryKey: ["support-grants"] });
      toast.success(t("客服访问授权已立即吊销", "Support grant revoked"));
    } catch (err) {
      toast.error(t(`吊销失败：${errorMessage(err)}`, `Revoke failed: ${errorMessage(err)}`));
    }
  };

  const handleExportData = async () => {
    setExporting(true);
    try {
      const bundle = await exportOrganizationData();
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `workspace-export-${org?.slug || "tenant"}-${new Date().toISOString().slice(0, 10)}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast.success(t("工作区合规数据包已导出下载", "Workspace data export downloaded"));
    } catch (err) {
      toast.error(t(`导出失败：${errorMessage(err)}`, `Export failed: ${errorMessage(err)}`));
    } finally {
      setExporting(false);
    }
  };

  const handleDeleteOrganization = async () => {
    if (!org || deleteConfirmText.trim() !== org.slug) {
      toast.error(t(`请输入组织标识 "${org?.slug}" 以确认注销`, `Type "${org?.slug}" to confirm`));
      return;
    }
    setDeletingOrg(true);
    try {
      const res = await deleteOrganization();
      await queryClient.invalidateQueries();
      toast.success(
        t(
          `组织已注销：断开 ${res.disconnected_accounts} 个账号，吊销 ${res.revoked_api_keys} 个 API Key 与 ${res.revoked_sessions} 个会话`,
          `Organization deleted (${res.disconnected_accounts} accounts disconnected)`,
        ),
      );
      setDeleteConfirmText("");
    } catch (err) {
      toast.error(t(`注销失败：${errorMessage(err)}`, `Delete failed: ${errorMessage(err)}`));
    } finally {
      setDeletingOrg(false);
    }
  };

  const isOwner = !auth?.auth_enabled || auth?.role === "owner";
  const inviteLink =
    newInvBanner && typeof window !== "undefined"
      ? `${window.location.origin}/register?mode=invite&token=${encodeURIComponent(newInvBanner.invite_token)}`
      : "";

  const tabs: Array<{ id: OrgTab; label: string; labelEn: string }> = [
    { id: "governance", label: "治理与 BYO Meta", labelEn: "Governance & Meta" },
    { id: "api-keys", label: `API Keys (${apiKeys.length})`, labelEn: `API Keys (${apiKeys.length})` },
    { id: "invitations", label: `团队邀请 (${invitations.length})`, labelEn: `Invitations (${invitations.length})` },
    { id: "support", label: `客服授权 (${supportGrants.length})`, labelEn: `Support Grants (${supportGrants.length})` },
    { id: "compliance", label: "导出与注销", labelEn: "Compliance & Danger" },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-foreground">
              {t("组织治理、密钥与合规中心", "Organization Governance, Keys & Compliance")}
            </h1>
            {org && (
              <Badge tone={org.dry_run_mode ? "warning" : "success"}>
                {org.dry_run_mode ? t("演练保护模式", "Dry-Run Protected") : t("真实发布已开启", "Live Publishing")}
              </Badge>
            )}
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "管理租户演练开关、四眼审核原则、企业自带 Meta App、工作区 API Key、成员邀请、平台客服限时授权与 GDPR 数据导出。",
              "Manage dry-run mode, four-eyes review policy, BYO Meta App, API keys, invites, 24h support grants, and compliance export.",
            )}
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => {
            void refetchOrg();
            void refetchMetaApp();
            void refetchKeys();
            void refetchInvitations();
            void refetchGrants();
          }}
        >
          <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
          {t("刷新", "Refresh")}
        </Button>
      </div>

      {/* Sub-navigation Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-border pb-2">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveTab(tab.id)}
            className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
              activeTab === tab.id
                ? "bg-primary text-primary-foreground shadow-xs"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            }`}
          >
            {t(tab.label, tab.labelEn)}
          </button>
        ))}
      </div>

      {/* TAB 1: Governance & Enterprise BYO Meta App */}
      {activeTab === "governance" && (
        <div className="grid gap-6 lg:grid-cols-2">
          <form onSubmit={(e) => void handleSaveOrg(e)} className="rounded-lg border border-border bg-card p-5 shadow-xs">
            <div className="flex items-center gap-2 border-b border-border pb-3">
              <Building2 className="h-4 w-4 text-primary" />
              <h2 className="text-sm font-bold text-foreground">
                {t("组织发布安全与四眼审核策略", "Publishing Safety & Four-Eyes Governance")}
              </h2>
            </div>

            <div className="mt-4 space-y-4 text-xs">
              <div>
                <label className="mb-1 block font-semibold">{t("组织名称", "Organization Name")}</label>
                <input
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  required
                />
                {org && (
                  <p className="mt-1 font-mono text-[11px] text-muted-foreground">
                    ID: {org.id} · slug: {org.slug} · status: {org.status}
                  </p>
                )}
              </div>

              <label className="flex cursor-pointer items-start gap-2.5 rounded-md border border-border bg-muted/30 p-3">
                <input
                  type="checkbox"
                  checked={dryRunMode}
                  onChange={(e) => setDryRunMode(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-primary"
                />
                <div>
                  <p className="font-semibold text-foreground">
                    {t("租户级演练模式（dry_run_mode）", "Tenant Dry-Run Protection (dry_run_mode)")}
                  </p>
                  <p className="mt-0.5 text-muted-foreground">
                    {t(
                      "开启后，服务端强制拦截所有真实对外发帖与评论回复，客户端无法通过参数绕过。",
                      "When enabled, all outbound publishing and replies are simulated server-side regardless of client params.",
                    )}
                  </p>
                </div>
              </label>

              <label className="flex cursor-pointer items-start gap-2.5 rounded-md border border-border bg-muted/30 p-3">
                <input
                  type="checkbox"
                  checked={requireFourEyes}
                  onChange={(e) => setRequireFourEyes(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-primary"
                />
                <div>
                  <p className="font-semibold text-foreground">
                    {t("全量稿件四眼审核原则（禁止自创自审）", "Four-Eyes Review (All Drafts)")}
                  </p>
                  <p className="mt-0.5 text-muted-foreground">
                    {t(
                      "任何稿件的创建者不可自行审批放行，必须由另一位具有审核权限的成员通过。",
                      "Draft creators cannot self-approve their own candidates; a second reviewer must approve.",
                    )}
                  </p>
                </div>
              </label>

              <label className="flex cursor-pointer items-start gap-2.5 rounded-md border border-border bg-muted/30 p-3">
                <input
                  type="checkbox"
                  checked={requireFourEyesPr}
                  onChange={(e) => setRequireFourEyesPr(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-primary"
                />
                <div>
                  <p className="font-semibold text-foreground">
                    {t("PR 商业植入稿强制四眼审核", "Four-Eyes Review (PR Posts Only)")}
                  </p>
                  <p className="mt-0.5 text-muted-foreground">
                    {t(
                      "仅对含品牌植入的 PR 稿件强制要求双人审核，日常内容可单人高效放行。",
                      "Require dual-person approval strictly for PR/sponsored posts while keeping daily posts fast.",
                    )}
                  </p>
                </div>
              </label>

              <div className="flex justify-end">
                <Button type="submit" disabled={savingOrg}>
                  <Save className="mr-1.5 h-4 w-4" />
                  {savingOrg ? t("保存中…", "Saving…") : t("保存治理策略", "Save Policy")}
                </Button>
              </div>
            </div>
          </form>

          <form onSubmit={(e) => void handleSaveMetaApp(e)} className="rounded-lg border border-border bg-card p-5 shadow-xs">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div className="flex items-center gap-2">
                <Plug className="h-4 w-4 text-primary" />
                <h2 className="text-sm font-bold text-foreground">
                  {t("企业版自带 Meta App (BYO App)", "Enterprise BYO Meta Threads App")}
                </h2>
              </div>
              {metaApp?.configured && (
                <Badge tone={metaApp.secret_configured ? "success" : "warning"}>
                  {metaApp.secret_configured ? t("已配置 Secret", "Secret Stored") : t("待补 Secret", "Secret Missing")}
                </Badge>
              )}
            </div>

            <div className="mt-4 space-y-3 text-xs">
              <p className="text-muted-foreground">
                {t(
                  "配置后，本租户 OAuth 授权将优先使用自有 Meta 应用（独立限流配额与品牌授权页），App Secret 加密落库且永不回显。",
                  "Override the platform shared Meta App with your own Threads App credentials and independent rate quotas.",
                )}
              </p>
              <div>
                <label className="mb-1 block font-semibold">{t("应用名称", "App Name")} *</label>
                <input
                  value={metaAppName}
                  onChange={(e) => setMetaAppName(e.target.value)}
                  placeholder="Acme Threads Publisher"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold">Threads App ID *</label>
                <input
                  value={metaAppId}
                  onChange={(e) => setMetaAppId(e.target.value)}
                  placeholder="123456789012345"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold">
                  {metaApp?.secret_configured
                    ? t("更新 App Secret（留空则保留现有密钥）", "Rotate App Secret (optional)")
                    : "Threads App Secret"}
                </label>
                <input
                  type="password"
                  value={metaAppSecret}
                  onChange={(e) => setMetaAppSecret(e.target.value)}
                  placeholder="••••••••••••"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold">OAuth Redirect URI (HTTPS) *</label>
                <input
                  value={metaRedirectUri}
                  onChange={(e) => setMetaRedirectUri(e.target.value)}
                  placeholder="https://api.yourdomain.com/api/v1/oauth/threads/callback"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                  required
                />
              </div>
              <label className="flex cursor-pointer items-center gap-2 pt-1 font-medium">
                <input
                  type="checkbox"
                  checked={metaActive}
                  onChange={(e) => setMetaActive(e.target.checked)}
                  className="h-4 w-4 accent-primary"
                />
                {t("启用此自带 Meta App 路由", "Enable BYO Meta App")}
              </label>
              <div className="flex justify-end pt-1">
                <Button type="submit" disabled={savingMeta}>
                  <Save className="mr-1.5 h-4 w-4" />
                  {savingMeta ? t("保存中…", "Saving…") : t("保存企业 Meta App", "Save BYO Meta App")}
                </Button>
              </div>
            </div>
          </form>
        </div>
      )}

      {/* TAB 2: Workspace API Keys */}
      {activeTab === "api-keys" && (
        <div className="space-y-4">
          {newKeyBanner && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-xs text-amber-950 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-bold">
                  {t(
                    "新 API Key 已生成（明文仅展示这一次，请立即复制保存）：",
                    "New API Key created (shown ONCE — copy now):",
                  )}
                </p>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void copyText(newKeyBanner.raw_key, "new-api-key")}
                >
                  {copiedId === "new-api-key" ? <Check className="mr-1 h-3.5 w-3.5" /> : <Copy className="mr-1 h-3.5 w-3.5" />}
                  {t("复制明文 Key", "Copy Key")}
                </Button>
              </div>
              <code className="mt-2 block break-all rounded bg-black/10 p-2 font-mono text-xs">
                {newKeyBanner.raw_key}
              </code>
            </div>
          )}

          <div className="grid gap-6 lg:grid-cols-5">
            <form onSubmit={(e) => void handleCreateApiKey(e)} className="rounded-lg border border-border bg-card p-5 shadow-xs lg:col-span-2">
              <h2 className="flex items-center gap-2 border-b border-border pb-3 text-sm font-bold">
                <KeyRound className="h-4 w-4 text-primary" />
                {t("签发工作区 API Key", "Issue Workspace API Key")}
              </h2>
              <div className="mt-4 space-y-3 text-xs">
                <div>
                  <label className="mb-1 block font-semibold">{t("密钥名称", "Key Name")} *</label>
                  <input
                    value={keyName}
                    onChange={(e) => setKeyName(e.target.value)}
                    placeholder="CI Automation / Zapier"
                    className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                    required
                  />
                </div>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="mb-1 block font-semibold">{t("绑定角色", "Role")}</label>
                    <select
                      value={keyRole}
                      onChange={(e) => setKeyRole(e.target.value as typeof keyRole)}
                      className="h-9 w-full rounded-md border border-border bg-background px-2 text-xs"
                    >
                      <option value="operator">内容运营 (operator)</option>
                      <option value="admin">管理员 (admin)</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block font-semibold">{t("有效期（天）", "Expires (days)")}</label>
                    <input
                      type="number"
                      min={1}
                      max={365}
                      value={keyDays}
                      onChange={(e) => setKeyDays(e.target.value)}
                      className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                    />
                  </div>
                </div>
                <p className="text-muted-foreground">
                  {t(
                    "调用接口时在请求头携带 X-API-Key: thk_...，自动绑定当前工作区与角色权限。",
                    "Pass as X-API-Key: thk_... header. Scoped strictly to this workspace.",
                  )}
                </p>
                <Button type="submit" className="w-full" disabled={creatingKey}>
                  {creatingKey ? t("签发中…", "Issuing…") : t("生成 API Key", "Generate API Key")}
                </Button>
              </div>
            </form>

            <div className="overflow-x-auto rounded-lg border border-border bg-card shadow-xs lg:col-span-3">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-muted/50 text-muted-foreground">
                  <tr>
                    <th className="px-4 py-2.5 font-semibold">{t("名称 / 前缀", "Name / Prefix")}</th>
                    <th className="px-4 py-2.5 font-semibold">{t("角色", "Role")}</th>
                    <th className="px-4 py-2.5 font-semibold">{t("状态", "Status")}</th>
                    <th className="px-4 py-2.5 font-semibold">{t("过期时间", "Expires")}</th>
                    <th className="px-4 py-2.5 text-right font-semibold">{t("操作", "Action")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {apiKeys.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="px-4 py-8 text-center text-muted-foreground">
                        {t("暂无工作区 API Key", "No API keys issued yet")}
                      </td>
                    </tr>
                  ) : (
                    apiKeys.map((k) => (
                      <tr key={k.id}>
                        <td className="px-4 py-2.5">
                          <p className="font-semibold text-foreground">{k.name}</p>
                          <p className="font-mono text-[11px] text-muted-foreground">{k.key_prefix}••••••••</p>
                        </td>
                        <td className="px-4 py-2.5">
                          <Badge tone="muted">{k.role}</Badge>
                        </td>
                        <td className="px-4 py-2.5">
                          {k.revoked_at ? (
                            <Badge tone="danger">{t("已吊销", "Revoked")}</Badge>
                          ) : (
                            <Badge tone="success">{t("有效", "Active")}</Badge>
                          )}
                        </td>
                        <td className="px-4 py-2.5 font-mono text-muted-foreground">{fmtDate(k.expires_at)}</td>
                        <td className="px-4 py-2.5 text-right">
                          {!k.revoked_at && (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => void handleRevokeApiKey(k.id)}
                            >
                              {t("吊销", "Revoke")}
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: Team Invitations */}
      {activeTab === "invitations" && (
        <div className="space-y-4">
          {newInvBanner && (
            <div className="rounded-lg border border-emerald-300 bg-emerald-50 p-4 text-xs text-emerald-950 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="font-bold">
                      {t(
                        `已为 ${newInvBanner.email} 生成一次性邀请链接（角色：${newInvBanner.role}）`,
                        `One-time invite created for ${newInvBanner.email} (${newInvBanner.role})`,
                      )}
                    </p>
                    <Badge tone={newInvBanner.email_sent ? "success" : "muted"}>
                      {newInvBanner.email_sent
                        ? t(`邮件已自动发送 (${newInvBanner.email_provider})`, `Emailed via ${newInvBanner.email_provider}`)
                        : t("待手动发送", "Manual share")}
                    </Badge>
                  </div>
                  {newInvBanner.email_detail && (
                    <p className="text-[11px] opacity-85">{newInvBanner.email_detail}</p>
                  )}
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant="outline" onClick={() => void copyText(newInvBanner.invite_url || inviteLink, "inv-link")}>
                    {copiedId === "inv-link" ? <Check className="mr-1 h-3.5 w-3.5" /> : <Copy className="mr-1 h-3.5 w-3.5" />}
                    {t("复制加入链接", "Copy Link")}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void copyText(newInvBanner.invite_token, "inv-token")}
                  >
                    {t("仅复制 Token", "Copy Token")}
                  </Button>
                </div>
              </div>
              <code className="mt-2 block break-all rounded bg-black/10 p-2 font-mono text-xs">
                {newInvBanner.invite_url || inviteLink || newInvBanner.invite_token}
              </code>
            </div>
          )}

          <div className="grid gap-6 lg:grid-cols-5">
            <form onSubmit={(e) => void handleCreateInvitation(e)} className="rounded-lg border border-border bg-card p-5 shadow-xs lg:col-span-2">
              <h2 className="flex items-center gap-2 border-b border-border pb-3 text-sm font-bold">
                <MailPlus className="h-4 w-4 text-primary" />
                {t("邀请团队成员加入当前工作区", "Invite Member to Workspace")}
              </h2>
              <div className="mt-4 space-y-3 text-xs">
                <div>
                  <label className="mb-1 block font-semibold">{t("受邀人邮箱", "Invitee Email")} *</label>
                  <input
                    type="email"
                    value={invEmail}
                    onChange={(e) => setInvEmail(e.target.value)}
                    placeholder="teammate@company.com"
                    className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                    required
                  />
                </div>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="mb-1 block font-semibold">{t("分配角色", "Role")}</label>
                    <select
                      value={invRole}
                      onChange={(e) => setInvRole(e.target.value as typeof invRole)}
                      className="h-9 w-full rounded-md border border-border bg-background px-2 text-xs"
                    >
                      <option value="operator">内容运营 (operator)</option>
                      <option value="admin">管理员 (admin)</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block font-semibold">{t("有效期（小时）", "TTL (hours)")}</label>
                    <input
                      type="number"
                      min={1}
                      max={168}
                      value={invHours}
                      onChange={(e) => setInvHours(e.target.value)}
                      className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                    />
                  </div>
                </div>
                <Button type="submit" className="w-full" disabled={creatingInv}>
                  {creatingInv ? t("生成中…", "Generating…") : t("生成 72h 一次性邀请链接", "Generate Invite Link")}
                </Button>
              </div>
            </form>

            <div className="overflow-x-auto rounded-lg border border-border bg-card shadow-xs lg:col-span-3">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-muted/50 text-muted-foreground">
                  <tr>
                    <th className="px-4 py-2.5 font-semibold">{t("受邀邮箱", "Email")}</th>
                    <th className="px-4 py-2.5 font-semibold">{t("角色", "Role")}</th>
                    <th className="px-4 py-2.5 font-semibold">{t("状态", "Status")}</th>
                    <th className="px-4 py-2.5 font-semibold">{t("到期时间", "Expires")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {invitations.length === 0 ? (
                    <tr>
                      <td colSpan={4} className="px-4 py-8 text-center text-muted-foreground">
                        {t("暂无成员邀请记录", "No invitations yet")}
                      </td>
                    </tr>
                  ) : (
                    invitations.map((inv) => {
                      const expired = !inv.accepted_at && new Date(inv.expires_at).getTime() < Date.now();
                      return (
                        <tr key={inv.id}>
                          <td className="px-4 py-2.5 font-medium text-foreground">{inv.email}</td>
                          <td className="px-4 py-2.5">
                            <Badge tone="muted">{inv.role}</Badge>
                          </td>
                          <td className="px-4 py-2.5">
                            {inv.accepted_at ? (
                              <Badge tone="success">{t("已接受", "Accepted")}</Badge>
                            ) : expired ? (
                              <Badge tone="danger">{t("已过期", "Expired")}</Badge>
                            ) : (
                              <Badge tone="info">{t("待加入", "Pending")}</Badge>
                            )}
                          </td>
                          <td className="px-4 py-2.5 font-mono text-muted-foreground">{fmtDate(inv.expires_at)}</td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 4: Support Access Grants */}
      {activeTab === "support" && (
        <div className="grid gap-6 lg:grid-cols-5">
          <form onSubmit={(e) => void handleCreateSupportGrant(e)} className="rounded-lg border border-border bg-card p-5 shadow-xs lg:col-span-2">
            <h2 className="flex items-center gap-2 border-b border-border pb-3 text-sm font-bold">
              <Headphones className="h-4 w-4 text-primary" />
              {t("授予平台客服限时排查权限", "Grant Time-Limited Support Access")}
            </h2>
            <p className="mt-3 text-xs text-muted-foreground">
              {t(
                "默认情况下平台客服无权访问您的工作区数据。仅当需要协助排查问题时授予限时访问，且客服每次访问均会写入您的不可篡改审计日志。",
                "Platform staff have zero access by default. Grant temporary 24h access when needed; every visit is logged in your audit trail.",
              )}
            </p>
            <div className="mt-4 space-y-3 text-xs">
              <div>
                <label className="mb-1 block font-semibold">{t("客服人员邮箱", "Support Staff Email")} *</label>
                <input
                  type="email"
                  value={supportEmail}
                  onChange={(e) => setSupportEmail(e.target.value)}
                  placeholder="support@platform.internal"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold">{t("工单编号 / 排查事由", "Ticket / Reason")} *</label>
                <input
                  value={supportReason}
                  onChange={(e) => setSupportReason(e.target.value)}
                  placeholder={t("工单 #4021：排查 Meta OAuth 回调超时", "Ticket #4021: OAuth callback debug")}
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold">{t("授权时长（小时，默认 24h）", "Duration (hours)")}</label>
                <input
                  type="number"
                  min={1}
                  max={72}
                  value={supportHours}
                  onChange={(e) => setSupportHours(e.target.value)}
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                />
              </div>
              <Button type="submit" className="w-full" disabled={creatingGrant}>
                <ShieldCheck className="mr-1.5 h-4 w-4" />
                {creatingGrant ? t("授权中…", "Granting…") : t("授予限时访问权限", "Issue Support Grant")}
              </Button>
            </div>
          </form>

          <div className="overflow-x-auto rounded-lg border border-border bg-card shadow-xs lg:col-span-3">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/50 text-muted-foreground">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">{t("客服邮箱 / 事由", "Staff / Reason")}</th>
                  <th className="px-4 py-2.5 font-semibold">{t("状态", "Status")}</th>
                  <th className="px-4 py-2.5 font-semibold">{t("到期时间", "Expires")}</th>
                  <th className="px-4 py-2.5 text-right font-semibold">{t("操作", "Action")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {supportGrants.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="px-4 py-8 text-center text-muted-foreground">
                      {t("当前没有任何平台客服访问授权记录", "No support access grants issued")}
                    </td>
                  </tr>
                ) : (
                  supportGrants.map((g) => {
                    const expired = !g.revoked_at && new Date(g.expires_at).getTime() < Date.now();
                    return (
                      <tr key={g.id}>
                        <td className="px-4 py-2.5">
                          <p className="font-semibold text-foreground">{g.support_staff_email}</p>
                          <p className="text-[11px] text-muted-foreground">{g.reason}</p>
                        </td>
                        <td className="px-4 py-2.5">
                          {g.revoked_at ? (
                            <Badge tone="danger">{t("已吊销", "Revoked")}</Badge>
                          ) : expired ? (
                            <Badge tone="muted">{t("已过期", "Expired")}</Badge>
                          ) : (
                            <Badge tone="success">{t("生效中", "Active")}</Badge>
                          )}
                        </td>
                        <td className="px-4 py-2.5 font-mono text-muted-foreground">{fmtDate(g.expires_at)}</td>
                        <td className="px-4 py-2.5 text-right">
                          {!g.revoked_at && !expired && (
                            <Button size="sm" variant="outline" onClick={() => void handleRevokeGrant(g.id)}>
                              {t("提前吊销", "Revoke")}
                            </Button>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 5: Compliance Export & Danger Zone */}
      {activeTab === "compliance" && (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-lg border border-border bg-card p-5 shadow-xs">
            <h2 className="flex items-center gap-2 text-sm font-bold text-foreground">
              <Download className="h-4 w-4 text-primary" />
              {t("一键导出工作区全量合规数据包 (JSON)", "Export Workspace Data Bundle (JSON)")}
            </h2>
            <p className="mt-2 text-xs text-muted-foreground">
              {t(
                "导出当前工作区的品牌包、人设、账号元数据、全部候选稿件、发布任务、记忆库与评论记录。所有 OAuth Token 与 API 密钥均已自动脱敏，导出操作同步写入审计日志。",
                "Download all brands, personas, drafts, publish tasks, memories, and comments. OAuth tokens and secrets are stripped automatically.",
              )}
            </p>
            <Button className="mt-4" onClick={() => void handleExportData()} disabled={exporting}>
              <Download className="mr-1.5 h-4 w-4" />
              {exporting ? t("正在打包导出…", "Exporting…") : t("导出并下载 JSON 数据包", "Download JSON Export")}
            </Button>
          </div>

          <div className="rounded-lg border border-rose-300 bg-rose-50/40 p-5 shadow-xs dark:border-rose-900 dark:bg-rose-950/20">
            <h2 className="flex items-center gap-2 text-sm font-bold text-rose-700 dark:text-rose-400">
              <ShieldAlert className="h-4 w-4" />
              {t("危险操作区：注销组织（仅 Owner）", "Danger Zone: Delete Organization (Owner Only)")}
            </h2>
            <p className="mt-2 text-xs text-rose-700/90 dark:text-rose-300/90">
              {t(
                "注销组织将立即：1) 标记组织为 DELETED 并开启演练阻断；2) 断开全部 Threads 账号并清空 OAuth 凭据；3) 吊销全部工作区 API Key 与在线会话。",
                "Deleting your organization disconnects all Threads accounts, wipes OAuth tokens, and revokes every API key and active session.",
              )}
            </p>

            {isOwner ? (
              <div className="mt-4 space-y-3 text-xs">
                <div>
                  <label className="mb-1 block font-semibold text-rose-800 dark:text-rose-300">
                    {t(
                      `请输入组织标识 "${org?.slug || ""}" 以确认注销：`,
                      `Type organization slug "${org?.slug || ""}" to confirm:`,
                    )}
                  </label>
                  <input
                    value={deleteConfirmText}
                    onChange={(e) => setDeleteConfirmText(e.target.value)}
                    placeholder={org?.slug || "default-org"}
                    className="h-9 w-full rounded-md border border-rose-300 bg-background px-3 font-mono text-xs dark:border-rose-800"
                  />
                </div>
                <Button
                  variant="destructive"
                  disabled={deletingOrg || !org || deleteConfirmText.trim() !== org.slug}
                  onClick={() => void handleDeleteOrganization()}
                >
                  <Trash2 className="mr-1.5 h-4 w-4" />
                  {deletingOrg ? t("正在注销…", "Deleting…") : t("确认永久注销组织", "Permanently Delete Organization")}
                </Button>
              </div>
            ) : (
              <div className="mt-4 flex items-center gap-2 rounded-md border border-rose-200 bg-card p-3 text-xs text-muted-foreground dark:border-rose-900">
                <AlertTriangle className="h-4 w-4 shrink-0 text-rose-500" />
                {t("仅组织所有者（owner）可执行注销操作。", "Only the organization owner can delete an organization.")}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
