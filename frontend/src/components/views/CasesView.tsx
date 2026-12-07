"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { TermHint } from "@/components/ui/tooltip";
import {
  CL1CheckResult,
  CaseBatchImportResult,
  CaseMaintenanceSummary,
  CaseUsagesResponse,
  ReferenceCaseItem,
  archiveCase,
  checkCaseCL1,
  fetchCaseMaintenanceSummary,
  fetchCaseUsages,
  fetchCases,
  importCasesFile,
  restoreCase,
  submitCase,
  updateCase,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { TERMS } from "@/lib/dictionaries/terms";

const SAMPLE_CASE_JSON = {
  case_id: "TH-DATING-099",
  title_zh: "示例新案例：第一次见面他记得我随口提过的书店",
  url: "https://www.threads.net/@demo_user/post/099",
  author: "@demo_user",
  post_date: "2026-11-20",
  market: "US",
  language: "en",
  human_confirmation: "已确认",
  source: {
    first_post: "Mentioned a tiny used bookstore once in passing on Tuesday. He planned our Saturday walk right past it.",
    author_thread: [],
    visible_comments: [],
    coverage_note: "仅首帖存档",
    evidence_level: "仅首帖",
  },
  assessment: {
    interaction: { ai: "好", ai_note: "细节打动人", human: "好", human_note: "" },
    resonance: { ai: "好", ai_note: "被认真倾听的强共鸣", human: "好", human_note: "" },
    hook: { ai: "好", ai_note: "简洁时间线反差", human: "好", human_note: "" },
    series: { ai: "中-好", ai_note: "可做绿旗系列", human: "中-好", human_note: "" },
    adaptation: { ai: "好", ai_note: "主体可用", human: "好", human_note: "" },
  },
  tags: { form: "短故事", valence: "正向" },
  usage_scope: "主体",
  carrier: "文字",
  insertion: "允许",
  insertion_note: "可作为相识来源自然文字植入",
  constraints: ["不出现竞品名", "补一个具体兴趣契合点"],
  has_unresolved_conflict: false,
  elements: [
    {
      element_id: "TH-DATING-099-E1",
      role: "故事结构",
      mechanism: "无意提及的小偏好 → 几天后对方用具体行动回应",
      pattern: "Casually mentioned {small_preference} on {day_1}. On {day_2} they planned {thoughtful_action}.",
      evidence: "首帖全文",
    },
  ],
};

export default function CasesWorkbenchPage() {
  const [cases, setCases] = useState<ReferenceCaseItem[]>([]);
  const [maintenance, setMaintenance] = useState<CaseMaintenanceSummary | null>(null);
  const [showRetirementOnly, setShowRetirementOnly] = useState(false);
  const [statusFilter, setStatusFilter] = useState("ADMITTED");
  const [scopeFilter, setScopeFilter] = useState("");

  // P0-3 Case Detail Drawer (Usages & AI Breakdown)
  const [drawerCase, setDrawerCase] = useState<ReferenceCaseItem | null>(null);
  const [drawerTab, setDrawerTab] = useState<"usages" | "breakdown">("usages");
  const [drawerUsages, setDrawerUsages] = useState<CaseUsagesResponse | null>(null);
  const [drawerLoading, setDrawerLoading] = useState(false);

  // CL-1 & CL-2 Admission form
  const [jsonInput, setJsonInput] = useState(JSON.stringify(SAMPLE_CASE_JSON, null, 2));
  const [cl1Result, setCl1Result] = useState<CL1CheckResult | null>(null);
  const [cl2, setCl2] = useState({
    can_understand_original: true,
    analysis_grounded_in_archive: true,
    passes_safety_exclusions: true,
    no_brand_safety_risk: true,
    route_to_negative_library: false,
  });
  const [msg, setMsg] = useState("");
  const [loading, setLoading] = useState(false);
  const [archiveTargetId, setArchiveTargetId] = useState<string | null>(null);

  // Batch upload (.xlsx / .csv / .json) state
  const [importReport, setImportReport] = useState<CaseBatchImportResult | null>(null);

  // Inline Edit Case state
  const [editingCaseId, setEditingCaseId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editHumanConf, setEditHumanConf] = useState("已确认");
  const [editFormType, setEditFormType] = useState("短故事");
  const [editValence, setEditValence] = useState("正向");
  const [editScope, setEditScope] = useState("主体");
  const [editCarrier, setEditCarrier] = useState("文字");
  const [editInsertion, setEditInsertion] = useState("允许");
  const [editInsertionNote, setEditInsertionNote] = useState("");
  const [editConstraintsText, setEditConstraintsText] = useState("");
  const [editFirstPost, setEditFirstPost] = useState("");
  const [editElements, setEditElements] = useState<
    Array<{ element_id: string; role: string; mechanism: string; pattern: string; evidence: string }>
  >([]);

  const loadCases = useCallback(async () => {
    setLoading(true);
    try {
      const [data, maint] = await Promise.all([
        fetchCases({
          status: statusFilter || undefined,
          usage_scope: scopeFilter || undefined,
        }),
        fetchCaseMaintenanceSummary(),
      ]);
      setCases(data);
      setMaintenance(maint);
    } catch (err) {
      setMsg(`加载案例库失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  }, [statusFilter, scopeFilter]);

  const handleArchiveCase = async (caseId: string, reason: string) => {
    if (!reason.trim()) return;
    setLoading(true);
    try {
      const res = await archiveCase(caseId, { reason: reason.trim(), operator: "web-console" });
      toast.success(`案例 ${res.case_id} 已归档（当前活跃案例：${res.active_count} 条）`);
      setArchiveTargetId(null);
      await loadCases();
    } catch (err) {
      toast.error(`归档失败：${errorMessage(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleRestoreCase = async (caseId: string) => {
    setLoading(true);
    try {
      const res = await restoreCase(caseId);
      setMsg(`案例 ${res.case_id} 已恢复为活跃状态（当前活跃案例：${res.active_count} 条）`);
      await loadCases();
    } catch (err) {
      setMsg(`恢复失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadCases();
  }, [loadCases]);

  const handleRunCL1 = async () => {
    setLoading(true);
    setMsg("");
    try {
      const parsed = JSON.parse(jsonInput);
      const res = await checkCaseCL1(parsed);
      setCl1Result(res);
      setMsg(res.passed ? "CL-1 十项机检全部通过，可继续完成 CL-2 四问并提交入库。" : `CL-1 未通过：${res.failed_codes.join(", ")}`);
    } catch (err) {
      setMsg(`机检失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleSubmitAdmission = async () => {
    setLoading(true);
    setMsg("");
    try {
      const parsed = JSON.parse(jsonInput);
      const res = await submitCase({ case: parsed, cl2_answers: cl2, operator: "web-console" });
      setMsg(`案例 ${res.case.case_id} 已成功写入，当前状态：${res.case.status}`);
      await loadCases();
    } catch (err) {
      setMsg(`入库失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const openCaseDrawer = async (c: ReferenceCaseItem, tab: "usages" | "breakdown" = "usages") => {
    setDrawerCase(c);
    setDrawerTab(tab);
    setDrawerUsages(null);
    setDrawerLoading(true);
    try {
      const res = await fetchCaseUsages(c.case_id);
      setDrawerUsages(res);
    } catch (err) {
      setMsg(`加载案例引用详情失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setDrawerLoading(false);
    }
  };

  const openEditCase = (c: ReferenceCaseItem) => {
    if (editingCaseId === c.case_id) {
      setEditingCaseId(null);
      return;
    }
    setEditingCaseId(c.case_id);
    setEditTitle(c.title_zh || "");
    setEditHumanConf(c.human_confirmation || "已确认");
    setEditFormType(c.form || "短故事");
    setEditValence(c.valence || "正向");
    setEditScope(c.usage_scope || "主体");
    setEditCarrier(c.carrier || "文字");
    setEditInsertion(c.insertion || "允许");
    setEditInsertionNote(c.insertion_note || "");
    setEditConstraintsText((c.constraints || []).join("\n"));
    setEditFirstPost(String(c.source?.first_post || ""));
    setEditElements(
      (c.elements || []).map((e) => ({
        element_id: e.element_id,
        role: e.role,
        mechanism: e.mechanism,
        pattern: e.pattern,
        evidence: e.evidence,
      })),
    );
  };

  const handleSaveEditCase = async (caseId: string) => {
    setLoading(true);
    setMsg("");
    try {
      const updated = await updateCase(caseId, {
        title_zh: editTitle.trim(),
        human_confirmation: editHumanConf,
        form: editFormType,
        valence: editValence,
        usage_scope: editScope,
        carrier: editCarrier,
        insertion: editInsertion,
        insertion_note: editInsertionNote.trim(),
        constraints: editConstraintsText
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
        first_post: editFirstPost.trim(),
        elements: editElements,
        operator: "web-console",
      });
      setMsg(`案例 ${updated.case_id} 已在线更新并记录审计日志！`);
      setEditingCaseId(null);
      await loadCases();
    } catch (err) {
      setMsg(`保存修改失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleBatchUpload = async (file: File | null) => {
    if (!file) return;
    setLoading(true);
    setMsg("");
    setImportReport(null);
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let binary = "";
      for (let i = 0; i < bytes.length; i += 8192) {
        binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
      }
      const b64 = btoa(binary);
      const res = await importCasesFile({
        filename: file.name,
        content_base64: b64,
        operator: "web-console",
      });
      setImportReport(res);
      setMsg(
        `批量导入完成（${res.filename}）：共 ${res.total_rows} 行，新增 ${res.created} 条，更新 ${res.updated} 条，跳过 ${res.skipped} 条。`,
      );
      await loadCases();
    } catch (err) {
      setMsg(`批量导入失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  const handleDownloadCsvTemplate = () => {
    const header =
      "case_id,title_zh,url,author,post_date,form,valence,usage_scope,carrier,insertion,insertion_note,human_confirmation,constraints,first_post,element_role,element_mechanism,element_pattern";
    const sample =
      'TH-DATING-201,"示例：他记得我随口提过的小众书店","https://www.threads.net/@demo/post/201","@demo","2026-12-01","短故事","正向","主体","文字","允许","自然文字植入相识来源","已确认","不出现竞品名;补一个具体兴趣点","mentioned a tiny used bookstore once on tuesday and he planned our saturday walk right past it.","故事结构","无意提及的小偏好被具体行动回应","mentioned {detail} once and they planned {action} around it"';
    const csvContent = "\uFEFF" + header + "\n" + sample + "\n";
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "cases_import_template.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <main className="space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-lg font-bold text-foreground">案例库</h1>
          <p className="mt-0.5 text-xs text-muted-foreground">
            管理参考案例、查看引用记录、批量导入更新，并执行{" "}
            <TermHint label={TERMS.cl1.label} hint={TERMS.cl1.hint} /> 与{" "}
            <TermHint label={TERMS.cl2.label} hint={TERMS.cl2.hint} />。
          </p>
        </div>
        <div className="flex gap-2 text-xs">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
          >
            <option value="ADMITTED">已入库活跃 (ADMITTED)</option>
            <option value="ARCHIVED">已淘汰归档 (ARCHIVED)</option>
            <option value="NEGATIVE">负例库 (NEGATIVE)</option>
          </select>
          <select
            value={scopeFilter}
            onChange={(e) => setScopeFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
          >
            <option value="">全部用途范围</option>
            <option value="主体">主体</option>
            <option value="结构">结构</option>
            <option value="辅助">辅助</option>
            <option value="互动">互动</option>
          </select>
        </div>
      </div>

      {msg && <div className="rounded-xl bg-slate-100 px-4 py-2.5 text-xs font-medium text-slate-800">{msg}</div>}

      {/* Batch Upload (.xlsx / .csv / .json) */}
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-indigo-200 bg-indigo-50/40 p-4 text-xs shadow-sm">
        <div>
          <h2 className="font-bold text-indigo-950">批量导入 / 增量更新案例库（支持 .xlsx / .csv / .json）</h2>
          <p className="mt-0.5 text-[11px] text-slate-600">
            按 <code className="rounded bg-white px-1 font-mono">case_id</code> 自动识别新增或覆盖更新，保留历史使用次数与打回/质疑归因。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handleDownloadCsvTemplate}
            type="button"
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
          >
            下载 CSV 导入模板
          </button>
          <label className="cursor-pointer rounded-lg bg-indigo-600 px-4 py-1.5 font-semibold text-white hover:bg-indigo-700">
            上传 Excel / CSV / JSON
            <input
              type="file"
              accept=".xlsx,.csv,.json"
              disabled={loading}
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0] || null;
                e.currentTarget.value = "";
                void handleBatchUpload(f);
              }}
            />
          </label>
        </div>
        {importReport && (
          <div className="w-full rounded-xl border border-indigo-100 bg-white p-3 text-[11px] text-slate-700">
            <div className="flex flex-wrap gap-4 font-medium">
              <span>文件：{importReport.filename}</span>
              <span className="text-emerald-700">新增：{importReport.created}</span>
              <span className="text-indigo-700">更新：{importReport.updated}</span>
              <span className="text-amber-700">跳过：{importReport.skipped}</span>
            </div>
            {importReport.errors.length > 0 && (
              <ul className="mt-1.5 list-disc pl-4 text-rose-700">
                {importReport.errors.map((errText, idx) => (
                  <li key={idx}>{errText}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </section>

      {/* Capacity & Retirement Maintenance Banner */}
      {maintenance && (
        <section
          className={`flex flex-wrap items-center justify-between gap-3 rounded-2xl border p-4 text-xs shadow-sm ${
            maintenance.over_capacity
              ? "border-amber-300 bg-amber-50 text-amber-950"
              : "border-slate-200 bg-white text-slate-700"
          }`}
        >
          <div className="flex flex-wrap items-center gap-4">
            <span>
              活跃容量：
              <strong className="font-mono text-sm">
                {maintenance.active_count} / {maintenance.capacity_limit}
              </strong>
              {maintenance.over_capacity && (
                <span className="ml-1.5 rounded bg-amber-200 px-1.5 py-0.5 text-[11px] font-bold">
                  超限，建议归档 {maintenance.active_count - maintenance.capacity_limit} 条
                </span>
              )}
            </span>
            <span>
              已归档：<strong>{maintenance.archived_count}</strong> 条
            </span>
            <span>
              单案例使用硬上限：<strong>{maintenance.max_case_usage_count} 次</strong>（满上限自动停选）
            </span>
          </div>
          <button
            onClick={() => setShowRetirementOnly((v) => !v)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
              showRetirementOnly
                ? "bg-rose-600 text-white"
                : "border border-rose-300 bg-white text-rose-700 hover:bg-rose-50"
            }`}
          >
            {showRetirementOnly
              ? "显示全部案例"
              : `仅看待淘汰建议 (${maintenance.retirement_candidates_count} 条)`}
          </button>
        </section>
      )}

      {/* Admitted Cases List */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        {(() => {
          const retireMap = new Map(
            (maintenance?.retirement_candidates || []).map((r) => [r.case_id, r.reasons]),
          );
          const visibleCases = showRetirementOnly ? cases.filter((c) => retireMap.has(c.case_id)) : cases;
          return (
            <>
              <h2 className="mb-3 text-sm font-bold text-slate-800">
                案例列表（当前显示 {visibleCases.length} / {cases.length} 条）
              </h2>
              <div className="space-y-2.5">
                {visibleCases.map((c) => {
                  const retireReasons = retireMap.get(c.case_id);
                  return (
                    <div key={c.case_id} className="rounded-xl border border-slate-200 p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2.5">
                          <span className="font-mono text-xs font-bold text-indigo-700">{c.case_id}</span>
                          <button
                            type="button"
                            onClick={() => void openCaseDrawer(c, "usages")}
                            className="text-left text-sm font-semibold text-slate-900 hover:text-indigo-700 hover:underline"
                          >
                            {c.title_zh}
                          </button>
                          {retireReasons && (
                            <span className="rounded bg-rose-100 px-2 py-0.5 text-[11px] font-semibold text-rose-800">
                              待淘汰：{retireReasons.join("；")}
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 text-xs">
                          <button
                            type="button"
                            title="点击查看引用详情"
                            onClick={() => void openCaseDrawer(c, "usages")}
                            className={`rounded-full px-3 py-1 text-[11px] font-semibold transition ${
                              c.usage_count > 0
                                ? "bg-indigo-100 text-indigo-800 hover:bg-indigo-200"
                                : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                            }`}
                          >
                            用了 {c.usage_count} 次
                          </button>
                          <button
                            onClick={() => openEditCase(c)}
                            disabled={loading}
                            className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                          >
                            {editingCaseId === c.case_id ? "取消编辑" : "编辑"}
                          </button>
                          {c.status === "ADMITTED" ? (
                            <button
                              onClick={() => setArchiveTargetId(c.case_id)}
                              disabled={loading}
                              className="rounded border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                            >
                              归档
                            </button>
                          ) : c.status === "ARCHIVED" ? (
                            <button
                              onClick={() => void handleRestoreCase(c.case_id)}
                              disabled={loading}
                              className="rounded border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-700 hover:bg-emerald-100"
                            >
                              恢复
                            </button>
                          ) : null}
                        </div>
                      </div>

                      {editingCaseId === c.case_id && (
                        <div className="mt-3 space-y-3 rounded-xl border border-indigo-200 bg-indigo-50/30 p-4 text-xs">
                          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                            <div className="md:col-span-2">
                              <label className="mb-1 block font-semibold text-slate-700">中文标题</label>
                              <input
                                value={editTitle}
                                onChange={(e) => setEditTitle(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                              />
                            </div>
                            <div>
                              <label className="mb-1 block font-semibold text-slate-700">人工确认状态 (CASE-4)</label>
                              <select
                                value={editHumanConf}
                                onChange={(e) => setEditHumanConf(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                              >
                                <option value="已确认">已确认（可做 PR 骨架）</option>
                                <option value="仅AI初评">仅AI初评（禁做 PR 骨架）</option>
                                <option value="待复核">待复核</option>
                              </select>
                            </div>
                            <div>
                              <label className="mb-1 block font-semibold text-slate-700">题材形式</label>
                              <select
                                value={editFormType}
                                onChange={(e) => setEditFormType(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                              >
                                <option value="短故事">短故事</option>
                                <option value="对话体短故事">对话体短故事</option>
                                <option value="短文 + 聊天截图">短文 + 聊天截图</option>
                                <option value="截图（资料卡）">截图（资料卡）</option>
                                <option value="提问">提问</option>
                              </select>
                            </div>
                            <div>
                              <label className="mb-1 block font-semibold text-slate-700">情绪方向</label>
                              <select
                                value={editValence}
                                onChange={(e) => setEditValence(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                              >
                                <option value="正向">正向</option>
                                <option value="中性">中性</option>
                                <option value="负向">负向</option>
                              </select>
                            </div>
                            <div>
                              <label className="mb-1 block font-semibold text-slate-700">用途范围</label>
                              <select
                                value={editScope}
                                onChange={(e) => setEditScope(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                              >
                                <option value="主体">主体</option>
                                <option value="结构">结构</option>
                                <option value="辅助">辅助</option>
                                <option value="互动">互动</option>
                              </select>
                            </div>
                            <div>
                              <label className="mb-1 block font-semibold text-slate-700">植入许可</label>
                              <select
                                value={editInsertion}
                                onChange={(e) => setEditInsertion(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                              >
                                <option value="允许">允许</option>
                                <option value="有条件">有条件</option>
                                <option value="禁止">禁止</option>
                              </select>
                            </div>
                            <div>
                              <label className="mb-1 block font-semibold text-slate-700">植入载体</label>
                              <select
                                value={editCarrier}
                                onChange={(e) => setEditCarrier(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                              >
                                <option value="文字">文字</option>
                                <option value="界面">界面</option>
                                <option value="无">无</option>
                              </select>
                            </div>
                            <div>
                              <label className="mb-1 block font-semibold text-slate-700">植入说明</label>
                              <input
                                value={editInsertionNote}
                                onChange={(e) => setEditInsertionNote(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                              />
                            </div>
                            <div className="md:col-span-3">
                              <label className="mb-1 block font-semibold text-slate-700">原帖存档全文</label>
                              <textarea
                                rows={2}
                                value={editFirstPost}
                                onChange={(e) => setEditFirstPost(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                              />
                            </div>
                            <div className="md:col-span-3">
                              <label className="mb-1 block font-semibold text-slate-700">继承约束（每行一条）</label>
                              <textarea
                                rows={2}
                                value={editConstraintsText}
                                onChange={(e) => setEditConstraintsText(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                              />
                            </div>
                          </div>

                          {editElements.length > 0 && (
                            <div className="space-y-2">
                              <div className="font-semibold text-slate-700">元素拆解（{editElements.length}）</div>
                              {editElements.map((el, idx) => (
                                <div key={el.element_id} className="grid grid-cols-1 gap-2 rounded-lg border border-slate-200 bg-white p-2.5 md:grid-cols-12">
                                  <div className="font-mono font-bold text-slate-600 md:col-span-2">{el.element_id}</div>
                                  <select
                                    value={el.role}
                                    onChange={(e) => {
                                      const next = [...editElements];
                                      next[idx] = { ...next[idx], role: e.target.value };
                                      setEditElements(next);
                                    }}
                                    className="rounded border border-slate-300 px-2 py-1 md:col-span-2"
                                  >
                                    <option value="故事结构">故事结构</option>
                                    <option value="视觉证据">视觉证据</option>
                                    <option value="语言节奏">语言节奏</option>
                                    <option value="评论入口">评论入口</option>
                                    <option value="具体细节">具体细节</option>
                                  </select>
                                  <input
                                    value={el.mechanism}
                                    onChange={(e) => {
                                      const next = [...editElements];
                                      next[idx] = { ...next[idx], mechanism: e.target.value };
                                      setEditElements(next);
                                    }}
                                    placeholder="核心机制"
                                    className="rounded border border-slate-300 px-2 py-1 md:col-span-4"
                                  />
                                  <input
                                    value={el.pattern}
                                    onChange={(e) => {
                                      const next = [...editElements];
                                      next[idx] = { ...next[idx], pattern: e.target.value };
                                      setEditElements(next);
                                    }}
                                    placeholder="结构模式"
                                    className="rounded border border-slate-300 px-2 py-1 md:col-span-4"
                                  />
                                </div>
                              ))}
                            </div>
                          )}

                          <div className="flex justify-end gap-2">
                            <button
                              onClick={() => setEditingCaseId(null)}
                              className="rounded-lg border border-slate-300 bg-white px-4 py-1.5 font-medium text-slate-700"
                            >
                              取消
                            </button>
                            <button
                              onClick={() => void handleSaveEditCase(c.case_id)}
                              disabled={loading}
                              className="rounded-lg bg-slate-900 px-5 py-1.5 font-semibold text-white hover:bg-slate-800"
                            >
                              保存案例修改
                            </button>
                          </div>
                        </div>
                      )}

                    </div>
                  );
                })}
              </div>
            </>
          );
        })()}
      </section>

      {/* CL-1 + CL-2 Admission Tool */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-7">
          <h2 className="mb-2 text-sm font-bold text-slate-800">新案例准入测试 (JSON Payload)</h2>
          <textarea
            rows={18}
            value={jsonInput}
            onChange={(e) => setJsonInput(e.target.value)}
            className="w-full rounded-xl border border-slate-300 bg-slate-50 p-3 font-mono text-xs"
          />
          <div className="mt-3 flex gap-2">
            <button
              onClick={() => void handleRunCL1()}
              disabled={loading}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              1. 执行 CL-1 十项机检
            </button>
            <button
              onClick={() => void handleSubmitAdmission()}
              disabled={loading}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              2. 提交 CL-2 四问并入库
            </button>
          </div>
        </div>

        <div className="space-y-4 lg:col-span-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="mb-2 text-xs font-bold text-slate-800">CL-2 人工复读四问</h3>
            <div className="space-y-2 text-xs text-slate-700">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={cl2.can_understand_original}
                  onChange={(e) => setCl2({ ...cl2, can_understand_original: e.target.checked })}
                />
                1. 原文我能读懂吗？
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={cl2.analysis_grounded_in_archive}
                  onChange={(e) => setCl2({ ...cl2, analysis_grounded_in_archive: e.target.checked })}
                />
                2. 分析的依据都能在存档里找到吗？
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={cl2.passes_safety_exclusions}
                  onChange={(e) => setCl2({ ...cl2, passes_safety_exclusions: e.target.checked })}
                />
                3. 没有命中安全排除清单吗？
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={cl2.no_brand_safety_risk}
                  onChange={(e) => setCl2({ ...cl2, no_brand_safety_risk: e.target.checked })}
                />
                4. 拿来学习没有品牌安全风险吗？
              </label>
              <label className="flex items-center gap-2 pt-1 text-amber-800">
                <input
                  type="checkbox"
                  checked={cl2.route_to_negative_library}
                  onChange={(e) => setCl2({ ...cl2, route_to_negative_library: e.target.checked })}
                />
                （若未全过）分流进入负例库 (CL-4)
              </label>
            </div>
          </div>

          {cl1Result && (
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <h3 className="mb-2 text-xs font-bold text-slate-800">
                CL-1 机检明细：{cl1Result.passed ? "✓ 全部通过" : `✕ 失败 (${cl1Result.failed_codes.join(", ")})`}
              </h3>
              <div className="space-y-1.5 text-xs">
                {cl1Result.items.map((it) => (
                  <div key={it.code} className="flex items-start justify-between gap-2 rounded bg-slate-50 px-2.5 py-1.5">
                    <div>
                      <span className="font-mono font-bold">{it.code}</span> {it.name}
                      <p className="text-[11px] text-slate-500">{it.detail}</p>
                    </div>
                    <span className={it.passed ? "font-bold text-emerald-600" : "font-bold text-rose-600"}>
                      {it.passed ? "PASS" : "FAIL"}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </section>

      {/* P0-3 Case Detail Slide-over Drawer (Usages & AI Breakdown) */}
      {drawerCase && (
        <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]">
          <div className="flex h-full w-full max-w-2xl flex-col bg-white shadow-2xl">
            <div className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-bold text-indigo-700">{drawerCase.case_id}</span>
                  <span className="rounded-full bg-indigo-100 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-800">
                    用了 {drawerUsages?.usage_count ?? drawerCase.usage_count} 次
                  </span>
                </div>
                <h3 className="mt-1 text-base font-bold text-slate-900">{drawerCase.title_zh}</h3>
              </div>
              <button
                type="button"
                onClick={() => setDrawerCase(null)}
                className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-100"
              >
                关闭 ✕
              </button>
            </div>

            <div className="flex gap-2 border-b border-slate-200 px-5 pt-3 text-xs font-semibold">
              <button
                type="button"
                onClick={() => setDrawerTab("usages")}
                className={`border-b-2 pb-2.5 transition ${
                  drawerTab === "usages"
                    ? "border-indigo-600 text-indigo-700"
                    : "border-transparent text-slate-500 hover:text-slate-800"
                }`}
              >
                引用记录 ({drawerUsages?.usages.length ?? 0})
              </button>
              <button
                type="button"
                onClick={() => setDrawerTab("breakdown")}
                className={`border-b-2 pb-2.5 transition ${
                  drawerTab === "breakdown"
                    ? "border-indigo-600 text-indigo-700"
                    : "border-transparent text-slate-500 hover:text-slate-800"
                }`}
              >
                AI 爆点拆解 ({drawerCase.elements.length})
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-5 text-xs">
              {drawerTab === "usages" ? (
                drawerLoading ? (
                  <p className="py-8 text-center text-slate-400">正在加载引用记录...</p>
                ) : !drawerUsages || drawerUsages.usages.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50 p-8 text-center text-slate-500">
                    该案例暂未被任何账号引用
                  </div>
                ) : (
                  <div className="space-y-3">
                    {drawerUsages.usages.map((u) => (
                      <div key={u.id} className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono font-bold text-slate-900">{u.account_handle}</span>
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                u.post_type === "PR贴"
                                  ? "bg-purple-100 text-purple-800"
                                  : "bg-slate-200 text-slate-700"
                              }`}
                            >
                              {u.post_type}
                            </span>
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                u.status === "PUBLISHED"
                                  ? "bg-emerald-100 text-emerald-800"
                                  : "bg-indigo-100 text-indigo-800"
                              }`}
                            >
                              {u.status === "PUBLISHED" ? "已发布" : u.status}
                            </span>
                          </div>
                          <span className="font-mono text-[11px] text-slate-500">
                            {u.used_at ? new Date(u.used_at).toLocaleString() : "-"}
                          </span>
                        </div>
                        <p className="mt-2 whitespace-pre-wrap rounded-lg bg-white p-2.5 text-slate-700">
                          {u.body_preview || "（无正文快照）"}
                        </p>
                        {u.threads_post_id && (
                          <div className="mt-1.5 font-mono text-[10px] text-emerald-700">
                            Threads Post ID: {u.threads_post_id}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )
              ) : (
                <div className="space-y-4">
                  <div className="rounded-xl bg-slate-50 p-3.5 text-slate-700">
                    <div className="mb-1 font-bold text-slate-900">原帖首帖存档</div>
                    <p className="whitespace-pre-wrap leading-relaxed">{drawerCase.source?.first_post || "暂无存档"}</p>
                  </div>
                  <div className="space-y-2.5">
                    {drawerCase.elements.map((el) => (
                      <div key={el.element_id} className="rounded-xl border border-slate-200 bg-white p-3.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="rounded bg-indigo-50 px-2 py-0.5 font-semibold text-indigo-800">
                            爆点类型：{el.role}
                          </span>
                          <span className="font-mono text-[11px] text-slate-400">{el.element_id}</span>
                        </div>
                        <p className="mt-2 text-slate-800">
                          <strong>生效原理：</strong>
                          {el.mechanism}
                        </p>
                        <p className="mt-1 font-mono text-[11px] text-slate-600">
                          <strong>复用句式：</strong>
                          {el.pattern}
                        </p>
                        <p className="mt-1 text-[11px] text-slate-400">出处：{el.evidence}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={archiveTargetId !== null}
        onOpenChange={(open) => {
          if (!open) setArchiveTargetId(null);
        }}
        title={`淘汰并归档案例 ${archiveTargetId ?? ""}`}
        description="归档后该案例将不再被内容创作抽选，历史引用与归因记录会完整保留，随时可恢复。"
        tone="warning"
        confirmLabel="确认归档"
        inputLabel="归档原因"
        inputPlaceholder="例如：已用满 5 次上限 / 热点过时 / 多次打回"
        defaultInputValue="已达使用上限或复用价值下降"
        inputRequired
        loading={loading}
        onConfirm={(reason) => (archiveTargetId && reason ? handleArchiveCase(archiveTargetId, reason) : undefined)}
      />
    </main>
  );
}
