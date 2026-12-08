"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { Building2, CheckCircle2, MailCheck, Rocket, ShieldCheck } from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { acceptWorkspaceInvitation, selfRegisterTenant } from "@/lib/api";
import { setClientActiveWorkspaceId } from "@/lib/api/client";
import { errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";

export default function RegisterView() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const queryClient = useQueryClient();
  const { t } = useLocale();

  const [tab, setTab] = useState<"register" | "invite">("register");
  const [submitting, setSubmitting] = useState(false);

  // Self-register form
  const [organizationName, setOrganizationName] = useState("");
  const [brandName, setBrandName] = useState("");
  const [market, setMarket] = useState("US");
  const [billingEmail, setBillingEmail] = useState("");
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");

  // Invite accept form
  const [inviteToken, setInviteToken] = useState("");
  const [invUsername, setInvUsername] = useState("");
  const [invDisplayName, setInvDisplayName] = useState("");
  const [invPassword, setInvPassword] = useState("");

  useEffect(() => {
    const mode = searchParams.get("mode");
    const token = searchParams.get("token");
    if (mode === "invite" || token) {
      setTab("invite");
    }
    if (token) {
      setInviteToken(token);
    }
  }, [searchParams]);

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    if (password.length < 8) {
      toast.error(t("密码长度至少 8 位", "Password must be at least 8 characters"));
      return;
    }
    setSubmitting(true);
    try {
      const res = await selfRegisterTenant({
        organization_name: organizationName.trim(),
        brand_name: brandName.trim(),
        market: market.trim().toUpperCase() || "US",
        billing_email: billingEmail.trim() || "billing@workspace.local",
        username: username.trim(),
        display_name: displayName.trim(),
        password,
      });
      setClientActiveWorkspaceId(res.workspace_id);
      await queryClient.invalidateQueries();
      toast.success(
        t(
          `组织已创建并开通 14 天试用（品牌：${res.brand_slug}）`,
          `Organization provisioned with 14-day trial (${res.brand_slug})`,
        ),
      );
      router.push("/");
    } catch (err) {
      toast.error(t(`注册失败：${errorMessage(err)}`, `Registration failed: ${errorMessage(err)}`));
    } finally {
      setSubmitting(false);
    }
  };

  const handleAcceptInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (invPassword.length < 8) {
      toast.error(t("密码长度至少 8 位", "Password must be at least 8 characters"));
      return;
    }
    setSubmitting(true);
    try {
      const accepted = await acceptWorkspaceInvitation({
        token: inviteToken.trim(),
        username: invUsername.trim(),
        display_name: invDisplayName.trim(),
        password: invPassword,
      });
      if (accepted.workspace_id) {
        setClientActiveWorkspaceId(accepted.workspace_id);
      }
      await queryClient.invalidateQueries();
      toast.success(t("已加入工作区并自动登录", "Joined workspace and signed in"));
      router.push("/");
    } catch (err) {
      toast.error(t(`接受邀请失败：${errorMessage(err)}`, `Invite acceptance failed: ${errorMessage(err)}`));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl space-y-6 py-4">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-foreground">
              {t("自助注册新租户 / 接受团队邀请", "Self-Service Onboarding & Team Invites")}
            </h1>
            <Badge tone="info">14-Day Trial</Badge>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "一键开通隔离组织、工作区、Owner 账号与初始品牌包（默认开启演练保护模式，零误发风险）。",
              "Provision an isolated organization, workspace, owner account, and initial brand pack with dry-run safety enabled.",
            )}
          </p>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-5">
        <div className="rounded-lg border border-border bg-card p-6 shadow-xs lg:col-span-3">
          <div className="grid grid-cols-2 gap-1 rounded-md bg-muted p-1 text-xs font-semibold">
            <button
              type="button"
              onClick={() => setTab("register")}
              className={`inline-flex items-center justify-center gap-1.5 rounded py-2 transition ${
                tab === "register" ? "bg-card text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <Building2 className="h-3.5 w-3.5" aria-hidden="true" />
              {t("注册新组织", "Create Organization")}
            </button>
            <button
              type="button"
              onClick={() => setTab("invite")}
              className={`inline-flex items-center justify-center gap-1.5 rounded py-2 transition ${
                tab === "invite" ? "bg-card text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <MailCheck className="h-3.5 w-3.5" aria-hidden="true" />
              {t("凭邀请令牌加入", "Accept Invitation")}
            </button>
          </div>

          {tab === "register" ? (
            <form onSubmit={(e) => void handleRegister(e)} className="mt-5 space-y-3.5 text-sm">
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold">
                    {t("组织 / 公司名称", "Organization Name")} *
                  </label>
                  <input
                    value={organizationName}
                    onChange={(e) => setOrganizationName(e.target.value)}
                    placeholder="Nova Growth Studio"
                    className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                    required
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold">
                    {t("首个品牌名称", "Initial Brand Name")} *
                  </label>
                  <input
                    value={brandName}
                    onChange={(e) => setBrandName(e.target.value)}
                    placeholder="Nova App"
                    className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                    required
                  />
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs font-semibold">{t("目标市场", "Market")}</label>
                  <select
                    value={market}
                    onChange={(e) => setMarket(e.target.value)}
                    className="h-9 w-full rounded-md border border-border bg-background px-2.5 text-sm"
                  >
                    <option value="US">US (美区)</option>
                    <option value="UK">UK (英区)</option>
                    <option value="JP">JP (日区)</option>
                    <option value="TW">TW (台湾)</option>
                    <option value="GLOBAL">GLOBAL (全球)</option>
                  </select>
                </div>
                <div className="sm:col-span-2">
                  <label className="mb-1 block text-xs font-semibold">
                    {t("账单通知邮箱", "Billing Email")}
                  </label>
                  <input
                    type="email"
                    value={billingEmail}
                    onChange={(e) => setBillingEmail(e.target.value)}
                    placeholder="billing@novastudio.io"
                    className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  />
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold">
                    {t("Owner 用户名", "Owner Username")} *
                  </label>
                  <input
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="alex_founder"
                    pattern="^[a-zA-Z0-9_.\-]+$"
                    className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                    required
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold">
                    {t("显示姓名", "Display Name")} *
                  </label>
                  <input
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="Alex Chen"
                    className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                    required
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-semibold">
                  {t("登录密码（至少 8 位）", "Password (8+ characters)")} *
                </label>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  minLength={8}
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  required
                />
              </div>

              <Button type="submit" className="w-full" disabled={submitting}>
                <Rocket className="mr-1.5 h-4 w-4" aria-hidden="true" />
                {submitting
                  ? t("正在初始化隔离工作区…", "Provisioning workspace…")
                  : t("立即开通组织并开始 14 天试用", "Provision Organization & Start Trial")}
              </Button>
            </form>
          ) : (
            <form onSubmit={(e) => void handleAcceptInvite(e)} className="mt-5 space-y-3.5 text-sm">
              <div>
                <label className="mb-1 block text-xs font-semibold">
                  {t("一次性邀请令牌 (72 小时有效)", "One-Time Invite Token (72h TTL)")} *
                </label>
                <input
                  value={inviteToken}
                  onChange={(e) => setInviteToken(e.target.value)}
                  placeholder="inv_..."
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                  required
                />
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold">{t("用户名", "Username")} *</label>
                  <input
                    value={invUsername}
                    onChange={(e) => setInvUsername(e.target.value)}
                    pattern="^[a-zA-Z0-9_.\-]+$"
                    className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                    required
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold">{t("姓名", "Display Name")} *</label>
                  <input
                    value={invDisplayName}
                    onChange={(e) => setInvDisplayName(e.target.value)}
                    className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                    required
                  />
                </div>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold">
                  {t("设置登录密码（至少 8 位）", "Password (8+ characters)")} *
                </label>
                <input
                  type="password"
                  value={invPassword}
                  onChange={(e) => setInvPassword(e.target.value)}
                  minLength={8}
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  required
                />
              </div>
              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting ? t("加入中…", "Joining…") : t("接受邀请并登录工作区", "Accept & Sign In")}
              </Button>
            </form>
          )}
        </div>

        <div className="space-y-4 lg:col-span-2">
          <div className="rounded-lg border border-border bg-card p-5 text-xs shadow-xs">
            <h3 className="flex items-center gap-1.5 text-sm font-bold text-foreground">
              <ShieldCheck className="h-4 w-4 text-primary" aria-hidden="true" />
              {t("企业级多租户隔离保障", "Multi-Tenant SaaS Safeguards")}
            </h3>
            <ul className="mt-3 space-y-2.5 text-muted-foreground">
              <li className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                <span>
                  {t(
                    "数据全链路按 (tenant_id, workspace_id) 双键强隔离，品牌与账号互不可见。",
                    "Strict (tenant_id, workspace_id) isolation across all brands, drafts, and accounts.",
                  )}
                </span>
              </li>
              <li className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                <span>
                  {t(
                    "默认开启租户级演练模式（dry_run_mode），审核就绪后在组织设置一键切换真实发布。",
                    "Starts with dry-run protection enabled; flip to live publishing anytime in Organization Settings.",
                  )}
                </span>
              </li>
              <li className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                <span>
                  {t(
                    "支持自主配置美区 OpenAI / Anthropic / Azure LLM 路由及企业 BYOK 密钥。",
                    "Bring your own OpenAI / Anthropic / Azure / DeepSeek keys with daily token & USD caps.",
                  )}
                </span>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}
