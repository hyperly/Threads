"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  API_BASE,
  AccountItem,
  BrandItem,
  GenerationExecuteResponse,
  GenerationPlan,
  PersonaItem,
  approveCandidate,
  createGenerationPlan,
  executeGenerationPlan,
  executePublishTask,
  fetchAccounts,
  fetchBrands,
  fetchPersonas,
  generateVariants,
} from "@/lib/api";

export default function StudioPage() {
  const [brands, setBrands] = useState<BrandItem[]>([]);
  const [personas, setPersonas] = useState<PersonaItem[]>([]);
  const [accounts, setAccounts] = useState<AccountItem[]>([]);

  // Step 1: Topic & Assembly Config
  const [brandId, setBrandId] = useState("duet-us");
  const [personaKey, setPersonaKey] = useState("persona-ny-maya-01");
  const [genre, setGenre] = useState<"short-story" | "chat-log" | "profile-card" | "ask">("short-story");
  const [topic, setTopic] = useState("今天是个好天气");
  const [wantPr, setWantPr] = useState(false);
  const [fitPoint, setFitPoint] = useState("muay thai");

  // Step 2: Plan
  const [plan, setPlan] = useState<GenerationPlan | null>(null);

  // Step 3: Generation & Quality Gate
  const [execResult, setExecResult] = useState<GenerationExecuteResponse | null>(null);
  const [variants, setVariants] = useState<
    Array<{ variant_index: number; plan: GenerationPlan; result: GenerationExecuteResponse }>
  >([]);

  // Step 4: Account selection & Publish
  const [selectedAccountId, setSelectedAccountId] = useState<string>("");
  const [allowAccountMismatch, setAllowAccountMismatch] = useState<boolean>(false);

  const [loadingStep, setLoadingStep] = useState<string | null>(null);
  const [statusBanner, setStatusBanner] = useState<{ type: "info" | "success" | "error"; text: string } | null>(null);

  const loadMetadata = async () => {
    try {
      const [b, p, a] = await Promise.all([fetchBrands(), fetchPersonas(), fetchAccounts("ACTIVE")]);
      setBrands(b);
      setPersonas(p);
      setAccounts(a);
      if (b.length > 0) setBrandId(b[0].brand_id);
      if (p.length > 0) setPersonaKey(p[0].persona_key);
      if (a.length > 0) setSelectedAccountId((prev) => prev || a[0].id);
    } catch (err) {
      setStatusBanner({ type: "error", text: `初始化配置失败：${err instanceof Error ? err.message : String(err)}` });
    }
  };

  useEffect(() => {
    void loadMetadata();
  }, []);

  const handleStep1BuildPlan = async () => {
    if (!topic.trim()) {
      setStatusBanner({ type: "error", text: "请先输入帖子主题！" });
      return;
    }
    setLoadingStep("plan");
    setStatusBanner(null);
    setExecResult(null);
    try {
      const res = await createGenerationPlan({
        brand_id: brandId,
        persona_key: personaKey,
        genre,
        topic: topic.trim(),
        want_pr: wantPr && genre !== "ask",
        fit_point: wantPr && genre !== "ask" ? fitPoint.trim() || null : null,
      });
      setPlan(res);
      setAllowAccountMismatch(false);
      if (res.account_id && accounts.some((a) => a.id === res.account_id)) {
        setSelectedAccountId(res.account_id);
      }
      setStatusBanner({
        type: "success",
        text: `Step 1 完成：已检索并组装骨架 ${res.skeleton_case_id}（共 ${res.elements.length} 个元素），请检查组装计划后点击「下一步：生成文案与门禁」。`,
      });
    } catch (err) {
      setStatusBanner({ type: "error", text: `组装计划失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoadingStep(null);
    }
  };

  const handleGenerate3Variants = async () => {
    if (!topic.trim()) {
      setStatusBanner({ type: "error", text: "请先输入帖子主题！" });
      return;
    }
    setLoadingStep("variants");
    setStatusBanner(null);
    try {
      const res = await generateVariants({
        brand_id: brandId,
        persona_key: personaKey,
        genre,
        topic: topic.trim(),
        want_pr: wantPr && genre !== "ask",
        fit_point: wantPr && genre !== "ask" ? fitPoint.trim() || null : null,
        variant_count: 3,
      });
      setVariants(res.variants);
      if (res.variants.length > 0) {
        const first = res.variants[0];
        setPlan(first.plan);
        setExecResult(first.result);
        if (first.plan.account_id && accounts.some((a) => a.id === first.plan.account_id)) {
          setSelectedAccountId(first.plan.account_id);
        }
      }
      setStatusBanner({
        type: "success",
        text: `已按 GEN-5 生成 ${res.variant_count} 个不同变体并全部过 QC 门禁，可在下方对比并选定任意变体发布！`,
      });
    } catch (err) {
      setStatusBanner({ type: "error", text: `多变体生成失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoadingStep(null);
    }
  };

  const handleStep2ExecuteGeneration = async () => {
    if (!plan) return;
    setLoadingStep("execute");
    setStatusBanner(null);
    try {
      const res = await executeGenerationPlan(plan);
      setExecResult(res);
      if (res.gate_report.passed) {
        setStatusBanner({
          type: "success",
          text: `Step 2 完成：文案已生成且通过 L1–L4 四层门禁（AI 味得分 ${res.gate_report.ai_flavor_score.toFixed(2)}）。可在下方选择账号直接发布，或进入三栏审核台细审。`,
        });
      } else {
        setStatusBanner({
          type: "error",
          text: `门禁阻断（${res.gate_report.blocked_layer} 层未通过），请查看下方门禁明细或重新生成。`,
        });
      }
    } catch (err) {
      setStatusBanner({ type: "error", text: `文案生成失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoadingStep(null);
    }
  };

  const handleApproveAndPublish = async () => {
    if (!execResult?.candidate) return;
    setLoadingStep("publish");
    setStatusBanner(null);
    try {
      const approved = await approveCandidate(execResult.candidate.id, {
        product_check_confirmed: true,
        schedule_publish: true,
        account_id: selectedAccountId || undefined,
        allow_account_mismatch: allowAccountMismatch,
      });
      if (!approved.publish_task) {
        throw new Error("未创建发布任务");
      }
      const pub = await executePublishTask(approved.publish_task.id);
      if (pub.status === "PUBLISHED") {
        setStatusBanner({
          type: "success",
          text: `发布成功！Threads Post ID: ${pub.threads_post_id}（账号 ID: ${selectedAccountId}）`,
        });
      } else {
        setStatusBanner({
          type: "error",
          text: `发布未成功（状态: ${pub.status}）：${pub.error_message ?? "请检查该账号 Token 权限"}`,
        });
      }
    } catch (err) {
      setStatusBanner({ type: "error", text: `发布失败：${err instanceof Error ? err.message : String(err)}` });
    } finally {
      setLoadingStep(null);
    }
  };

  const currentStep = execResult ? 3 : plan ? 2 : 1;
  const boundAccountId = plan?.account_id ?? null;
  const hasAccountMismatch = Boolean(boundAccountId && selectedAccountId && boundAccountId !== selectedAccountId);

  return (
    <main className="mx-auto max-w-[1400px] space-y-6 p-6">
      {/* Header + Progress Stepper */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-lg font-bold text-slate-900">选题与组装配置工作台（核心业务流向导）</h1>
          <p className="mt-0.5 text-xs text-slate-500">
            完整串联：1. 输入选题与配置 → 2. 元素检索与组装计划 (CL-20 / GEN-11) → 3. DeepSeek 生成 + L1–L4 四层门禁 → 4. 选号发布
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs font-semibold">
          <span className={`rounded-full px-3 py-1 ${currentStep >= 1 ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-500"}`}>
            1. 选题配置
          </span>
          <span className="text-slate-300">→</span>
          <span className={`rounded-full px-3 py-1 ${currentStep >= 2 ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-500"}`}>
            2. 组装计划
          </span>
          <span className="text-slate-300">→</span>
          <span className={`rounded-full px-3 py-1 ${currentStep >= 3 ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-500"}`}>
            3. 生成与门禁 & 发布
          </span>
        </div>
      </div>

      {statusBanner && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs font-medium ${
            statusBanner.type === "success"
              ? "border-emerald-200 bg-emerald-50 text-emerald-900"
              : statusBanner.type === "error"
                ? "border-rose-200 bg-rose-50 text-rose-900"
                : "border-slate-200 bg-slate-100 text-slate-800"
          }`}
        >
          {statusBanner.text}
        </div>
      )}

      {/* STEP 1: Topic & Config */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="mb-4 text-sm font-bold text-slate-900">Step 1 · 输入帖子主题与生成参数</h2>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          <div className="md:col-span-2 lg:col-span-3">
            <label className="mb-1.5 block text-xs font-semibold text-slate-700">帖子主题（Topic）*</label>
            <input
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="例如：今天是个好天气 / 第一次见面对方直接定好餐厅..."
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-slate-700">品牌真值 (Brand)</label>
            <select
              value={brandId}
              onChange={(e) => setBrandId(e.target.value)}
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
            >
              {brands.map((b) => (
                <option key={b.brand_id} value={b.brand_id}>
                  {b.name} ({b.brand_id} / {b.market})
                </option>
              ))}
            </select>
          </div>

          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <label className="block text-xs font-semibold text-slate-700">写作人设 (Persona)</label>
              <Link href="/accounts" className="text-[11px] font-semibold text-indigo-600 hover:underline">
                管理 / 新增人设 →
              </Link>
            </div>
            <select
              value={personaKey}
              onChange={(e) => setPersonaKey(e.target.value)}
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
            >
              {personas.map((p) => (
                <option key={p.persona_key} value={p.persona_key}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-slate-700">首期题材 (Genre)</label>
            <select
              value={genre}
              onChange={(e) => setGenre(e.target.value as typeof genre)}
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
            >
              <option value="short-story">short-story · 短故事（纯文字）</option>
              <option value="chat-log">chat-log · 短文 + 聊天截图</option>
              <option value="profile-card">profile-card · 资料卡截图</option>
              <option value="ask">ask · 互动提问（不植入）</option>
            </select>
          </div>

          <div className="flex items-center gap-3 md:col-span-2 lg:col-span-3">
            <label className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-slate-700">
              <input
                type="checkbox"
                checked={wantPr}
                onChange={(e) => setWantPr(e.target.checked)}
                disabled={genre === "ask"}
              />
              尝试品牌 PR 植入（受本周库存配比 GEN-11 与自然度降级 GEN-9 约束）
            </label>
            {wantPr && genre !== "ask" && (
              <input
                value={fitPoint}
                onChange={(e) => setFitPoint(e.target.value)}
                placeholder="输入具体契合点，如 muay thai / vinyl collecting"
                className="w-72 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
            )}
          </div>
        </div>

        <div className="mt-5 flex flex-wrap items-center justify-end gap-2">
          <button
            onClick={() => void handleGenerate3Variants()}
            disabled={loadingStep !== null}
            className="rounded-xl border border-indigo-600 bg-indigo-50 px-4 py-2.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
          >
            {loadingStep === "variants" ? "正在生成 3 个变体..." : "⚡ 一次生成 3 个变体对比 (GEN-5)"}
          </button>
          <button
            onClick={() => void handleStep1BuildPlan()}
            disabled={loadingStep !== null}
            className="rounded-xl bg-indigo-600 px-5 py-2.5 text-xs font-semibold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
          >
            {loadingStep === "plan" ? "正在检索案例库..." : "下一步：检索案例与生成组装计划 →"}
          </button>
        </div>
      </section>

      {variants.length > 0 && (
        <section className="rounded-2xl border border-indigo-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-bold text-slate-900">多变体对比（PRD-v5.1 GEN-5 · 点击选定）</h2>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {variants.map((v) => {
              const isSelected = execResult?.candidate?.id === v.result.candidate?.id;
              return (
                <div
                  key={v.variant_index}
                  className={`flex flex-col justify-between rounded-xl border p-4 text-xs ${
                    isSelected ? "border-indigo-500 bg-indigo-50/40" : "border-slate-200 bg-slate-50/60"
                  }`}
                >
                  <div>
                    <div className="mb-2 flex items-center justify-between">
                      <span className="font-bold text-slate-900">变体 #{v.variant_index}</span>
                      <span className="font-mono text-[11px] text-slate-500">
                        {v.plan.skeleton_case_id} · AI味 {v.result.gate_report.ai_flavor_score_100 ?? 0}/100
                      </span>
                    </div>
                    <p className="line-clamp-6 whitespace-pre-wrap text-slate-700">{v.result.draft.body}</p>
                  </div>
                  <button
                    onClick={() => {
                      setPlan(v.plan);
                      setExecResult(v.result);
                      setAllowAccountMismatch(false);
                    }}
                    className={`mt-3 w-full rounded-lg py-1.5 font-semibold ${
                      isSelected ? "bg-indigo-600 text-white" : "border border-slate-300 bg-white text-slate-700"
                    }`}
                  >
                    {isSelected ? "已选定" : "选定此变体"}
                  </button>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* STEP 2: GenerationPlan Preview */}
      {plan && (
        <section className="rounded-2xl border border-indigo-200 bg-white p-6 shadow-sm">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-bold text-slate-900">Step 2 · 检索与组装计划 (GenerationPlan)</h2>
            <div className="flex flex-wrap gap-2 text-xs">
              <span className="rounded-full bg-slate-900 px-2.5 py-0.5 font-mono text-white">
                骨架：{plan.skeleton_case_id} ({plan.skeleton_usage_scope}/{plan.skeleton_valence})
              </span>
              <span
                className={`rounded-full px-2.5 py-0.5 font-semibold ${
                  plan.post_type === "PR贴" ? "bg-purple-100 text-purple-800" : "bg-slate-100 text-slate-700"
                }`}
              >
                {plan.post_type} · 载体：{plan.embed_carrier}
              </span>
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-indigo-700">
                本周 PR 额度：{plan.weekly_pr_used} / {plan.weekly_pr_cap}
              </span>
            </div>
          </div>

          {plan.downgrade_reason && (
            <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
              自动降级说明：{plan.downgrade_reason}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div>
              <h3 className="mb-2 text-xs font-bold text-slate-700">选中的拆解元素（{plan.elements.length} 个）</h3>
              <div className="space-y-2">
                {plan.elements.map((el) => (
                  <div key={el.element_id} className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-bold text-indigo-700">{el.element_id}</span>
                      <span className="rounded bg-white px-2 py-0.5 text-[11px] font-medium text-slate-600">
                        {el.slot} · {el.role} · 权重 {el.weight}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-700">{el.mechanism}</p>
                    <p className="mt-1 font-mono text-[11px] text-slate-500">模板：{el.pattern}</p>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h3 className="mb-2 text-xs font-bold text-slate-700">
                自动注入的继承约束（{plan.inherited_constraints.length} 条）
              </h3>
              <ul className="space-y-1.5 rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs text-slate-700">
                {plan.inherited_constraints.map((c, idx) => (
                  <li key={idx}>• {c}</li>
                ))}
              </ul>
            </div>
          </div>

          <div className="mt-5 flex items-center justify-between">
            <button
              onClick={() => void handleStep1BuildPlan()}
              disabled={loadingStep !== null}
              className="rounded-xl border border-slate-300 px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              换一组元素重新组装
            </button>
            <button
              onClick={() => void handleStep2ExecuteGeneration()}
              disabled={loadingStep !== null}
              className="rounded-xl bg-emerald-600 px-5 py-2.5 text-xs font-semibold text-white shadow-sm hover:bg-emerald-700 disabled:opacity-50"
            >
              {loadingStep === "execute" ? "DeepSeek 生成与 L1–L4 门禁检查中..." : "下一步：生成文案并过 L1–L4 门禁 →"}
            </button>
          </div>
        </section>
      )}

      {/* STEP 3 & 4: Draft + Four-Layer Quality Gate + Account Selection & Publish */}
      {execResult && (
        <section className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* Generated Draft Preview */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-7">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-900">Step 3 · 生成成稿预览</h2>
              <span className="font-mono text-xs text-slate-500">
                {execResult.draft.body.length} / 500 字符 · AI 味 {execResult.gate_report.ai_flavor_score.toFixed(2)}
              </span>
            </div>
            <div className="whitespace-pre-wrap rounded-xl border border-slate-100 bg-slate-50 p-4 text-[15px] leading-relaxed text-slate-900">
              {execResult.draft.body}
            </div>

            {execResult.rendered_asset_url && (
              <div className="mt-4 overflow-hidden rounded-xl border border-slate-200">
                <div className="bg-slate-100 px-3 py-1.5 text-[11px] font-medium text-slate-600">
                  确定性渲染资产预览
                </div>
                {execResult.rendered_asset_url.endsWith(".png") ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={`${API_BASE}${execResult.rendered_asset_url}`}
                    alt="Rendered asset"
                    className="w-full object-contain"
                  />
                ) : (
                  <iframe
                    src={`${API_BASE}${execResult.rendered_asset_url}`}
                    title="Rendered asset"
                    className="h-[380px] w-full bg-white"
                  />
                )}
              </div>
            )}

            {/* Step 4: Account Selector & Publish */}
            {execResult.gate_report.passed && execResult.candidate && (
              <div className="mt-6 rounded-xl border border-emerald-200 bg-emerald-50/50 p-4">
                <div className="mb-3 flex items-center justify-between">
                  <h3 className="text-xs font-bold text-emerald-900">Step 4 · 选择发布账号并发布（仅显示 ACTIVE 账号）</h3>
                  <Link href="/accounts" className="text-xs font-semibold text-indigo-700 hover:underline">
                    管理 / 新增 Threads 账号 →
                  </Link>
                </div>

                {hasAccountMismatch && (
                  <label className="mb-3 flex cursor-pointer items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-950">
                    <input
                      type="checkbox"
                      className="mt-0.5"
                      checked={allowAccountMismatch}
                      onChange={(e) => setAllowAccountMismatch(e.target.checked)}
                    />
                    <span>
                      <strong>人设与账号不一致警示：</strong>当前文案按人设「{plan?.persona_key}」生成，所选发布账号与该人设默认绑定账号不一致，请勾选确认跨账号发布。
                    </span>
                  </label>
                )}

                <div className="flex flex-wrap items-center gap-3">
                  <select
                    value={selectedAccountId}
                    onChange={(e) => {
                      setSelectedAccountId(e.target.value);
                      setAllowAccountMismatch(false);
                    }}
                    className="min-w-[260px] flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium"
                  >
                    {accounts.map((acc) => (
                      <option key={acc.id} value={acc.id}>
                        {acc.handle} · {acc.display_name} ({acc.status})
                      </option>
                    ))}
                  </select>
                  <button
                    onClick={() => void handleApproveAndPublish()}
                    disabled={loadingStep !== null || !selectedAccountId || (hasAccountMismatch && !allowAccountMismatch)}
                    className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                  >
                    {loadingStep === "publish" ? "正在发布到 Threads..." : "直接通过并立即发布"}
                  </button>
                  <Link
                    href="/"
                    className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    去三栏审核台细审 →
                  </Link>
                </div>
              </div>
            )}
          </div>

          {/* Four-Layer Quality Gate Pipeline Report */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-5">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-900">四层质量门禁流水线 (L1–L4)</h2>
              <span
                className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                  execResult.gate_report.passed ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"
                }`}
              >
                {execResult.gate_report.passed ? "全部通过" : `阻断于 ${execResult.gate_report.blocked_layer}`}
              </span>
            </div>
            <div className="space-y-2">
              {execResult.gate_report.checks.map((chk, idx) => (
                <div
                  key={idx}
                  className={`rounded-lg border px-3 py-2 text-xs ${
                    chk.passed ? "border-slate-100 bg-slate-50" : "border-rose-200 bg-rose-50"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-bold text-slate-800">
                      [{chk.layer}] {chk.rule_id}
                    </span>
                    <span className={chk.passed ? "font-semibold text-emerald-600" : "font-semibold text-rose-600"}>
                      {chk.passed ? "✓ PASS" : "✕ BLOCKED"}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-600">{chk.message}</p>
                </div>
              ))}
            </div>
          </div>
        </section>
      )}
    </main>
  );
}
