"use client";

import { useCallback, useEffect, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { GitCompare, X } from "lucide-react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import {
  BrandItem,
  BrandVersionItem,
  MarketPackItem,
  createBrand,
  deleteMarketPack,
  fetchBrandVersions,
  fetchBrands,
  fetchMarkets,
  rollbackBrandVersion,
  updateBrand,
  upsertMarketPack,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";

type ActiveTab = "brand" | "market";

export default function BrandsPage() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("brand");
  const [brands, setBrands] = useState<BrandItem[]>([]);
  const [markets, setMarkets] = useState<MarketPackItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [selectedMarketId, setSelectedMarketId] = useState<string>("");
  const [versions, setVersions] = useState<BrandVersionItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [banner, setBanner] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [confirmRollbackVer, setConfirmRollbackVer] = useState<number | null>(null);
  const [diffVersion, setDiffVersion] = useState<BrandVersionItem | null>(null);
  const [confirmDeleteMarketId, setConfirmDeleteMarketId] = useState<string | null>(null);

  // Brand Pack edit form fields
  const [name, setName] = useState("");
  const [category, setCategory] = useState("");
  const [brandMarket, setBrandMarket] = useState("US");
  const [coreMessage, setCoreMessage] = useState("");
  const [valueExplanation, setValueExplanation] = useState("");
  const [bannedPhrases, setBannedPhrases] = useState("");
  const [approvedAliases, setApprovedAliases] = useState("");
  const [forbiddenPatterns, setForbiddenPatterns] = useState("");
  const [competitors, setCompetitors] = useState("");
  const [dosText, setDosText] = useState("");
  const [dontsText, setDontsText] = useState("");
  const [sheetUrl, setSheetUrl] = useState("");
  const [changeNote, setChangeNote] = useState("更新品牌包配置");

  // New brand form state
  const [showNewBrand, setShowNewBrand] = useState(false);
  const [newId, setNewId] = useState("");
  const [newName, setNewName] = useState("");
  const [newCore, setNewCore] = useState("");

  // Market Pack edit form fields
  const [mkName, setMkName] = useState("");
  const [mkLanguage, setMkLanguage] = useState("en-US");
  const [mkTimezones, setMkTimezones] = useState("");
  const [mkCompliance, setMkCompliance] = useState("");
  const [mkAiWords, setMkAiWords] = useState("");
  const [mkAiPhrases, setMkAiPhrases] = useState("");
  const [mkSkepticism, setMkSkepticism] = useState("");
  const [mkSafety, setMkSafety] = useState("");
  const [mkSearchDirs, setMkSearchDirs] = useState("");

  // New market form state
  const [showNewMarket, setShowNewMarket] = useState(false);
  const [newMarketId, setNewMarketId] = useState("");
  const [newMarketName, setNewMarketName] = useState("");
  const [newMarketLang, setNewMarketLang] = useState("en-GB");

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [bList, mList] = await Promise.all([fetchBrands(), fetchMarkets()]);
      setBrands(bList);
      setMarkets(mList);
      if (bList.length > 0) {
        setSelectedId((prev) => (prev && bList.some((x) => x.brand_id === prev) ? prev : bList[0].brand_id));
      }
      if (mList.length > 0) {
        setSelectedMarketId((prev) => (prev && mList.some((x) => x.market_id === prev) ? prev : mList[0].market_id));
      } else {
        setSelectedMarketId("");
      }
    } catch (err) {
      setBanner({ type: "error", text: `加载配置失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    const b = brands.find((x) => x.brand_id === selectedId);
    if (!b) return;
    setName(b.name);
    setCategory(b.category || "");
    setBrandMarket(b.market || "US");
    setCoreMessage(b.core_message || "");
    setValueExplanation(b.value_explanation || "");
    setBannedPhrases((b.banned_phrases || []).join(", "));
    setApprovedAliases((b.approved_aliases || []).join(", "));
    setForbiddenPatterns((b.forbidden_source_patterns || []).join(", "));
    setCompetitors((b.forbidden_competitors || []).join(", "));
    setDosText((b.dos || []).join("\n"));
    setDontsText((b.donts || []).join("\n"));
    setSheetUrl(String(b.case_library_source?.url || ""));
    fetchBrandVersions(b.brand_id)
      .then(setVersions)
      .catch(() => setVersions([]));
  }, [selectedId, brands]);

  useEffect(() => {
    const m = markets.find((x) => x.market_id === selectedMarketId);
    if (!m) return;
    setMkName(m.name || "");
    setMkLanguage(m.language || "en-US");
    setMkTimezones((m.timezones || []).join(", "));
    setMkCompliance(m.compliance_notes || "");
    setMkAiWords((m.ai_high_freq_words || []).join(", "));
    setMkAiPhrases((m.ai_template_phrases || []).join("\n"));
    setMkSkepticism((m.skepticism_keywords || []).join(", "));
    setMkSafety((m.safety_exclusions || []).join(", "));
    setMkSearchDirs((m.case_search_directions || []).join(", "));
  }, [selectedMarketId, markets]);

  const splitComma = (s: string) =>
    s
      .split(/[,，]/)
      .map((x) => x.trim())
      .filter(Boolean);

  const splitLines = (s: string) =>
    s
      .split("\n")
      .map((x) => x.trim())
      .filter(Boolean);

  const handleSaveBrand = async () => {
    if (!selectedId) return;
    setLoading(true);
    setBanner(null);
    try {
      const updated = await updateBrand(selectedId, {
        name: name.trim(),
        category: category.trim(),
        market: brandMarket.trim().toUpperCase() || "US",
        core_message: coreMessage.trim(),
        value_explanation: valueExplanation.trim(),
        banned_phrases: splitComma(bannedPhrases),
        approved_aliases: splitComma(approvedAliases),
        forbidden_source_patterns: splitComma(forbiddenPatterns),
        forbidden_competitors: splitComma(competitors),
        dos: splitLines(dosText),
        donts: splitLines(dontsText),
        case_library_source: sheetUrl.trim() ? { type: "google_sheet", url: sheetUrl.trim() } : {},
        change_note: changeNote.trim() || "更新品牌包",
      });
      setBanner({ type: "success", text: `品牌包 ${updated.name} 已保存为 v${updated.version}（关联市场：${updated.market}）！` });
      await loadAll();
    } catch (err) {
      setBanner({ type: "error", text: `保存品牌包失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleRollback = async (ver: number) => {
    if (!selectedId) return;
    setLoading(true);
    setBanner(null);
    try {
      const res = await rollbackBrandVersion(selectedId, ver);
      toast.success(`已回退至 v${ver}，生成新版本 v${res.version}`);
      setConfirmRollbackVer(null);
      await loadAll();
    } catch (err) {
      toast.error(`回退失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleCreateBrand = async () => {
    if (!newId.trim() || !newName.trim()) return;
    setLoading(true);
    setBanner(null);
    try {
      const created = await createBrand({
        brand_id: newId.trim(),
        name: newName.trim(),
        core_message: newCore.trim(),
        market: markets[0]?.market_id || "US",
      });
      setBanner({ type: "success", text: `已新建可替换品牌包 ${created.brand_id}（无需改代码）` });
      setShowNewBrand(false);
      setNewId("");
      setNewName("");
      setNewCore("");
      await loadAll();
      setSelectedId(created.brand_id);
    } catch (err) {
      setBanner({ type: "error", text: `新建品牌包失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleCreateMarket = async () => {
    const mid = newMarketId.trim().toUpperCase();
    if (!mid || !newMarketName.trim()) return;
    setLoading(true);
    setBanner(null);
    try {
      const created = await upsertMarketPack(mid, {
        market_id: mid,
        name: newMarketName.trim(),
        language: newMarketLang.trim() || "en-US",
        timezones: [],
        compliance_notes: "",
        ai_high_freq_words: ["delve", "tapestry", "navigate", "resonate", "game-changer"],
        ai_template_phrases: ["plot twist:", "the lesson?", "here's what i learned", "turns out"],
        skepticism_keywords: ["fake", "ad", "scripted", "AI", "bot"],
        safety_exclusions: ["politics", "minors", "family_drama"],
        case_search_directions: ["dating", "green flag", "dating pain points"],
      });
      setBanner({ type: "success", text: `已新建市场包 ${created.market_id}（${created.name}），可立即编辑详细词表与合规规则` });
      setShowNewMarket(false);
      setNewMarketId("");
      setNewMarketName("");
      setNewMarketLang("en-GB");
      await loadAll();
      setSelectedMarketId(created.market_id);
    } catch (err) {
      setBanner({ type: "error", text: `新建市场包失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleSaveMarket = async () => {
    if (!selectedMarketId) return;
    setLoading(true);
    setBanner(null);
    try {
      const updated = await upsertMarketPack(selectedMarketId, {
        market_id: selectedMarketId,
        name: mkName.trim() || selectedMarketId,
        language: mkLanguage.trim() || "en-US",
        timezones: splitComma(mkTimezones),
        compliance_notes: mkCompliance.trim(),
        ai_high_freq_words: splitComma(mkAiWords),
        ai_template_phrases: splitLines(mkAiPhrases),
        skepticism_keywords: splitComma(mkSkepticism),
        safety_exclusions: splitComma(mkSafety),
        case_search_directions: splitComma(mkSearchDirs),
      });
      setBanner({
        type: "success",
        text: `市场包 ${updated.market_id}（${updated.name}）已保存并立即生效于 QC-1 AI 味检测、L2 安全排除与评论质疑识别！`,
      });
      await loadAll();
    } catch (err) {
      setBanner({ type: "error", text: `保存市场包失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteMarket = async (mid: string) => {
    setLoading(true);
    setBanner(null);
    try {
      await deleteMarketPack(mid);
      toast.success(`已删除市场包 ${mid}`);
      setConfirmDeleteMarketId(null);
      await loadAll();
    } catch (err) {
      toast.error(`删除失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const selectedBrand = brands.find((x) => x.brand_id === selectedId);
  const selectedMarket = markets.find((x) => x.market_id === selectedMarketId);

  return (
    <main className="space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-lg font-bold text-foreground">品牌与市场配置</h1>
          <p className="mt-0.5 text-xs text-muted-foreground">
            品牌包与市场包解耦管理：切换品牌或拓展新市场只需维护对应配置，无需修改代码。
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex rounded-xl border border-slate-200 bg-slate-100 p-1">
            <button
              onClick={() => {
                setActiveTab("brand");
                setBanner(null);
              }}
              className={`rounded-lg px-4 py-1.5 text-xs font-semibold transition ${
                activeTab === "brand"
                  ? "bg-white text-indigo-700 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              品牌包配置 ({brands.length})
            </button>
            <button
              onClick={() => {
                setActiveTab("market");
                setBanner(null);
              }}
              className={`rounded-lg px-4 py-1.5 text-xs font-semibold transition ${
                activeTab === "market"
                  ? "bg-white text-indigo-700 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              市场包配置 ({markets.length})
            </button>
          </div>

          {activeTab === "brand" ? (
            <button
              onClick={() => setShowNewBrand((v) => !v)}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              + 新建品牌包
            </button>
          ) : (
            <button
              onClick={() => setShowNewMarket((v) => !v)}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
            >
              + 新建市场包
            </button>
          )}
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

      {/* ==================== TAB 1: BRAND PACK ==================== */}
      {activeTab === "brand" && (
        <>
          {showNewBrand && (
            <section className="grid grid-cols-1 gap-3 rounded-2xl border border-indigo-200 bg-indigo-50/40 p-5 md:grid-cols-4">
              <input
                value={newId}
                onChange={(e) => setNewId(e.target.value)}
                placeholder="brand_id，如 brand-b-us"
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-xs"
              />
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="品牌名称"
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
              />
              <input
                value={newCore}
                onChange={(e) => setNewCore(e.target.value)}
                placeholder="核心母句（一句话说明价值）"
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
              />
              <button
                onClick={() => void handleCreateBrand()}
                disabled={loading}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                确认新建品牌包
              </button>
            </section>
          )}

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            {/* Brand List & Versions */}
            <aside className="space-y-4 lg:col-span-4">
              <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                <h2 className="mb-2 text-xs font-bold text-slate-700">品牌包列表（{brands.length}）</h2>
                <div className="space-y-2">
                  {brands.map((b) => (
                    <button
                      key={b.brand_id}
                      onClick={() => setSelectedId(b.brand_id)}
                      className={`w-full rounded-xl border p-3 text-left text-xs transition ${
                        b.brand_id === selectedId
                          ? "border-indigo-500 bg-indigo-50 font-semibold text-indigo-950"
                          : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span>{b.name}</span>
                        <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px]">v{b.version}</span>
                      </div>
                      <p className="mt-0.5 font-mono text-[11px] text-slate-500">
                        {b.brand_id} · 市场 {b.market} · {b.category}
                      </p>
                    </button>
                  ))}
                </div>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                <h2 className="mb-2 text-xs font-bold text-slate-700">版本历史与回退</h2>
                <div className="space-y-2 text-xs">
                  {versions.length === 0 ? (
                    <p className="text-slate-400">暂无历史快照</p>
                  ) : (
                    versions.map((v) => (
                      <div key={v.id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
                        <div>
                          <span className="font-mono font-bold text-slate-800">v{v.version}</span>
                          <span className="ml-2 text-slate-600">{v.change_note}</span>
                          <p className="text-[11px] text-slate-400">{new Date(v.created_at).toLocaleString()}</p>
                        </div>
                        <div className="flex shrink-0 items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => setDiffVersion(v)}
                            className="inline-flex items-center gap-1 rounded border border-indigo-200 bg-indigo-50 px-2 py-1 text-[11px] font-medium text-indigo-700 hover:bg-indigo-100"
                          >
                            <GitCompare className="h-3 w-3" aria-hidden="true" />
                            对比
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmRollbackVer(v.version)}
                            disabled={loading}
                            className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium hover:bg-slate-100"
                          >
                            回退
                          </button>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </aside>

            {/* Brand Pack Editor */}
            {selectedBrand && (
              <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-8">
                <div className="mb-4 flex items-center justify-between">
                  <h2 className="text-sm font-bold text-slate-900">
                    编辑品牌包：{selectedBrand.name}（当前 v{selectedBrand.version}）
                  </h2>
                  <span className="font-mono text-xs text-slate-500">{selectedBrand.brand_id}</span>
                </div>

                <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-700">品牌名</label>
                    <input
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-700">品类</label>
                    <input
                      value={category}
                      onChange={(e) => setCategory(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-700">关联市场包（Market Pack）</label>
                    <select
                      value={brandMarket}
                      onChange={(e) => setBrandMarket(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                    >
                      {markets.map((m) => (
                        <option key={m.market_id} value={m.market_id}>
                          {m.market_id} — {m.name} ({m.language})
                        </option>
                      ))}
                      {!markets.some((m) => m.market_id === brandMarket) && brandMarket && (
                        <option value={brandMarket}>{brandMarket}（未配置市场包）</option>
                      )}
                    </select>
                  </div>

                  <div className="md:col-span-3">
                    <label className="mb-1 block text-xs font-semibold text-slate-700">核心母句</label>
                    <input
                      value={coreMessage}
                      onChange={(e) => setCoreMessage(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </div>
                  <div className="md:col-span-3">
                    <label className="mb-1 block text-xs font-semibold text-slate-700">价值解释</label>
                    <textarea
                      rows={2}
                      value={valueExplanation}
                      onChange={(e) => setValueExplanation(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </div>
                  <div className="md:col-span-3 grid grid-cols-1 gap-4 md:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        禁用话术（逗号分隔，命中即阻断 QC-3）
                      </label>
                      <input
                        value={bannedPhrases}
                        onChange={(e) => setBannedPhrases(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">竞品名单（逗号分隔）</label>
                      <input
                        value={competitors}
                        onChange={(e) => setCompetitors(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        认可的隐晦称呼清单（逗号分隔）
                      </label>
                      <input
                        value={approvedAliases}
                        onChange={(e) => setApprovedAliases(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        禁止的来源标签句式（逗号分隔）
                      </label>
                      <input
                        value={forbiddenPatterns}
                        onChange={(e) => setForbiddenPatterns(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        内容发布原则 · 能发（每行一条）
                      </label>
                      <textarea
                        rows={4}
                        value={dosText}
                        onChange={(e) => setDosText(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        内容发布原则 · 不能发（每行一条）
                      </label>
                      <textarea
                        rows={4}
                        value={dontsText}
                        onChange={(e) => setDontsText(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                  </div>
                  <div className="md:col-span-3">
                    <label className="mb-1 block text-xs font-semibold text-slate-700">案例库 Google Sheet 主库 URL</label>
                    <input
                      value={sheetUrl}
                      onChange={(e) => setSheetUrl(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                    />
                  </div>
                  <div className="flex items-center gap-3 md:col-span-3">
                    <input
                      value={changeNote}
                      onChange={(e) => setChangeNote(e.target.value)}
                      placeholder="本次修改备注（写入版本记录）"
                      className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                    <button
                      onClick={() => void handleSaveBrand()}
                      disabled={loading}
                      className="rounded-lg bg-slate-900 px-5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                    >
                      保存并生成新版本 (v{selectedBrand.version + 1})
                    </button>
                  </div>
                </div>
              </section>
            )}
          </div>
        </>
      )}

      {/* ==================== TAB 2: MARKET PACK ==================== */}
      {activeTab === "market" && (
        <>
          {showNewMarket && (
            <section className="grid grid-cols-1 gap-3 rounded-2xl border border-emerald-200 bg-emerald-50/40 p-5 md:grid-cols-4">
              <input
                value={newMarketId}
                onChange={(e) => setNewMarketId(e.target.value)}
                placeholder="市场编码，如 UK / CA / JP"
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-xs uppercase"
              />
              <input
                value={newMarketName}
                onChange={(e) => setNewMarketName(e.target.value)}
                placeholder="市场名称，如 英国市场 (UK)"
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
              />
              <input
                value={newMarketLang}
                onChange={(e) => setNewMarketLang(e.target.value)}
                placeholder="语言代码，如 en-GB / ja-JP"
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-xs"
              />
              <button
                onClick={() => void handleCreateMarket()}
                disabled={loading}
                className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
              >
                确认新建市场包
              </button>
            </section>
          )}

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            {/* Market Pack List + Runtime Effect Map */}
            <aside className="space-y-4 lg:col-span-4">
              <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                <h2 className="mb-2 text-xs font-bold text-slate-700">市场包列表（{markets.length}）</h2>
                <div className="space-y-2">
                  {markets.map((m) => {
                    const boundBrands = brands.filter((b) => b.market === m.market_id);
                    return (
                      <button
                        key={m.market_id}
                        onClick={() => setSelectedMarketId(m.market_id)}
                        className={`w-full rounded-xl border p-3 text-left text-xs transition ${
                          m.market_id === selectedMarketId
                            ? "border-emerald-500 bg-emerald-50 font-semibold text-emerald-950"
                            : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <span>{m.name}</span>
                          <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px]">{m.market_id}</span>
                        </div>
                        <p className="mt-1 font-mono text-[11px] text-slate-500">
                          {m.language} · AI 词 {m.ai_high_freq_words.length} · 质疑词 {m.skepticism_keywords.length} · 绑定品牌 {boundBrands.length}
                        </p>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-700">
                <h3 className="font-bold text-slate-900">市场包在系统中的实时生效点</h3>
                <ul className="mt-2 space-y-1.5 text-[11px] leading-relaxed text-slate-600">
                  <li>
                    • <strong>AI 高频词 / 套式短语</strong> → 实时注入 <code className="rounded bg-white px-1">QC-1</code> 11 项 AI 味打分与评论回复质检
                  </li>
                  <li>
                    • <strong>市场层安全排除清单</strong> → 实时注入 <code className="rounded bg-white px-1">L2 QG-3</code> 门禁，命中即阻断发布
                  </li>
                  <li>
                    • <strong>观众质疑词表</strong> → 实时注入 <code className="rounded bg-white px-1">ENGAGE-1 / DATA-5</code> 评论同步，自动标记疑似广告质疑并触发案例预警
                  </li>
                  <li>
                    • <strong>时区与合规要求</strong> → 供品牌关联、人设时区选择与合规人工核验参考
                  </li>
                </ul>
              </div>
            </aside>

            {/* Market Pack Editor */}
            {selectedMarket && (
              <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-8">
                <div className="mb-4 flex items-center justify-between">
                  <div>
                    <h2 className="text-sm font-bold text-slate-900">
                      编辑市场包：{selectedMarket.name}
                    </h2>
                    <p className="text-[11px] text-slate-500">
                      修改保存后立即对所有关联市场 <code className="font-mono">{selectedMarket.market_id}</code> 的品牌生效
                    </p>
                  </div>
                  <span className="rounded-md bg-emerald-100 px-2.5 py-1 font-mono text-xs font-bold text-emerald-800">
                    {selectedMarket.market_id}
                  </span>
                </div>

                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-700">市场名称</label>
                    <input
                      value={mkName}
                      onChange={(e) => setMkName(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-700">语言 / 语感代码</label>
                    <input
                      value={mkLanguage}
                      onChange={(e) => setMkLanguage(e.target.value)}
                      placeholder="例如 en-US"
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                    />
                  </div>
                  <div className="md:col-span-2">
                    <label className="mb-1 block text-xs font-semibold text-slate-700">
                      可用时区列表（逗号分隔，IANA 时区）
                    </label>
                    <input
                      value={mkTimezones}
                      onChange={(e) => setMkTimezones(e.target.value)}
                      placeholder="America/New_York, America/Chicago, America/Los_Angeles"
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                    />
                  </div>
                  <div className="md:col-span-2">
                    <label className="mb-1 block text-xs font-semibold text-slate-700">市场合规要求（Compliance Notes）</label>
                    <textarea
                      rows={2}
                      value={mkCompliance}
                      onChange={(e) => setMkCompliance(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </div>
                  <div className="md:col-span-2">
                    <label className="mb-1 block text-xs font-semibold text-slate-700">
                      AI 高频词表（逗号分隔 · 生效于 QC-1）
                    </label>
                    <textarea
                      rows={2}
                      value={mkAiWords}
                      onChange={(e) => setMkAiWords(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-700">
                      AI 套式短语（每行一条 · 生效于 QC-1）
                    </label>
                    <textarea
                      rows={5}
                      value={mkAiPhrases}
                      onChange={(e) => setMkAiPhrases(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                    />
                  </div>
                  <div className="space-y-4">
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        观众质疑词表（逗号分隔 · 生效于评论同步 ENGAGE-1）
                      </label>
                      <textarea
                        rows={2}
                        value={mkSkepticism}
                        onChange={(e) => setMkSkepticism(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-700">
                        安全排除清单（逗号分隔 · 生效于 L2 门禁）
                      </label>
                      <textarea
                        rows={2}
                        value={mkSafety}
                        onChange={(e) => setMkSafety(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
                      />
                    </div>
                  </div>
                  <div className="md:col-span-2">
                    <label className="mb-1 block text-xs font-semibold text-slate-700">
                      案例搜索方向（逗号分隔）
                    </label>
                    <input
                      value={mkSearchDirs}
                      onChange={(e) => setMkSearchDirs(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </div>

                  <div className="flex items-center justify-between gap-3 pt-2 md:col-span-2">
                    <button
                      onClick={() => setConfirmDeleteMarketId(selectedMarket.market_id)}
                      disabled={loading}
                      className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                    >
                      删除市场包 {selectedMarket.market_id}
                    </button>
                    <button
                      onClick={() => void handleSaveMarket()}
                      disabled={loading}
                      className="rounded-lg bg-emerald-600 px-6 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                    >
                      保存市场包配置
                    </button>
                  </div>
                </div>
              </section>
            )}
          </div>
        </>
      )}

      {/* Brand Version Field-Level Diff Modal */}
      <Dialog.Root
        open={diffVersion !== null}
        onOpenChange={(open) => {
          if (!open) setDiffVersion(null);
        }}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 flex max-h-[85vh] w-[94vw] max-w-3xl -translate-x-1/2 -translate-y-1/2 flex-col rounded-lg border border-border bg-white shadow-xl focus:outline-none">
            <div className="flex items-center justify-between border-b border-border px-5 py-4">
              <div>
                <Dialog.Title className="flex items-center gap-2 text-base font-bold text-foreground">
                  <GitCompare className="h-4 w-4 text-primary" aria-hidden="true" />
                  版本差异对比：v{diffVersion?.version} ⇄ 当前版本 v{selectedBrand?.version}
                </Dialog.Title>
                <Dialog.Description className="mt-0.5 text-xs text-muted-foreground">
                  {diffVersion?.change_note} · {diffVersion ? new Date(diffVersion.created_at).toLocaleString() : ""}
                </Dialog.Description>
              </div>
              <Dialog.Close asChild>
                <button type="button" aria-label="关闭差异对比" className="rounded p-1 text-muted-foreground hover:bg-muted">
                  <X className="h-4 w-4" />
                </button>
              </Dialog.Close>
            </div>

            {diffVersion && selectedBrand && (() => {
              const snap = diffVersion.snapshot || {};
              const fields: Array<{ key: keyof BrandItem; label: string }> = [
                { key: "name", label: "品牌名称" },
                { key: "category", label: "行业品类" },
                { key: "market", label: "目标市场" },
                { key: "core_message", label: "核心母句" },
                { key: "value_explanation", label: "价值解释" },
                { key: "banned_phrases", label: "禁用话术" },
                { key: "approved_aliases", label: "认可的隐晦称呼" },
                { key: "forbidden_source_patterns", label: "禁止来源标签句式" },
                { key: "forbidden_competitors", label: "竞品名单" },
                { key: "dos", label: "发布原则 · 能发" },
                { key: "donts", label: "发布原则 · 不能发" },
              ];
              const fmtVal = (v: unknown) => {
                if (Array.isArray(v)) return v.length ? v.join(" / ") : "（空）";
                if (v === null || v === undefined || v === "") return "（空）";
                return String(v);
              };
              const rows = fields.map((f) => {
                const oldVal = fmtVal(snap[f.key]);
                const curVal = fmtVal(selectedBrand[f.key]);
                return { ...f, oldVal, curVal, changed: oldVal !== curVal };
              });
              const changedCount = rows.filter((r) => r.changed).length;

              return (
                <>
                  <div className="flex-1 space-y-3 overflow-y-auto p-5">
                    <div className="flex items-center justify-between rounded-md bg-muted/60 px-3 py-2 text-xs">
                      <span>
                        共检查 <strong>{rows.length}</strong> 项品牌配置字段，其中{" "}
                        <strong className={changedCount > 0 ? "text-primary" : "text-emerald-700"}>
                          {changedCount}
                        </strong>{" "}
                        项存在差异
                      </span>
                      <span className="text-muted-foreground">红色为历史 v{diffVersion.version}，绿色为当前 v{selectedBrand.version}</span>
                    </div>

                    <div className="space-y-2.5">
                      {rows.map((r) => (
                        <div
                          key={r.key}
                          className={`rounded-md border p-3 text-xs ${
                            r.changed ? "border-indigo-200 bg-indigo-50/20" : "border-border bg-white opacity-70"
                          }`}
                        >
                          <div className="mb-1.5 flex items-center justify-between">
                            <span className="font-semibold text-foreground">{r.label}</span>
                            <span
                              className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                                r.changed ? "bg-indigo-100 text-indigo-700" : "bg-muted text-muted-foreground"
                              }`}
                            >
                              {r.changed ? "有变更" : "无变化"}
                            </span>
                          </div>
                          {r.changed ? (
                            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                              <div className="rounded border border-rose-200 bg-rose-50/70 p-2 text-rose-900">
                                <p className="mb-0.5 text-[11px] font-semibold text-rose-700">历史 v{diffVersion.version}</p>
                                <p className="whitespace-pre-wrap break-words">{r.oldVal}</p>
                              </div>
                              <div className="rounded border border-emerald-200 bg-emerald-50/70 p-2 text-emerald-900">
                                <p className="mb-0.5 text-[11px] font-semibold text-emerald-700">当前 v{selectedBrand.version}</p>
                                <p className="whitespace-pre-wrap break-words">{r.curVal}</p>
                              </div>
                            </div>
                          ) : (
                            <p className="truncate text-muted-foreground">{r.curVal}</p>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="flex items-center justify-end gap-2 border-t border-border px-5 py-3.5">
                    <button
                      type="button"
                      onClick={() => setDiffVersion(null)}
                      className="rounded-md border border-border bg-white px-3.5 py-1.5 text-xs font-medium hover:bg-muted"
                    >
                      关闭
                    </button>
                    {diffVersion.version !== selectedBrand.version && (
                      <button
                        type="button"
                        onClick={() => {
                          const targetVer = diffVersion.version;
                          setDiffVersion(null);
                          setConfirmRollbackVer(targetVer);
                        }}
                        className="rounded-md bg-primary px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-primary/90"
                      >
                        回退至 v{diffVersion.version}
                      </button>
                    )}
                  </div>
                </>
              );
            })()}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      <ConfirmDialog
        open={confirmRollbackVer !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmRollbackVer(null);
        }}
        title={`回退品牌包至 v${confirmRollbackVer ?? ""}`}
        description={`回退后会以 v${confirmRollbackVer ?? ""} 的配置生成新版本并立即影响后续内容质检与生成。`}
        tone="warning"
        confirmLabel="确认回退版本"
        requireConfirmText={selectedBrand?.name}
        loading={loading}
        onConfirm={() => (confirmRollbackVer !== null ? handleRollback(confirmRollbackVer) : undefined)}
      />

      <ConfirmDialog
        open={confirmDeleteMarketId !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmDeleteMarketId(null);
        }}
        title={`删除市场包 ${confirmDeleteMarketId ?? ""}`}
        description="若仍有品牌包绑定该市场，系统会阻止删除以防运行期引用失效。"
        tone="danger"
        confirmLabel="确认删除"
        loading={loading}
        onConfirm={() => (confirmDeleteMarketId ? handleDeleteMarket(confirmDeleteMarketId) : undefined)}
      />
    </main>
  );
}
