"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import {
  AccountItem,
  ApiSelfTestLogItem,
  MetaAppConfigItem,
  fetchAccounts,
  fetchMetaAppConfig,
  fetchSelfTestLogs,
  runApiSelfTest,
  updateMetaAppConfig,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";

export default function TestApiPage() {
  const [config, setConfig] = useState<MetaAppConfigItem | null>(null);
  const [accounts, setAccounts] = useState<AccountItem[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState<string>("");
  const [filterBySelected, setFilterBySelected] = useState(false);
  const [logs, setLogs] = useState<ApiSelfTestLogItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [banner, setBanner] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Meta App form
  const [appName, setAppName] = useState("");
  const [appId, setAppId] = useState("");
  const [appSecret, setAppSecret] = useState("");
  const [redirectUri, setRedirectUri] = useState("");

  const loadAll = useCallback(
    async (overrideFilterAccountId?: string) => {
      setLoading(true);
      try {
        const [cfg, accs, logList] = await Promise.all([
          fetchMetaAppConfig(),
          fetchAccounts(),
          fetchSelfTestLogs(overrideFilterAccountId),
        ]);
        setConfig(cfg);
        setAccounts(accs);
        setLogs(logList);
        setAppName(cfg.app_name);
        setAppId(cfg.threads_app_id);
        setRedirectUri(cfg.redirect_uri);
        if (accs.length > 0) {
          setSelectedAccountId((prev) => (prev && accs.some((a) => a.id === prev) ? prev : accs[0].id));
        }
      } catch (err) {
        setBanner({ type: "error", text: `加载 Test API 状态失败：${err instanceof Error ? err.message : String(err)}` });
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    void loadAll(filterBySelected ? selectedAccountId || undefined : undefined);
  }, [loadAll, filterBySelected, selectedAccountId]);

  const handleSaveConfig = async () => {
    setLoading(true);
    setBanner(null);
    try {
      const updated = await updateMetaAppConfig({
        app_name: appName.trim(),
        threads_app_id: appId.trim(),
        threads_app_secret: appSecret.trim() || undefined,
        redirect_uri: redirectUri.trim(),
      });
      setConfig(updated);
      setAppSecret("");
      toast.success("Meta 应用配置已保存（App Secret 已加密保护）");
    } catch (err) {
      toast.error(`保存失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleSelfTest = async (testType: "verify_token" | "simulate_publish" | "check_quota") => {
    if (!selectedAccountId) {
      setBanner({ type: "error", text: "请先选择一个待诊断的 Threads 账号（或先前往「账号与人设」新增账号）。" });
      return;
    }
    setLoading(true);
    setBanner(null);
    try {
      const res = await runApiSelfTest({ account_id: selectedAccountId, test_type: testType });
      if (res.passed) {
        toast.success(`[${res.test_type}] ${res.summary}`);
      } else {
        toast.error(`[${res.test_type}] ${res.summary}`);
      }
      await loadAll(filterBySelected ? selectedAccountId : undefined);
    } catch (err) {
      toast.error(`诊断异常：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const selectedAccount = accounts.find((a) => a.id === selectedAccountId) || null;
  const accountHandleMap = new Map(accounts.map((a) => [a.id, a.handle]));

  return (
    <main className="space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-lg font-bold text-foreground">集成与诊断</h1>
          <p className="mt-0.5 text-xs text-muted-foreground">
            维护全局 Meta Threads 应用凭据，对指定账号执行令牌保活、模拟发布预检与额度查询，并留存诊断日志。
          </p>
        </div>
        <Link
          href="/settings/accounts"
          className="rounded-md border border-primary/25 bg-primary/10 px-3.5 py-2 text-xs font-semibold text-primary hover:bg-primary/15"
        >
          维护 Threads 账号 →
        </Link>
      </div>

      {banner && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs font-medium ${banner.type === "success"
              ? "border-emerald-200 bg-emerald-50 text-emerald-900"
              : "border-rose-200 bg-rose-50 text-rose-900"
            }`}
        >
          {banner.text}
        </div>
      )}

      {/* 1. Meta App Config */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-bold text-foreground">1. 全局 Meta 应用凭据</h2>
          {config && (
            <span className="font-mono text-xs text-slate-500">当前 Secret：{config.threads_app_secret_masked}</span>
          )}
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <input
            value={appName}
            onChange={(e) => setAppName(e.target.value)}
            placeholder="应用名称"
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            value={appId}
            onChange={(e) => setAppId(e.target.value)}
            placeholder="Threads App ID"
            className="rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
          />
          <input
            type="password"
            value={appSecret}
            onChange={(e) => setAppSecret(e.target.value)}
            placeholder="新 Threads App Secret（留空不改）"
            className="rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
          />
          <input
            value={redirectUri}
            onChange={(e) => setRedirectUri(e.target.value)}
            placeholder="OAuth Redirect URI"
            className="rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
          />
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="text-slate-500">必需权限：{(config?.required_scopes || []).join(", ")}</span>
          <button
            onClick={() => void handleSaveConfig()}
            disabled={loading}
            className="rounded-lg bg-slate-900 px-4 py-1.5 font-semibold text-white hover:bg-slate-800"
          >
            保存应用配置
          </button>
        </div>
      </section>

      {/* 2. Single-Account Diagnostic Runner (no duplicate full account table) */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-foreground">2. 一键接口诊断</h2>
          <span className="text-xs text-muted-foreground">
            账号新增、令牌更换与 Tester 邀请状态请在「Threads 账号」统一维护
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <select
            value={selectedAccountId}
            onChange={(e) => setSelectedAccountId(e.target.value)}
            className="min-w-[280px] rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-800"
          >
            {accounts.length === 0 ? (
              <option value="">暂无已配置账号</option>
            ) : (
              accounts.map((acc) => (
                <option key={acc.id} value={acc.id}>
                  {acc.handle} ({acc.role} · {acc.status} · 剩余 {acc.token_expires_in_days} 天)
                </option>
              ))
            )}
          </select>

          <button
            onClick={() => void handleSelfTest("verify_token")}
            disabled={loading || !selectedAccountId}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-40"
          >
            验证 Token &amp; 28天保活 (/v1.0/me)
          </button>
          <button
            onClick={() => void handleSelfTest("simulate_publish")}
            disabled={loading || !selectedAccountId}
            className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-2 text-xs font-semibold text-emerald-800 hover:bg-emerald-100 disabled:opacity-40"
          >
            模拟发布预检
          </button>
          <button
            onClick={() => void handleSelfTest("check_quota")}
            disabled={loading || !selectedAccountId}
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
          >
            查 24h 剩余发帖额度
          </button>
        </div>

        {selectedAccount && (
          <div className="mt-4 flex flex-wrap items-center gap-4 rounded-xl bg-slate-50 px-4 py-2.5 text-xs text-slate-600">
            <span>
              当前诊断对象：<strong className="font-mono text-slate-900">{selectedAccount.handle}</strong>
            </span>
            <span>
              Tester 邀请：<strong>{selectedAccount.tester_invite_status}</strong>
            </span>
            <span>
              Token：<code className="font-mono">{selectedAccount.token_masked}</code>
            </span>
            <span className={selectedAccount.token_expires_in_days <= 7 ? "font-bold text-rose-600" : ""}>
              剩余有效期：{selectedAccount.token_expires_in_days} 天
            </span>
            <span>
              最近保活：
              {selectedAccount.last_permission_check_at
                ? new Date(selectedAccount.last_permission_check_at).toLocaleString()
                : "尚未校验"}
            </span>
          </div>
        )}
      </section>

      {/* 3. Self-test Audit Logs */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-slate-900">3. 接口自测审计日志（{logs.length}）</h2>
          <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={filterBySelected}
              onChange={(e) => setFilterBySelected(e.target.checked)}
              disabled={!selectedAccountId}
            />
            仅看当前选中账号 ({selectedAccount?.handle || "-"})
          </label>
        </div>
        <div className="space-y-2 text-xs">
          {logs.length === 0 ? (
            <p className="text-slate-400">暂无自测记录，选择账号后点击上方诊断按钮即可触发。</p>
          ) : (
            logs.map((log) => (
              <div key={log.id} className="flex items-start justify-between gap-3 rounded-lg bg-slate-50 px-3 py-2">
                <div>
                  <span
                    className={`mr-2 rounded px-1.5 py-0.5 font-mono text-[11px] font-bold ${log.passed ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"
                      }`}
                  >
                    {log.passed ? "PASS" : "FAIL"}
                  </span>
                  {log.account_id && (
                    <span className="mr-2 rounded bg-white px-1.5 py-0.5 font-mono text-[11px] text-slate-600">
                      {accountHandleMap.get(log.account_id) || log.account_id}
                    </span>
                  )}
                  <span className="font-mono font-semibold text-slate-700">{log.test_type}</span>
                  <span className="ml-2 text-slate-700">{log.summary}</span>
                </div>
                <span className="shrink-0 font-mono text-[11px] text-slate-400">
                  {new Date(log.created_at).toLocaleString()}
                </span>
              </div>
            ))
          )}
        </div>
      </section>
    </main>
  );
}
