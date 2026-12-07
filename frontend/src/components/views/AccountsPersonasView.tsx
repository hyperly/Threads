"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { StatusBadge } from "@/components/biz/StatusBadge";
import {
  AccountItem,
  BrandItem,
  PersonaItem,
  createAccount,
  createPersona,
  deleteAccount,
  deletePersona,
  fetchAccounts,
  fetchBrands,
  fetchPersonas,
  refreshAccountToken,
  updateAccount,
  updatePersona,
  verifyAccount,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { ACCOUNT_STATUS } from "@/lib/dictionaries/status";

const ALL_GENRES = ["short-story", "chat-log", "profile-card", "ask"] as const;
const TIMEZONE_PRESETS: Array<{ value: string; label: string }> = [
  { value: "America/New_York", label: "America/New_York（美东 / 纽约）" },
  { value: "America/Chicago", label: "America/Chicago（美中 / 芝加哥）" },
  { value: "America/Denver", label: "America/Denver（美山 / 丹佛）" },
  { value: "America/Los_Angeles", label: "America/Los_Angeles（美西 / 洛杉矶）" },
  { value: "Europe/London", label: "Europe/London（英国 / 伦敦）" },
  { value: "Asia/Shanghai", label: "Asia/Shanghai（中国 / 北京）" },
];

function formatPrRatioHint(pctVal: number): string {
  const pct = Math.max(0, Math.min(100, Math.round(pctVal)));
  if (pct === 0) return "当前 0%：纯日常号，严格不生成 PR 贴";
  if (pct === 100) return "当前 100%：允许全部发 PR 贴";
  const cycle = Math.max(1, Math.round(100 / pct));
  const daily = Math.max(0, cycle - 1);
  return `当前 ${pct}%：约每发 ${cycle} 条帖，包含 ${daily} 条日常贴 + 1 条 PR 贴`;
}

function parsePctToRatio(raw: string, fallback = 0.2): number {
  const trimmed = raw.trim();
  if (trimmed === "") return fallback;
  const n = Number(trimmed);
  if (!Number.isFinite(n)) return fallback;
  const clamped = Math.max(0, Math.min(100, n));
  return Math.round(clamped) / 100;
}

export default function AccountsPersonasView({
  initialTab = "accounts",
  singleMode,
}: {
  initialTab?: "accounts" | "personas";
  singleMode?: "accounts" | "personas";
}) {
  const [activeTab, setActiveTab] = useState<"accounts" | "personas">(singleMode ?? initialTab);
  const [confirmDeleteAcc, setConfirmDeleteAcc] = useState<AccountItem | null>(null);
  const [confirmDeletePersona, setConfirmDeletePersona] = useState<PersonaItem | null>(null);
  const [accounts, setAccounts] = useState<AccountItem[]>([]);
  const [brands, setBrands] = useState<BrandItem[]>([]);
  const [personas, setPersonas] = useState<PersonaItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [banner, setBanner] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Account Create form
  const [handle, setHandle] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [token, setToken] = useState("");
  const [accRole, setAccRole] = useState<"日常号" | "PR号">("日常号");
  const [accTesterStatus, setAccTesterStatus] = useState<"未邀请" | "已邀请" | "已接受">("已接受");
  const [accBrandId, setAccBrandId] = useState("duet-us");
  const [accTimezone, setAccTimezone] = useState("America/New_York");
  const [accPostsPerDay, setAccPostsPerDay] = useState("1");
  const [accWindowStart, setAccWindowStart] = useState("19:00");
  const [accWindowEnd, setAccWindowEnd] = useState("21:00");
  const [verifyBeforeSave, setVerifyBeforeSave] = useState(true);

  // Account Edit state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDisplayName, setEditDisplayName] = useState("");
  const [editStatus, setEditStatus] = useState<"ACTIVE" | "SUSPENDED" | "CHALLENGE">("ACTIVE");
  const [editRole, setEditRole] = useState<"日常号" | "PR号">("日常号");
  const [editTesterStatus, setEditTesterStatus] = useState<"未邀请" | "已邀请" | "已接受">("已接受");
  const [editBrandId, setEditBrandId] = useState("duet-us");
  const [editTimezone, setEditTimezone] = useState("America/New_York");
  const [editPostsPerDay, setEditPostsPerDay] = useState("1");
  const [editWindowStart, setEditWindowStart] = useState("19:00");
  const [editWindowEnd, setEditWindowEnd] = useState("21:00");
  const [editToken, setEditToken] = useState("");
  const [editVerify, setEditVerify] = useState(true);

  // Persona Create form
  const [pKey, setPKey] = useState("");
  const [pName, setPName] = useState("");
  const [pBackstory, setPBackstory] = useState("");
  const [pTraits, setPTraits] = useState("observant, dry_humor, grounded");
  const [pAvoid, setPAvoid] = useState("politics, explicit_sexual_topics");
  const [pPrPct, setPPrPct] = useState("20");
  const [pAccountId, setPAccountId] = useState("");
  const [pGenres, setPGenres] = useState<string[]>(["short-story", "chat-log", "profile-card", "ask"]);

  // Persona Edit state
  const [editingPersonaId, setEditingPersonaId] = useState<string | null>(null);
  const [epName, setEpName] = useState("");
  const [epBackstory, setEpBackstory] = useState("");
  const [epPrPct, setEpPrPct] = useState("20");
  const [epAccountId, setEpAccountId] = useState("");

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [accs, pers, bList] = await Promise.all([fetchAccounts(), fetchPersonas(), fetchBrands()]);
      setAccounts(accs);
      setPersonas(pers);
      setBrands(bList);
      if (accs.length > 0) setPAccountId((prev) => prev || accs[0].id);
      if (bList.length > 0) setAccBrandId((prev) => prev || bList[0].brand_id);
    } catch (err) {
      setBanner({ type: "error", text: `加载数据失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  // --- Account Actions ---
  const handleCreateAccount = async () => {
    if (!handle.trim() || !displayName.trim() || token.trim().length < 10) {
      setBanner({ type: "error", text: "请填写完整的 Handle、显示名与有效的 Threads OAuth Token（至少 10 位）。" });
      return;
    }
    setLoading(true);
    setBanner(null);
    try {
      const created = await createAccount({
        handle: handle.trim(),
        display_name: displayName.trim(),
        oauth_access_token: token.trim(),
        verify_before_save: verifyBeforeSave,
        role: accRole,
        tester_invite_status: accTesterStatus,
        brand_id: accBrandId || null,
        timezone: accTimezone,
        schedule_config: {
          posts_per_day: Math.max(1, Math.min(10, Number(accPostsPerDay) || 1)),
          window_start: accWindowStart || "19:00",
          window_end: accWindowEnd || "21:00",
          randomize_in_window: true,
        },
      });
      setBanner({ type: "success", text: `账号 ${created.handle} 已新增并保存！` });
      setHandle("");
      setDisplayName("");
      setToken("");
      await loadAll();
    } catch (err) {
      setBanner({ type: "error", text: `新增账号失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleSaveEditAccount = async (accountId: string) => {
    setLoading(true);
    setBanner(null);
    try {
      const payload: {
        display_name?: string;
        status?: "ACTIVE" | "SUSPENDED" | "CHALLENGE";
        role?: "日常号" | "PR号";
        tester_invite_status?: "未邀请" | "已邀请" | "已接受";
        brand_id?: string | null;
        timezone?: string;
        schedule_config?: {
          posts_per_day: number;
          window_start: string;
          window_end: string;
          randomize_in_window: boolean;
        };
        oauth_access_token?: string;
        verify_before_save?: boolean;
      } = {
        display_name: editDisplayName.trim(),
        status: editStatus,
        role: editRole,
        tester_invite_status: editTesterStatus,
        brand_id: editBrandId || null,
        timezone: editTimezone,
        schedule_config: {
          posts_per_day: Math.max(1, Math.min(10, Number(editPostsPerDay) || 1)),
          window_start: editWindowStart || "19:00",
          window_end: editWindowEnd || "21:00",
          randomize_in_window: true,
        },
        verify_before_save: editVerify,
      };
      if (editToken.trim()) payload.oauth_access_token = editToken.trim();
      const updated = await updateAccount(accountId, payload);
      setBanner({ type: "success", text: `已更新账号 ${updated.handle}（状态：${updated.status}）` });
      setEditingId(null);
      await loadAll();
    } catch (err) {
      setBanner({ type: "error", text: `更新失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyAccount = async (acc: AccountItem) => {
    setLoading(true);
    setBanner(null);
    try {
      const res = await verifyAccount(acc.id);
      setBanner({ type: "success", text: `账号 ${res.account.handle} 连通性正常！昵称：${res.account.display_name}` });
      await loadAll();
    } catch (err) {
      setBanner({ type: "error", text: `连通性校验失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleRefreshToken = async (acc: AccountItem) => {
    setLoading(true);
    setBanner(null);
    try {
      const res = await refreshAccountToken(acc.id);
      setBanner({ type: "success", text: `账号 ${res.handle} 长期 Token 已刷新，剩余约 ${res.token_expires_in_days} 天` });
      await loadAll();
    } catch (err) {
      setBanner({ type: "error", text: `刷新 Token 失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteAccount = async (acc: AccountItem) => {
    setLoading(true);
    setBanner(null);
    try {
      await deleteAccount(acc.id);
      toast.success(`账号 ${acc.handle} 已删除`);
      setConfirmDeleteAcc(null);
      await loadAll();
    } catch (err) {
      toast.error(`删除失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  };

  // --- Persona Actions ---
  const toggleGenre = (g: string) => {
    setPGenres((prev) => (prev.includes(g) ? prev.filter((x) => x !== g) : [...prev, g]));
  };

  const handleCreatePersona = async () => {
    if (!pKey.trim() || !pName.trim()) {
      setBanner({ type: "error", text: "请填写人设唯一标识 (persona_key) 与人设名称。" });
      return;
    }
    setLoading(true);
    setBanner(null);
    try {
      const created = await createPersona({
        persona_id: pKey.trim(),
        brand_id: "duet-us",
        account_id: pAccountId || null,
        confirmation_status: "confirmed",
        display_name: pName.trim(),
        backstory: pBackstory.trim(),
        personality_traits: pTraits
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        writing_style: { casing: "all_lowercase", sentence_length: "short_and_punchy" },
        allowed_genres: pGenres.length > 0 ? pGenres : ["short-story"],
        must_avoid: pAvoid
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        pr_ratio_cap: parsePctToRatio(pPrPct, 0.2),
      });
      setBanner({ type: "success", text: `写作人设 ${created.persona_key} 已创建！` });
      setPKey("");
      setPName("");
      setPBackstory("");
      await loadAll();
    } catch (err) {
      setBanner({ type: "error", text: `新增人设失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleSaveEditPersona = async (personaId: string) => {
    setLoading(true);
    setBanner(null);
    try {
      const updated = await updatePersona(personaId, {
        display_name: epName.trim(),
        backstory: epBackstory.trim(),
        pr_ratio_cap: parsePctToRatio(epPrPct, 0.2),
        account_id: epAccountId || null,
      });
      setBanner({ type: "success", text: `已更新人设 ${updated.persona_key}` });
      setEditingPersonaId(null);
      await loadAll();
    } catch (err) {
      setBanner({ type: "error", text: `更新人设失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleDeletePersona = async (p: PersonaItem) => {
    setLoading(true);
    setBanner(null);
    try {
      await deletePersona(p.id);
      toast.success(`已删除写作人设 ${p.persona_key}`);
      setConfirmDeletePersona(null);
      await loadAll();
    } catch (err) {
      toast.error(`删除人设失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const createAccDisabled = loading || !handle.trim() || !displayName.trim() || token.trim().length < 10;

  return (
    <main className="space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-lg font-bold text-foreground">
            {singleMode === "personas" ? "人设管理" : singleMode === "accounts" ? "Threads 账号设置" : "账号与人设管理"}
          </h1>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {singleMode === "personas"
              ? "配置写作人设的背景故事、语气风格、PR 占比上限及默认绑定账号。"
              : "集中维护 Threads 授权令牌、账号角色、美国时区与每日随机发布时间窗。"}
          </p>
        </div>
        {singleMode ? (
          <Link
            href={singleMode === "personas" ? "/settings/accounts" : "/personas"}
            className="rounded-md border border-border bg-white px-3.5 py-2 text-xs font-semibold text-foreground hover:bg-muted"
          >
            {singleMode === "personas" ? "前往 Threads 账号设置 →" : "前往人设管理 →"}
          </Link>
        ) : (
          <div className="flex gap-2 text-xs font-semibold">
            <button
              onClick={() => setActiveTab("accounts")}
              className={`rounded-md px-4 py-2 ${
                activeTab === "accounts" ? "bg-slate-900 text-white" : "border border-border bg-white text-slate-700"
              }`}
            >
              Threads 账号 ({accounts.length})
            </button>
            <button
              onClick={() => setActiveTab("personas")}
              className={`rounded-md px-4 py-2 ${
                activeTab === "personas" ? "bg-slate-900 text-white" : "border border-border bg-white text-slate-700"
              }`}
            >
              写作人设 ({personas.length})
            </button>
          </div>
        )}
      </div>

      {banner && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs font-medium ${
            banner.type === "success"
              ? "border-emerald-200 bg-emerald-50 text-emerald-900"
              : "border-rose-200 bg-rose-50 text-rose-900"
          }`}
        >
          {banner.text}
        </div>
      )}

      {activeTab === "accounts" ? (
        <>
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-slate-900">新增 Threads 账号</h2>
              <Link
                href="/settings/integrations"
                className="text-xs font-medium text-primary hover:underline"
              >
                去集成与诊断配置 Meta 应用与查看日志 →
              </Link>
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Handle *</label>
                <input
                  value={handle}
                  onChange={(e) => setHandle(e.target.value)}
                  placeholder="@hyperly_insta"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">显示名 *</label>
                <input
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="例如：Young / 测试号"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Threads OAuth Access Token *（必填）
                </label>
                <input
                  type="password"
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="粘贴 THAA... 长期访问令牌"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">账号角色</label>
                <select
                  value={accRole}
                  onChange={(e) => setAccRole(e.target.value as "日常号" | "PR号")}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                >
                  <option value="日常号">日常号</option>
                  <option value="PR号">PR号</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Tester 邀请状态</label>
                <select
                  value={accTesterStatus}
                  onChange={(e) => setAccTesterStatus(e.target.value as "未邀请" | "已邀请" | "已接受")}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                >
                  <option value="已接受">已接受</option>
                  <option value="已邀请">已邀请</option>
                  <option value="未邀请">未邀请</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">所属品牌</label>
                  <select
                    value={accBrandId}
                    onChange={(e) => setAccBrandId(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs"
                  >
                    {brands.map((b) => (
                      <option key={b.brand_id} value={b.brand_id}>
                        {b.name} ({b.brand_id})
                      </option>
                    ))}
                    {brands.length === 0 && <option value="duet-us">duet-us</option>}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">时区（账号本地作息）</label>
                  <select
                    value={accTimezone}
                    onChange={(e) => setAccTimezone(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs"
                  >
                    {TIMEZONE_PRESETS.map((tz) => (
                      <option key={tz.value} value={tz.value}>
                        {tz.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="rounded-xl border border-indigo-100 bg-indigo-50/40 p-3 md:col-span-3">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="font-semibold text-indigo-950">默认排期策略（时区 + 随机时间窗）</span>
                  <span className="text-[11px] text-indigo-700">
                    预览：默认每天发 {accPostsPerDay || 1} 贴，在 {accTimezone} {accWindowStart}–{accWindowEnd} 之间随机发布
                  </span>
                </div>
                <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-600">每日发帖数（1~10）</label>
                    <input
                      type="number"
                      min={1}
                      max={10}
                      value={accPostsPerDay}
                      onChange={(e) => setAccPostsPerDay(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-600">窗口开始时间（本地 HH:MM）</label>
                    <input
                      type="time"
                      value={accWindowStart}
                      onChange={(e) => setAccWindowStart(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-600">窗口结束时间（本地 HH:MM）</label>
                    <input
                      type="time"
                      value={accWindowEnd}
                      onChange={(e) => setAccWindowEnd(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
                    />
                  </div>
                </div>
              </div>
            </div>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
              <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-600">
                <input
                  type="checkbox"
                  checked={verifyBeforeSave}
                  onChange={(e) => setVerifyBeforeSave(e.target.checked)}
                />
                保存前调用 Threads API (/v1.0/me) 校验 Token 有效性并自动同步资料
              </label>
              <button
                onClick={() => void handleCreateAccount()}
                disabled={createAccDisabled}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-40"
              >
                + 新增账号
              </button>
            </div>
          </section>

          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
            <div className="divide-y divide-slate-100">
              {accounts.map((acc) => (
                <div key={acc.id} className="p-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-sm font-bold text-slate-900">{acc.handle}</span>
                        <span className="text-xs text-slate-600">{acc.display_name}</span>
                        <StatusBadge dict={ACCOUNT_STATUS} value={acc.status} />
                        <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700">
                          {acc.role}
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                            acc.tester_invite_status === "已接受"
                              ? "bg-emerald-50 text-emerald-700"
                              : "bg-amber-50 text-amber-800"
                          }`}
                        >
                          Tester: {acc.tester_invite_status}
                        </span>
                      </div>
                      <div className="mt-1 flex flex-wrap gap-3 text-[11px] text-slate-500">
                        <span className="font-mono">Token: {acc.token_masked}</span>
                        <span className={acc.token_expires_in_days <= 7 ? "font-bold text-rose-600" : ""}>
                          剩余有效期：约 {acc.token_expires_in_days} 天
                        </span>
                        <span>品牌：{acc.brand_id || "-"}</span>
                        <span className="font-mono">{acc.timezone}</span>
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-700">
                          排期：每天 {acc.schedule_config?.posts_per_day ?? 1} 贴 ·{" "}
                          {acc.schedule_config?.window_start ?? "19:00"}–{acc.schedule_config?.window_end ?? "21:00"} 随机
                        </span>
                        <span>
                          最近保活：
                          {acc.last_permission_check_at
                            ? new Date(acc.last_permission_check_at).toLocaleString()
                            : "尚未校验"}
                        </span>
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-1.5 text-xs">
                      <button
                        onClick={() => void handleVerifyAccount(acc)}
                        disabled={loading}
                        className="rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 font-medium text-indigo-700"
                      >
                        测试连通 &amp; 保活
                      </button>
                      <button
                        onClick={() => void handleRefreshToken(acc)}
                        disabled={loading}
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-medium text-slate-700"
                      >
                        刷新 Token
                      </button>
                      <button
                        onClick={() => {
                          if (editingId === acc.id) {
                            setEditingId(null);
                          } else {
                            setEditingId(acc.id);
                            setEditDisplayName(acc.display_name);
                            setEditStatus(acc.status);
                            setEditRole(acc.role || "日常号");
                            setEditTesterStatus(acc.tester_invite_status || "已接受");
                            setEditBrandId(acc.brand_id || "duet-us");
                            setEditTimezone(acc.timezone || "America/New_York");
                            setEditPostsPerDay(String(acc.schedule_config?.posts_per_day ?? 1));
                            setEditWindowStart(acc.schedule_config?.window_start || "19:00");
                            setEditWindowEnd(acc.schedule_config?.window_end || "21:00");
                            setEditToken("");
                            setEditVerify(true);
                          }
                        }}
                        disabled={loading}
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-medium text-slate-700"
                      >
                        {editingId === acc.id ? "取消编辑" : "编辑 / 换 Token"}
                      </button>
                      <button
                        onClick={() => setConfirmDeleteAcc(acc)}
                        disabled={loading}
                        className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 font-medium text-rose-700"
                      >
                        删除
                      </button>
                    </div>
                  </div>

                  {editingId === acc.id && (
                    <div className="mt-3 grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 md:grid-cols-3">
                      <input
                        value={editDisplayName}
                        onChange={(e) => setEditDisplayName(e.target.value)}
                        placeholder="显示名"
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      />
                      <select
                        value={editStatus}
                        onChange={(e) => setEditStatus(e.target.value as typeof editStatus)}
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      >
                        <option value="ACTIVE">ACTIVE（启用）</option>
                        <option value="SUSPENDED">SUSPENDED（停用）</option>
                        <option value="CHALLENGE">CHALLENGE（风控待处理）</option>
                      </select>
                      <input
                        type="password"
                        value={editToken}
                        onChange={(e) => setEditToken(e.target.value)}
                        placeholder="新 Token（留空不改）"
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
                      />
                      <select
                        value={editRole}
                        onChange={(e) => setEditRole(e.target.value as "日常号" | "PR号")}
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      >
                        <option value="日常号">角色：日常号</option>
                        <option value="PR号">角色：PR号</option>
                      </select>
                      <select
                        value={editTesterStatus}
                        onChange={(e) => setEditTesterStatus(e.target.value as "未邀请" | "已邀请" | "已接受")}
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      >
                        <option value="已接受">Tester：已接受</option>
                        <option value="已邀请">Tester：已邀请</option>
                        <option value="未邀请">Tester：未邀请</option>
                      </select>
                      <div className="grid grid-cols-2 gap-2">
                        <select
                          value={editBrandId}
                          onChange={(e) => setEditBrandId(e.target.value)}
                          className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                        >
                          {brands.map((b) => (
                            <option key={b.brand_id} value={b.brand_id}>
                              {b.brand_id}
                            </option>
                          ))}
                          {!brands.some((b) => b.brand_id === editBrandId) && editBrandId && (
                            <option value={editBrandId}>{editBrandId}</option>
                          )}
                        </select>
                        <select
                          value={editTimezone}
                          onChange={(e) => setEditTimezone(e.target.value)}
                          className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                        >
                          {TIMEZONE_PRESETS.map((tz) => (
                            <option key={tz.value} value={tz.value}>
                              {tz.label}
                            </option>
                          ))}
                          {!TIMEZONE_PRESETS.some((tz) => tz.value === editTimezone) && editTimezone && (
                            <option value={editTimezone}>{editTimezone}</option>
                          )}
                        </select>
                      </div>
                      <div className="grid grid-cols-1 gap-2 rounded-lg border border-indigo-100 bg-white p-2.5 md:col-span-3 md:grid-cols-4">
                        <div>
                          <label className="mb-0.5 block text-[11px] text-slate-500">每日发帖数</label>
                          <input
                            type="number"
                            min={1}
                            max={10}
                            value={editPostsPerDay}
                            onChange={(e) => setEditPostsPerDay(e.target.value)}
                            className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                        </div>
                        <div>
                          <label className="mb-0.5 block text-[11px] text-slate-500">时间窗开始</label>
                          <input
                            type="time"
                            value={editWindowStart}
                            onChange={(e) => setEditWindowStart(e.target.value)}
                            className="w-full rounded border border-slate-300 px-2 py-1 font-mono text-xs"
                          />
                        </div>
                        <div>
                          <label className="mb-0.5 block text-[11px] text-slate-500">时间窗结束</label>
                          <input
                            type="time"
                            value={editWindowEnd}
                            onChange={(e) => setEditWindowEnd(e.target.value)}
                            className="w-full rounded border border-slate-300 px-2 py-1 font-mono text-xs"
                          />
                        </div>
                        <div className="flex items-end text-[11px] text-indigo-700">
                          每天 {editPostsPerDay || 1} 贴 · {editWindowStart}–{editWindowEnd} 随机
                        </div>
                      </div>
                      <div className="flex items-center justify-between md:col-span-3">
                        <label className="flex items-center gap-2 text-xs text-slate-600">
                          <input type="checkbox" checked={editVerify} onChange={(e) => setEditVerify(e.target.checked)} />
                          换 Token 时校验连通性
                        </label>
                        <button
                          onClick={() => void handleSaveEditAccount(acc.id)}
                          className="rounded-lg bg-slate-900 px-4 py-1.5 text-xs font-semibold text-white"
                        >
                          保存修改
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </section>
        </>
      ) : (
        <>
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-bold text-slate-900">新增写作人设 (Persona)</h2>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">唯一标识 (persona_key) *</label>
                <input
                  value={pKey}
                  onChange={(e) => setPKey(e.target.value)}
                  placeholder="例如：persona-la-alex-02"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">人设名称 *</label>
                <input
                  value={pName}
                  onChange={(e) => setPName(e.target.value)}
                  placeholder="例如：Alex / 28岁加州摄影师 / 温和吐槽"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">默认绑定账号</label>
                <select
                  value={pAccountId}
                  onChange={(e) => setPAccountId(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                >
                  <option value="">不绑定默认账号</option>
                  {accounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.handle} · {a.display_name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="md:col-span-3">
                <label className="mb-1 block text-xs font-semibold text-slate-700">人设背景故事 (Backstory)</label>
                <textarea
                  rows={2}
                  value={pBackstory}
                  onChange={(e) => setPBackstory(e.target.value)}
                  placeholder="描述年龄、职业、城市、约会态度与生活细节..."
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">性格关键词（逗号分隔）</label>
                <input
                  value={pTraits}
                  onChange={(e) => setPTraits(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">必须避免话题（逗号分隔）</label>
                <input
                  value={pAvoid}
                  onChange={(e) => setPAvoid(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">PR 贴占比上限 (0% ~ 100%)</label>
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    step="5"
                    min="0"
                    max="100"
                    value={pPrPct}
                    onChange={(e) => setPPrPct(e.target.value)}
                    className="w-24 rounded-lg border border-slate-300 px-3 py-2 text-xs"
                  />
                  <span className="text-xs font-semibold text-slate-600">%</span>
                </div>
                <p className="mt-1 text-[11px] text-indigo-700">{formatPrRatioHint(parsePctToRatio(pPrPct, 0.2) * 100)}</p>
              </div>
            </div>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-3 text-xs text-slate-700">
                <span className="font-semibold">允许题材：</span>
                {ALL_GENRES.map((g) => (
                  <label key={g} className="flex items-center gap-1">
                    <input type="checkbox" checked={pGenres.includes(g)} onChange={() => toggleGenre(g)} />
                    {g}
                  </label>
                ))}
              </div>
              <button
                onClick={() => void handleCreatePersona()}
                disabled={loading || !pKey.trim() || !pName.trim()}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-40"
              >
                + 新增写作人设
              </button>
            </div>
          </section>

          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
            <div className="divide-y divide-slate-100">
              {personas.map((p) => (
                <div key={p.id} className="p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-bold text-indigo-700">{p.persona_key}</span>
                        <span className="text-sm font-semibold text-slate-900">{p.name}</span>
                        <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600">
                          PR 上限 {Math.round(p.pr_ratio_cap * 100)}%
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-slate-600">{p.backstory || "暂无背景故事"}</p>
                      <div className="mt-1.5 flex flex-wrap gap-1.5 text-[11px] text-slate-500">
                        <span>允许题材：{(p.allowed_genres || []).join(", ")}</span>
                      </div>
                    </div>

                    <div className="flex gap-1.5 text-xs">
                      <button
                        onClick={() => {
                          if (editingPersonaId === p.id) {
                            setEditingPersonaId(null);
                          } else {
                            setEditingPersonaId(p.id);
                            setEpName(p.name);
                            setEpBackstory(p.backstory);
                            setEpPrPct(String(Math.round((p.pr_ratio_cap ?? 0.2) * 100)));
                            setEpAccountId(p.account_id || "");
                          }
                        }}
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-medium text-slate-700"
                      >
                        {editingPersonaId === p.id ? "取消编辑" : "编辑"}
                      </button>
                      <button
                        onClick={() => setConfirmDeletePersona(p)}
                        className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 font-medium text-rose-700"
                      >
                        删除
                      </button>
                    </div>
                  </div>

                  {editingPersonaId === p.id && (
                    <div className="mt-3 grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 md:grid-cols-3">
                      <input
                        value={epName}
                        onChange={(e) => setEpName(e.target.value)}
                        placeholder="人设名称"
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      />
                      <div>
                        <div className="flex items-center gap-1.5">
                          <input
                            type="number"
                            step="5"
                            min="0"
                            max="100"
                            value={epPrPct}
                            onChange={(e) => setEpPrPct(e.target.value)}
                            placeholder="PR 上限 %"
                            className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                          />
                          <span className="text-xs font-semibold text-slate-600">%</span>
                        </div>
                        <p className="mt-0.5 text-[10px] text-indigo-700">
                          {formatPrRatioHint(parsePctToRatio(epPrPct, 0.2) * 100)}
                        </p>
                      </div>
                      <select
                        value={epAccountId}
                        onChange={(e) => setEpAccountId(e.target.value)}
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      >
                        <option value="">不绑定账号</option>
                        {accounts.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.handle} · {a.display_name}
                          </option>
                        ))}
                      </select>
                      <textarea
                        rows={2}
                        value={epBackstory}
                        onChange={(e) => setEpBackstory(e.target.value)}
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs md:col-span-3"
                      />
                      <div className="flex justify-end md:col-span-3">
                        <button
                          onClick={() => void handleSaveEditPersona(p.id)}
                          className="rounded-lg bg-slate-900 px-4 py-1.5 text-xs font-semibold text-white"
                        >
                          保存人设修改
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </section>
        </>
      )}

      <ConfirmDialog
        open={confirmDeleteAcc !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmDeleteAcc(null);
        }}
        title={`删除账号 ${confirmDeleteAcc?.handle ?? ""}`}
        description="若该账号尚未关联历史发布或候选稿，将被永久移除；若已有历史记录，系统将阻止删除并建议改为停用。"
        tone="danger"
        confirmLabel="确认删除账号"
        requireConfirmText={confirmDeleteAcc?.handle}
        loading={loading}
        onConfirm={() => (confirmDeleteAcc ? handleDeleteAccount(confirmDeleteAcc) : undefined)}
      />

      <ConfirmDialog
        open={confirmDeletePersona !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmDeletePersona(null);
        }}
        title={`删除人设 ${confirmDeletePersona?.name ?? ""}`}
        description="删除后无法恢复；若该人设已有历史候选稿，系统将保护归因数据并阻止删除。"
        tone="danger"
        confirmLabel="确认删除人设"
        loading={loading}
        onConfirm={() => (confirmDeletePersona ? handleDeletePersona(confirmDeletePersona) : undefined)}
      />
    </main>
  );
}
