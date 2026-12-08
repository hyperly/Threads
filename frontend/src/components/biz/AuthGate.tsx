"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { fetchAuthStatus, loginAdmin } from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";

/**
 * Displays a full-screen login gate ONLY when backend has API_AUTH_ENABLED=true
 * and the current browser session is not yet authenticated.
 */
export function AuthGate() {
  const queryClient = useQueryClient();
  const [username, setUsername] = React.useState("admin");
  const [password, setPassword] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);

  const { data } = useQuery({
    queryKey: ["auth-status"],
    queryFn: () => fetchAuthStatus(),
    staleTime: 60_000,
    retry: false,
  });

  if (!data || !data.auth_enabled || data.authenticated) {
    return null;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) return;
    setSubmitting(true);
    try {
      await loginAdmin(username.trim(), password);
      setPassword("");
      await queryClient.invalidateQueries();
      toast.success("登录成功");
    } catch (err) {
      toast.error(`登录失败：${errorMessage(err)}`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="管理员登录"
      className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-sm rounded-lg border border-border bg-white p-6 shadow-md">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-md bg-primary/10 text-primary">
            <Lock className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <h2 className="text-base font-bold text-foreground">Threads 内容运营工作台</h2>
            <p className="text-xs text-muted-foreground">已启用安全认证，请先登录</p>
          </div>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-5 space-y-3.5">
          <div>
            <label htmlFor="auth-username" className="mb-1 block text-xs font-semibold text-foreground">
              用户名
            </label>
            <input
              id="auth-username"
              autoFocus
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="h-9 w-full rounded-md border border-border px-3 text-sm"
            />
          </div>
          <div>
            <label htmlFor="auth-password" className="mb-1 block text-xs font-semibold text-foreground">
              密码
            </label>
            <input
              id="auth-password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="h-9 w-full rounded-md border border-border px-3 text-sm"
            />
          </div>
          <Button type="submit" className="w-full" disabled={submitting || !password}>
            {submitting ? "登录中…" : "登录工作台"}
          </Button>
        </form>
      </div>
    </div>
  );
}
