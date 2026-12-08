"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import {
  Activity,
  CheckCircle2,
  Plug,
  RefreshCw,
  Send,
  ShieldCheck,
  XCircle,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  fetchAccounts,
  fetchMetaAppConfig,
  fetchSelfTestLogs,
  runApiSelfTest,
  updateMetaAppConfig,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";

const metaConfigSchema = z.object({
  app_name: z.string().min(1, "请填写应用名称"),
  threads_app_id: z.string().min(1, "请填写 Threads App ID"),
  threads_app_secret: z.string(),
  redirect_uri: z.string().url("请输入合法的回调 URL（含 http:// 或 https://）"),
});

type MetaConfigValues = z.infer<typeof metaConfigSchema>;

export default function IntegrationsView() {
  const queryClient = useQueryClient();
  const { t } = useLocale();
  const [selectedAccountId, setSelectedAccountId] = useState<string>("");
  const [filterBySelected, setFilterBySelected] = useState(false);
  const [runningTest, setRunningTest] = useState<string | null>(null);

  const { data: config, isLoading: cfgLoading } = useQuery({
    queryKey: ["meta-app-config"],
    queryFn: () => fetchMetaAppConfig(),
    staleTime: 60_000,
  });

  const { data: accounts = [] } = useQuery({
    queryKey: ["accounts"],
    queryFn: () => fetchAccounts(),
    staleTime: 60_000,
  });

  useEffect(() => {
    if (!selectedAccountId && accounts.length > 0) {
      setSelectedAccountId(accounts[0].id);
    }
  }, [accounts, selectedAccountId]);

  const {
    data: logs = [],
    isLoading: logsLoading,
    isFetching: logsFetching,
    refetch: refetchLogs,
  } = useQuery({
    queryKey: ["selftest-logs", filterBySelected ? selectedAccountId : "all"],
    queryFn: () => fetchSelfTestLogs(filterBySelected ? selectedAccountId || undefined : undefined),
    staleTime: 15_000,
  });

  const form = useForm<MetaConfigValues>({
    resolver: zodResolver(metaConfigSchema),
    defaultValues: {
      app_name: "",
      threads_app_id: "",
      threads_app_secret: "",
      redirect_uri: "http://localhost:8001/api/v1/oauth/callback",
    },
  });

  useEffect(() => {
    if (config) {
      form.reset({
        app_name: config.app_name || "",
        threads_app_id: config.threads_app_id || "",
        threads_app_secret: "",
        redirect_uri: config.redirect_uri || "http://localhost:8001/api/v1/oauth/callback",
      });
    }
  }, [config, form]);

  const onSaveConfig = async (values: MetaConfigValues) => {
    try {
      await updateMetaAppConfig({
        app_name: values.app_name.trim(),
        threads_app_id: values.threads_app_id.trim(),
        threads_app_secret: values.threads_app_secret.trim() || undefined,
        redirect_uri: values.redirect_uri.trim(),
      });
      form.setValue("threads_app_secret", "");
      await queryClient.invalidateQueries({ queryKey: ["meta-app-config"] });
      toast.success("Meta 应用凭据已保存（密钥已加密存储）");
    } catch (err) {
      toast.error(`保存配置失败：${errorMessage(err)}`);
    }
  };

  const handleSelfTest = async (testType: "verify_token" | "simulate_publish" | "check_quota") => {
    if (!selectedAccountId) {
      toast.error("请先选择一个待诊断的 Threads 账号（或先前往「Threads 账号」新增账号）。");
      return;
    }
    setRunningTest(testType);
    try {
      const res = await runApiSelfTest({ account_id: selectedAccountId, test_type: testType });
      await queryClient.invalidateQueries({ queryKey: ["selftest-logs"] });
      await queryClient.invalidateQueries({ queryKey: ["overview"] });
      if (res.passed) {
        toast.success(`诊断通过：${res.summary}`);
      } else {
        toast.warning(`诊断未通过：${res.summary}`);
      }
    } catch (err) {
      toast.error(`执行诊断失败：${errorMessage(err)}`);
    } finally {
      setRunningTest(null);
    }
  };

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <Plug className="h-5 w-5 text-primary" aria-hidden="true" />
            {t("集成与接口诊断", "Integrations & Diagnostics")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "配置 Meta Threads 开放平台应用凭据，一键检测账号授权连通性、发帖配额与演练发布链路",
              "Configure Meta Threads App credentials and run token, quota, and dry-run publish self-tests",
            )}
          </p>
        </div>
        <Button variant="outline" size="sm" asChild>
          <Link href="/settings/accounts">{t("前往账号管理 →", "Manage Accounts →")}</Link>
        </Button>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Left: Meta App Credentials Form */}
        <section className="rounded-lg border border-border bg-white p-5 shadow-sm lg:col-span-5">
          <h2 className="text-base font-bold text-foreground">Meta 应用凭据</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            用于 OAuth 授权续期与官方接口调用，App Secret 保存后将以脱敏形式展示
          </p>

          {cfgLoading ? (
            <div className="mt-4 space-y-3">
              {[1, 2, 3].map((n) => (
                <div key={n} className="h-10 animate-pulse rounded bg-muted" />
              ))}
            </div>
          ) : (
            <form onSubmit={form.handleSubmit(onSaveConfig)} className="mt-4 space-y-3.5 text-sm">
              <div>
                <label htmlFor="meta-app-name" className="mb-1 block text-xs font-semibold text-foreground">
                  应用名称 *
                </label>
                <input
                  id="meta-app-name"
                  {...form.register("app_name")}
                  className="h-9 w-full rounded-md border border-border px-3 text-sm"
                />
                {form.formState.errors.app_name && (
                  <p className="mt-1 text-xs text-danger">{form.formState.errors.app_name.message}</p>
                )}
              </div>

              <div>
                <label htmlFor="meta-app-id" className="mb-1 block text-xs font-semibold text-foreground">
                  Threads App ID *
                </label>
                <input
                  id="meta-app-id"
                  {...form.register("threads_app_id")}
                  className="h-9 w-full rounded-md border border-border px-3 font-mono text-xs"
                />
                {form.formState.errors.threads_app_id && (
                  <p className="mt-1 text-xs text-danger">{form.formState.errors.threads_app_id.message}</p>
                )}
              </div>

              <div>
                <label htmlFor="meta-app-secret" className="mb-1 block text-xs font-semibold text-foreground">
                  App Secret（当前：{config?.threads_app_secret_masked || "未设置"}）
                </label>
                <input
                  id="meta-app-secret"
                  type="password"
                  autoComplete="off"
                  {...form.register("threads_app_secret")}
                  placeholder="留空则保持原密钥不变"
                  className="h-9 w-full rounded-md border border-border px-3 font-mono text-xs"
                />
              </div>

              <div>
                <label htmlFor="meta-redirect" className="mb-1 block text-xs font-semibold text-foreground">
                  OAuth 回调地址 *
                </label>
                <input
                  id="meta-redirect"
                  {...form.register("redirect_uri")}
                  className="h-9 w-full rounded-md border border-border px-3 font-mono text-xs"
                />
                {form.formState.errors.redirect_uri && (
                  <p className="mt-1 text-xs text-danger">{form.formState.errors.redirect_uri.message}</p>
                )}
              </div>

              <div className="pt-1">
                <Button type="submit" size="sm" disabled={form.formState.isSubmitting}>
                  {form.formState.isSubmitting ? "保存中…" : "保存应用凭据"}
                </Button>
              </div>
            </form>
          )}
        </section>

        {/* Right: Interactive Account Self-Test & Logs */}
        <section className="space-y-4 lg:col-span-7">
          <div className="rounded-lg border border-border bg-white p-5 shadow-sm space-y-4">
            <div>
              <h2 className="text-base font-bold text-foreground">账号链路诊断</h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                选择账号后可一键验证 Token 权限、查询 24h 安全配额或跑通演练发布
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <select
                aria-label="选择待诊断账号"
                value={selectedAccountId}
                onChange={(e) => setSelectedAccountId(e.target.value)}
                className="h-9 flex-1 min-w-[200px] rounded-md border border-border bg-white px-3 text-xs"
              >
                {accounts.length === 0 && <option value="">暂无已接入账号</option>}
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    @{a.handle.replace(/^@/, "")} ({a.display_name})
                  </option>
                ))}
              </select>

              <Button
                variant="outline"
                size="sm"
                disabled={runningTest !== null}
                onClick={() => void handleSelfTest("verify_token")}
              >
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                {runningTest === "verify_token" ? "检测中…" : "校验凭证"}
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={runningTest !== null}
                onClick={() => void handleSelfTest("check_quota")}
              >
                <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                {runningTest === "check_quota" ? "检测中…" : "查询配额"}
              </Button>
              <Button
                size="sm"
                disabled={runningTest !== null}
                onClick={() => void handleSelfTest("simulate_publish")}
              >
                <Send className="h-3.5 w-3.5" aria-hidden="true" />
                {runningTest === "simulate_publish" ? "测试中…" : "演练发布链路"}
              </Button>
            </div>
          </div>

          <div className="rounded-lg border border-border bg-white p-5 shadow-sm">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-foreground">近期诊断日志（{logs.length}）</h3>
              <div className="flex items-center gap-3 text-xs">
                <label className="flex items-center gap-1.5 text-muted-foreground">
                  <input
                    type="checkbox"
                    checked={filterBySelected}
                    onChange={(e) => setFilterBySelected(e.target.checked)}
                  />
                  仅看当前选中账号
                </label>
                <Button variant="ghost" size="sm" onClick={() => void refetchLogs()} disabled={logsFetching}>
                  <RefreshCw className={`h-3.5 w-3.5 ${logsFetching ? "animate-spin" : ""}`} aria-hidden="true" />
                  刷新
                </Button>
              </div>
            </div>

            {logsLoading ? (
              <div className="space-y-2">
                {[1, 2, 3].map((n) => (
                  <div key={n} className="h-12 animate-pulse rounded bg-muted/60" />
                ))}
              </div>
            ) : logs.length === 0 ? (
              <p className="py-6 text-center text-sm text-muted-foreground">暂无诊断记录。</p>
            ) : (
              <ul className="max-h-[400px] space-y-2 overflow-y-auto pr-1">
                {logs.map((l) => (
                  <li
                    key={l.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-slate-50/60 px-3.5 py-2.5 text-xs"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      {l.passed ? (
                        <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
                      ) : (
                        <XCircle className="h-4 w-4 shrink-0 text-rose-600" aria-hidden="true" />
                      )}
                      <Badge tone={l.passed ? "success" : "danger"}>{l.test_type}</Badge>
                      <span className="truncate text-foreground">{l.summary}</span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}
