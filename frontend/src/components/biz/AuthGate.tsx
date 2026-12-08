"use client";

import * as React from "react";
import { usePathname } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, KeyRound, Lock, MailCheck } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  acceptWorkspaceInvitation,
  fetchAuthStatus,
  loginAdmin,
  selfRegisterTenant,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";

type AuthMode = "login" | "register" | "invite";

/**
 * Displays a full-screen auth gate ONLY when backend has API_AUTH_ENABLED=true
 * and the current browser session is not yet authenticated.
 * Skips `/register` and `/platform` routes which manage their own auth flows.
 */
export function AuthGate() {
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const { t } = useLocale();
  const [mode, setMode] = React.useState<AuthMode>("login");

  // Login state
  const [username, setUsername] = React.useState("admin");
  const [password, setPassword] = React.useState("");

  // Register state
  const [regUsername, setRegUsername] = React.useState("");
  const [regDisplayName, setRegDisplayName] = React.useState("");
  const [regPassword, setRegPassword] = React.useState("");
  const [orgName, setOrgName] = React.useState("");
  const [brandName, setBrandName] = React.useState("");
  const [market, setMarket] = React.useState("US");
  const [billingEmail, setBillingEmail] = React.useState("");

  // Invite state
  const [invToken, setInvToken] = React.useState("");
  const [invUsername, setInvUsername] = React.useState("");
  const [invDisplayName, setInvDisplayName] = React.useState("");
  const [invPassword, setInvPassword] = React.useState("");

  const [submitting, setSubmitting] = React.useState(false);

  const { data } = useQuery({
    queryKey: ["auth-status"],
    queryFn: () => fetchAuthStatus(),
    staleTime: 60_000,
    retry: false,
  });

  if (pathname?.startsWith("/register") || pathname?.startsWith("/platform")) {
    return null;
  }

  if (!data || !data.auth_enabled || data.authenticated) {
    return null;
  }

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) return;
    setSubmitting(true);
    try {
      await loginAdmin(username.trim(), password);
      setPassword("");
      await queryClient.invalidateQueries();
      toast.success(t("登录成功", "Signed in"));
    } catch (err) {
      toast.error(t(`登录失败：${errorMessage(err)}`, `Sign in failed: ${errorMessage(err)}`));
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    if (regPassword.length < 8) {
      toast.error(t("密码长度至少 8 位", "Password must be at least 8 characters"));
      return;
    }
    setSubmitting(true);
    try {
      const res = await selfRegisterTenant({
        username: regUsername.trim(),
        display_name: regDisplayName.trim(),
        password: regPassword,
        organization_name: orgName.trim(),
        brand_name: brandName.trim(),
        market: market.trim().toUpperCase() || "US",
        billing_email: billingEmail.trim() || "billing@workspace.local",
      });
      setRegPassword("");
      await queryClient.invalidateQueries();
      toast.success(
        t(
          `注册成功！已开通 14 天试用（组织 ${orgName.trim()} · 品牌 ${res.brand_slug}）`,
          `Workspace created with 14-day trial (${res.brand_slug})`,
        ),
      );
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
      await acceptWorkspaceInvitation({
        token: invToken.trim(),
        username: invUsername.trim(),
        display_name: invDisplayName.trim(),
        password: invPassword,
      });
      setInvPassword("");
      await queryClient.invalidateQueries();
      toast.success(t("已接受邀请并登录工作区", "Invitation accepted, signed in"));
    } catch (err) {
      toast.error(t(`接受邀请失败：${errorMessage(err)}`, `Invite failed: ${errorMessage(err)}`));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("工作台认证", "Workspace Authentication")}
      className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-md rounded-lg border border-border bg-card p-6 text-card-foreground shadow-lg">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-md bg-primary/10 text-primary">
            <Lock className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <h2 className="text-base font-bold text-foreground">
              {t("Threads 内容运营工作台", "Threads Content Workspace")}
            </h2>
            <p className="text-xs text-muted-foreground">
              {t("多租户 SaaS 安全认证入口", "Multi-tenant SaaS Authentication")}
            </p>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-3 gap-1 rounded-md bg-muted p-1 text-xs font-medium">
          <button
            type="button"
            onClick={() => setMode("login")}
            className={`inline-flex items-center justify-center gap-1 rounded py-1.5 transition ${
              mode === "login" ? "bg-card text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
            {t("登录", "Sign In")}
          </button>
          <button
            type="button"
            onClick={() => setMode("register")}
            className={`inline-flex items-center justify-center gap-1 rounded py-1.5 transition ${
              mode === "register" ? "bg-card text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <Building2 className="h-3.5 w-3.5" aria-hidden="true" />
            {t("注册组织", "Sign Up")}
          </button>
          <button
            type="button"
            onClick={() => setMode("invite")}
            className={`inline-flex items-center justify-center gap-1 rounded py-1.5 transition ${
              mode === "invite" ? "bg-card text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <MailCheck className="h-3.5 w-3.5" aria-hidden="true" />
            {t("接受邀请", "Invite")}
          </button>
        </div>

        {mode === "login" && (
          <form onSubmit={(e) => void handleLogin(e)} className="mt-4 space-y-3.5">
            <div>
              <label htmlFor="auth-username" className="mb-1 block text-xs font-semibold text-foreground">
                {t("用户名", "Username")}
              </label>
              <input
                id="auth-username"
                autoFocus
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                required
              />
            </div>
            <div>
              <label htmlFor="auth-password" className="mb-1 block text-xs font-semibold text-foreground">
                {t("密码", "Password")}
              </label>
              <input
                id="auth-password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                required
              />
            </div>
            <Button type="submit" className="w-full" disabled={submitting || !password}>
              {submitting ? t("登录中…", "Signing in…") : t("登录工作台", "Sign In")}
            </Button>
          </form>
        )}

        {mode === "register" && (
          <form onSubmit={(e) => void handleRegister(e)} className="mt-4 space-y-2.5">
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="mb-1 block text-xs font-semibold">{t("组织名称", "Organization")}</label>
                <input
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  placeholder="Acme Studio"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold">{t("首个品牌名", "First Brand")}</label>
                <input
                  value={brandName}
                  onChange={(e) => setBrandName(e.target.value)}
                  placeholder="Acme"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  required
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="mb-1 block text-xs font-semibold">{t("用户名", "Username")}</label>
                <input
                  value={regUsername}
                  onChange={(e) => setRegUsername(e.target.value)}
                  placeholder="founder"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold">{t("显示姓名", "Display Name")}</label>
                <input
                  value={regDisplayName}
                  onChange={(e) => setRegDisplayName(e.target.value)}
                  placeholder="Alex"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  required
                />
              </div>
            </div>
            <div className="grid grid-cols-3 gap-2.5">
              <div>
                <label className="mb-1 block text-xs font-semibold">{t("目标市场", "Market")}</label>
                <input
                  value={market}
                  onChange={(e) => setMarket(e.target.value)}
                  placeholder="US"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm uppercase"
                  required
                />
              </div>
              <div className="col-span-2">
                <label className="mb-1 block text-xs font-semibold">{t("账单邮箱", "Billing Email")}</label>
                <input
                  type="email"
                  value={billingEmail}
                  onChange={(e) => setBillingEmail(e.target.value)}
                  placeholder="ops@company.com"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                />
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold">{t("登录密码（≥8位）", "Password (8+ chars)")}</label>
              <input
                type="password"
                value={regPassword}
                onChange={(e) => setRegPassword(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                minLength={8}
                required
              />
            </div>
            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting ? t("创建中…", "Creating…") : t("免费创建组织（含 14 天试用）", "Start 14-Day Free Trial")}
            </Button>
          </form>
        )}

        {mode === "invite" && (
          <form onSubmit={(e) => void handleAcceptInvite(e)} className="mt-4 space-y-2.5">
            <div>
              <label className="mb-1 block text-xs font-semibold">{t("邀请令牌 (inv_...)", "Invite Token")}</label>
              <input
                value={invToken}
                onChange={(e) => setInvToken(e.target.value)}
                placeholder="inv_..."
                className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-xs"
                required
              />
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="mb-1 block text-xs font-semibold">{t("用户名", "Username")}</label>
                <input
                  value={invUsername}
                  onChange={(e) => setInvUsername(e.target.value)}
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold">{t("姓名", "Display Name")}</label>
                <input
                  value={invDisplayName}
                  onChange={(e) => setInvDisplayName(e.target.value)}
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  required
                />
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold">{t("设置密码（≥8位）", "Set Password (8+ chars)")}</label>
              <input
                type="password"
                value={invPassword}
                onChange={(e) => setInvPassword(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                minLength={8}
                required
              />
            </div>
            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting ? t("加入中…", "Joining…") : t("接受邀请并加入工作区", "Accept Invitation")}
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}
