"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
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

const ALL_GENRES = ["short-story", "chat-log", "profile-card", "ask"] as const;
const COMMON_TIMEZONES = [
  "America/New_York",
  "America/Chicago",
  "America/Los_Angeles",
  "Europe/London",
  "Asia/Shanghai",
] as const;

export default function AccountsAndPersonasPage() {
  const [activeTab, setActiveTab] = useState<"accounts" | "personas">("accounts");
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
  const [verifyBeforeSave, setVerifyBeforeSave] = useState(true);

  // Account Edit state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDisplayName, setEditDisplayName] = useState("");
  const [editStatus, setEditStatus] = useState<"ACTIVE" | "SUSPENDED" | "CHALLENGE">("ACTIVE");
  const [editRole, setEditRole] = useState<"日常号" | "PR号">("日常号");
  const [editTesterStatus, setEditTesterStatus] = useState<"未邀请" | "已邀请" | "已接受">("已接受");
  const [editBrandId, setEditBrandId] = useState("duet-us");
  const [editTimezone, setEditTimezone] = useState("America/New_York");
  const [editToken, setEditToken] = useState("");
  const [editVerify, setEditVerify] = useState(true);

  // Persona Create form
  const [pKey, setPKey] = useState("");
  const [pName, setPName] = useState("");
  const [pBackstory, setPBackstory] = useState("");
  const [pTraits, setPTraits] = useState("observant, dry_humor, grounded");
  const [pAvoid, setPAvoid] = useState("politics, explicit_sexual_topics");
  const [pPrCap, setPPrCap] = useState("0.25");
  const [pAccountId, setPAccountId] = useState("");
  const [pGenres, setPGenres] = useState<string[]>(["short-story", "chat-log", "profile-card", "ask"]);

  // Persona Edit state
  const [editingPersonaId, setEditingPersonaId] = useState<string | null>(null);
  const [epName, setEpName] = useState("");
  const [epBackstory, setEpBackstory] = useState("");
  const [epPrCap, setEpPrCap] = useState("0.25");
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
        oauth_access_token?: string;
        verify_before_save?: boolean;
      } = {
        display_name: editDisplayName.trim(),
        status: editStatus,
        role: editRole,
        tester_invite_status: editTesterStatus,
        brand_id: editBrandId || null,
        timezone: editTimezone,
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
    if (!window.confirm(`确定要删除账号 ${acc.handle} 吗？`)) return;
    setLoading(true);
    setBanner(null);
    try {
      await deleteAccount(acc.id);
      setBanner({ type: "success", text: `账号 ${acc.handle} 已删除` });
      await loadAll();
    } catch (err) {
      setBanner({ type: "error", text: `删除失败：${err instanceof Error ? err.message : String(err)}` });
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
        pr_ratio_cap: Number(pPrCap) || 0.25,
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
        pr_ratio_cap: Number(epPrCap) || 0.25,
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
    if (!window.confirm(`确定删除写作人设 ${p.persona_key} 吗？`)) return;
    setLoading(true);
    setBanner(null);
    try {
      await deletePersona(p.id);
      setBanner({ type: "success", text: `已删除写作人设 ${p.persona_key}` });
      await loadAll();
    } catch (err) {
      setBanner({ type: "error", text: `删除人设失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const createAccDisabled = loading || !handle.trim() || !displayName.trim() || token.trim().length < 10;

  return (
    <main className="mx-auto max-w-[1400px] space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-lg font-bold text-slate-900">账号与写作人设管理</h1>
          <p className="mt-0.5 text-xs text-slate-500">
            统一管理 Threads 发布账号（Token 必填校验、刷新与停用）以及多套写作人设（Persona CRUD）。
          </p>
        </div>
        <div className="flex gap-2 text-xs font-semibold">
          <button
            onClick={() => setActiveTab("accounts")}
            className={`rounded-lg px-4 py-2 ${
              activeTab === "accounts" ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-700"
            }`}
          >
            Threads 账号 ({accounts.length})
          </button>
          <button
            onClick={() => setActiveTab("personas")}
            className={`rounded-lg px-4 py-2 ${
              activeTab === "personas" ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-700"
            }`}
          >
            写作人设 Persona ({personas.length})
          </button>
        </div>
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
                href="/test-api"
                className="text-xs font-medium text-indigo-600 hover:text-indigo-800 hover:underline"
              >
                去 Test API 配置 Meta 应用与查看诊断日志 →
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
                  <label className="mb-1 block text-xs font-semibold text-slate-700">时区</label>
                  <select
                    value={accTimezone}
                    onChange={(e) => setAccTimezone(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 font-mono text-xs"
                  >
                    {COMMON_TIMEZONES.map((tz) => (
                      <option key={tz} value={tz}>
                        {tz}
                      </option>
                    ))}
                  </select>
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
                        <span
                          className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                            acc.status === "ACTIVE" ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-700"
                          }`}
                        >
                          {acc.status}
                        </span>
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
                        onClick={() => void handleDeleteAccount(acc)}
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
                          className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 font-mono text-xs"
                        >
                          {COMMON_TIMEZONES.map((tz) => (
                            <option key={tz} value={tz}>
                              {tz}
                            </option>
                          ))}
                        </select>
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
                <label className="mb-1 block text-xs font-semibold text-slate-700">PR 贴占比上限 (0~1)</label>
                <input
                  type="number"
                  step="0.05"
                  min="0"
                  max="1"
                  value={pPrCap}
                  onChange={(e) => setPPrCap(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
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
                            setEpPrCap(String(p.pr_ratio_cap));
                            setEpAccountId(p.account_id || "");
                          }
                        }}
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-medium text-slate-700"
                      >
                        {editingPersonaId === p.id ? "取消编辑" : "编辑"}
                      </button>
                      <button
                        onClick={() => void handleDeletePersona(p)}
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
                      <input
                        type="number"
                        step="0.05"
                        min="0"
                        max="1"
                        value={epPrCap}
                        onChange={(e) => setEpPrCap(e.target.value)}
                        placeholder="PR 上限"
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      />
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
    </main>
  );
}
