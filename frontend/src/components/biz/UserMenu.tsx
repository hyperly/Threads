"use client";

import Link from "next/link";
import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import * as Dialog from "@radix-ui/react-dialog";
import { Building2, KeyRound, LogOut, Shield, Users, X } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { changeOwnPassword, fetchAuthStatus, logoutAdmin, logoutAllSessions, UserRole } from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";

const ROLE_META: Record<UserRole, { label: string; tone: "default" | "info" | "muted" }> = {
  owner: { label: "管理员", tone: "default" },
  admin: { label: "管理员", tone: "default" },
  operator: { label: "内容运营", tone: "info" },
  reviewer: { label: "内容运营", tone: "info" },
  editor: { label: "内容运营", tone: "info" },
};

export function UserMenu() {
  const queryClient = useQueryClient();
  const [pwdOpen, setPwdOpen] = React.useState(false);
  const [currentPwd, setCurrentPwd] = React.useState("");
  const [newPwd, setNewPwd] = React.useState("");
  const [savingPwd, setSavingPwd] = React.useState(false);

  const { data: auth } = useQuery({
    queryKey: ["auth-status"],
    queryFn: () => fetchAuthStatus(),
    staleTime: 60_000,
    retry: false,
  });

  const role = (auth?.role || "admin") as UserRole;
  const meta = ROLE_META[role] ?? ROLE_META.operator;
  const displayName = auth?.display_name || auth?.username || "本地运营";
  const canChangePwd = Boolean(
    auth?.auth_enabled && auth.authenticated && auth.user_id && !["local-dev", "env-admin", "api-key"].includes(auth.user_id),
  );

  const handleLogout = async () => {
    try {
      await logoutAdmin();
      await queryClient.invalidateQueries();
      toast.success("已安全退出登录");
    } catch (err) {
      toast.error(`退出失败：${errorMessage(err)}`);
    }
  };

  const handleLogoutAll = async () => {
    try {
      const res = await logoutAllSessions();
      await queryClient.invalidateQueries();
      toast.success(`已退出全部设备（吊销 ${res.revoked_count} 个在线会话）`);
    } catch (err) {
      toast.error(`操作失败：${errorMessage(err)}`);
    }
  };

  const handleSavePwd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newPwd.length < 8) {
      toast.error("新密码长度至少 8 位");
      return;
    }
    setSavingPwd(true);
    try {
      await changeOwnPassword({ current_password: currentPwd, new_password: newPwd });
      setCurrentPwd("");
      setNewPwd("");
      setPwdOpen(false);
      toast.success("密码已更新，下次登录请使用新密码");
    } catch (err) {
      toast.error(`修改密码失败：${errorMessage(err)}`);
    } finally {
      setSavingPwd(false);
    }
  };

  return (
    <>
      <DropdownMenu.Root>
        <DropdownMenu.Trigger asChild>
          <button
            type="button"
            aria-label="当前账号菜单"
            className="inline-flex items-center gap-2 rounded-md border border-border bg-white px-2.5 py-1 text-xs font-medium text-foreground transition hover:bg-muted"
          >
            <span className="flex h-6 w-6 items-center justify-center rounded-full bg-primary/15 text-[11px] font-bold text-primary">
              {displayName.slice(0, 1).toUpperCase()}
            </span>
            <span className="hidden max-w-[96px] truncate sm:inline">{displayName}</span>
            <Badge tone={meta.tone} className="hidden px-1.5 py-0 text-[11px] md:inline-flex">
              {meta.label}
            </Badge>
          </button>
        </DropdownMenu.Trigger>

        <DropdownMenu.Portal>
          <DropdownMenu.Content
            align="end"
            sideOffset={6}
            className="z-50 w-56 rounded-lg border border-border bg-white p-1.5 text-xs shadow-md"
          >
            <div className="border-b border-border px-2.5 py-2">
              <p className="font-semibold text-foreground">{displayName}</p>
              <p className="mt-0.5 flex items-center justify-between text-muted-foreground">
                <span className="font-mono">@{auth?.username || "local-dev"}</span>
                <span>{auth?.auth_enabled ? meta.label : "本地免登模式"}</span>
              </p>
            </div>

            {(role === "owner" || role === "admin") && (
              <>
                <DropdownMenu.Item asChild>
                  <Link
                    href="/settings/organization"
                    className="mt-1 flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-2 text-foreground outline-none hover:bg-muted"
                  >
                    <Building2 className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                    组织治理与合规
                  </Link>
                </DropdownMenu.Item>
                <DropdownMenu.Item asChild>
                  <Link
                    href="/settings/members"
                    className="flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-2 text-foreground outline-none hover:bg-muted"
                  >
                    <Users className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                    成员与权限管理
                  </Link>
                </DropdownMenu.Item>
              </>
            )}

            {canChangePwd && (
              <DropdownMenu.Item
                onSelect={() => setPwdOpen(true)}
                className="flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-2 text-foreground outline-none hover:bg-muted"
              >
                <KeyRound className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
                修改登录密码
              </DropdownMenu.Item>
            )}

            {!auth?.auth_enabled && (
              <div className="mt-1 flex items-start gap-1.5 rounded-md bg-muted/60 px-2.5 py-2 text-[11px] text-muted-foreground">
                <Shield className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
                <span>在 .env 设置 API_AUTH_ENABLED=true 即可开启团队登录与 RBAC 鉴权</span>
              </div>
            )}

            {auth?.auth_enabled && auth.authenticated && (
              <>
                <DropdownMenu.Item
                  onSelect={() => void handleLogoutAll()}
                  className="mt-1 flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-2 text-amber-700 outline-none hover:bg-amber-50"
                >
                  <Shield className="h-3.5 w-3.5" aria-hidden="true" />
                  踢出全部在线设备
                </DropdownMenu.Item>
                <DropdownMenu.Item
                  onSelect={() => void handleLogout()}
                  className="flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-2 text-rose-600 outline-none hover:bg-rose-50"
                >
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  退出登录
                </DropdownMenu.Item>
              </>
            )}
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>

      <Dialog.Root open={pwdOpen} onOpenChange={setPwdOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[92vw] max-w-sm -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-white p-5 shadow-md focus:outline-none">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <Dialog.Title className="text-base font-bold text-foreground">修改登录密码</Dialog.Title>
              <Dialog.Close asChild>
                <button type="button" aria-label="关闭弹窗" className="rounded p-1 text-muted-foreground hover:bg-muted">
                  <X className="h-4 w-4" />
                </button>
              </Dialog.Close>
            </div>
            <form onSubmit={(e) => void handleSavePwd(e)} className="mt-4 space-y-3 text-sm">
              <div>
                <label htmlFor="cur-pwd" className="mb-1 block text-xs font-semibold text-foreground">
                  当前密码
                </label>
                <input
                  id="cur-pwd"
                  type="password"
                  value={currentPwd}
                  onChange={(e) => setCurrentPwd(e.target.value)}
                  className="h-9 w-full rounded-md border border-border px-3 text-sm"
                />
              </div>
              <div>
                <label htmlFor="new-pwd" className="mb-1 block text-xs font-semibold text-foreground">
                  新密码（至少 8 位）
                </label>
                <input
                  id="new-pwd"
                  type="password"
                  value={newPwd}
                  onChange={(e) => setNewPwd(e.target.value)}
                  className="h-9 w-full rounded-md border border-border px-3 text-sm"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" size="sm" onClick={() => setPwdOpen(false)}>
                  取消
                </Button>
                <Button type="submit" size="sm" disabled={savingPwd || !currentPwd || newPwd.length < 8}>
                  {savingPwd ? "提交中…" : "确认修改"}
                </Button>
              </div>
            </form>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </>
  );
}
