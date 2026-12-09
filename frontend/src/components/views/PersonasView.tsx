"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import { toast } from "sonner";
import {
  Ban,
  BookOpen,
  Edit3,
  MessageCircle,
  PenSquare,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  UserCheck,
  Users,
  X,
} from "lucide-react";

import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { PersonaLifeBibleDrawer } from "@/components/biz/PersonaLifeBibleDrawer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  AccountItem,
  createPersona,
  deletePersona,
  fetchAccounts,
  fetchPersonas,
  PersonaItem,
  updatePersona,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { GENRE_LABELS } from "@/lib/dictionaries/terms";
import { useLocale } from "@/lib/i18n/locale";

const ALL_GENRES = ["short-story", "chat-log", "profile-card", "ask"] as const;

const CASING_LABELS: Record<string, string> = {
  all_lowercase: "全小写随性口语",
  sentence_case: "自然句首大写",
  title_case: "标题式大写",
};

const AVATAR_TONES = [
  "bg-indigo-100 text-indigo-700",
  "bg-emerald-100 text-emerald-700",
  "bg-purple-100 text-purple-700",
  "bg-amber-100 text-amber-800",
  "bg-sky-100 text-sky-700",
  "bg-rose-100 text-rose-700",
];

function formatPrRatioHint(ratio: number): string {
  const pct = Math.max(0, Math.min(100, Math.round(ratio * 100)));
  if (pct === 0) return "0%（纯日常号）";
  if (pct === 100) return "100%（不限 PR）";
  const cycle = Math.max(1, Math.round(100 / pct));
  const daily = Math.max(0, cycle - 1);
  return `${pct}%（约 ${daily} 日常 + 1 PR）`;
}

function generateVoicePreview(persona: PersonaItem, variantIdx: number): string {
  const style = (persona.writing_style || {}) as Record<string, unknown>;
  const casing = String(style.casing || "sentence_case");
  const traits = (persona.personality_traits || []).slice(0, 2).join(" / ");
  const samples = [
    `Just sat at a coffee shop for two hours people-watching and honestly everyone on dating apps is just tired of small talk.`,
    `Me: I should go to bed at 11 tonight. Also me at 1:40am reorganizing my entire playlist by emotional damage.`,
    `Unpopular opinion: the best first dates feel like running errands with someone you've already known for three years.`,
  ];
  let line = samples[variantIdx % samples.length];
  if (casing === "all_lowercase") {
    line = line.toLowerCase().replace(/\.$/, "");
  }
  if (traits && variantIdx % 3 === 1 && casing === "all_lowercase") {
    line = `${line} idk maybe that's just me`;
  }
  return line;
}

export default function PersonasView() {
  const queryClient = useQueryClient();
  const { t } = useLocale();
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<PersonaItem | null>(null);
  const [lifeBiblePersona, setLifeBiblePersona] = useState<PersonaItem | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<PersonaItem | null>(null);
  const [saving, setSaving] = useState(false);
  const [previewSampleIdx, setPreviewSampleIdx] = useState<Record<string, number>>({});

  // Form fields
  const [pKey, setPKey] = useState("");
  const [pName, setPName] = useState("");
  const [pBackstory, setPBackstory] = useState("");
  const [pCasing, setPCasing] = useState<"sentence_case" | "all_lowercase">("sentence_case");
  const [pTraits, setPTraits] = useState("observant, dry_humor, grounded");
  const [pAvoid, setPAvoid] = useState("politics, explicit_sexual_topics");
  const [pPrPct, setPPrPct] = useState("20");
  const [pAccountId, setPAccountId] = useState("");
  const [pGenres, setPGenres] = useState<string[]>([...ALL_GENRES]);

  const { data: accounts = [] } = useQuery({
    queryKey: ["accounts"],
    queryFn: () => fetchAccounts(),
    staleTime: 60_000,
  });

  const {
    data: personas = [],
    isLoading,
    isFetching,
    refetch,
  } = useQuery({
    queryKey: ["personas"],
    queryFn: async () => {
      try {
        return await fetchPersonas();
      } catch (err) {
        toast.error(`加载人设失败：${errorMessage(err)}`);
        throw err;
      }
    },
    staleTime: 30_000,
  });

  const accountMap = useMemo(() => {
    const m: Record<string, AccountItem> = {};
    for (const a of accounts) m[a.id] = a;
    return m;
  }, [accounts]);

  const openCreateModal = () => {
    setEditing(null);
    setPKey("");
    setPName("");
    setPBackstory("");
    setPCasing("sentence_case");
    setPTraits("observant, dry_humor, grounded");
    setPAvoid("politics, explicit_sexual_topics");
    setPPrPct("20");
    setPAccountId(accounts[0]?.id || "");
    setPGenres([...ALL_GENRES]);
    setModalOpen(true);
  };

  const openEditModal = (p: PersonaItem) => {
    setEditing(p);
    setPKey(p.persona_key);
    setPName(p.name);
    setPBackstory(p.backstory || "");
    const style = (p.writing_style || {}) as Record<string, unknown>;
    setPCasing(style.casing === "all_lowercase" ? "all_lowercase" : "sentence_case");
    setPTraits((p.personality_traits || []).join(", "));
    setPAvoid((p.must_avoid_topics || []).join(", "));
    setPPrPct(String(Math.round((p.pr_ratio_cap ?? 0.2) * 100)));
    setPAccountId(p.account_id || "");
    setPGenres(p.allowed_genres?.length ? [...p.allowed_genres] : [...ALL_GENRES]);
    setModalOpen(true);
  };

  const splitComma = (s: string) =>
    s
      .split(/[,，]/)
      .map((x) => x.trim())
      .filter(Boolean);

  const toggleGenre = (g: string) => {
    setPGenres((prev) => (prev.includes(g) ? prev.filter((x) => x !== g) : [...prev, g]));
  };

  const handleSave = async () => {
    if (!pName.trim()) {
      toast.error("请填写人设名称");
      return;
    }
    const pctNum = Math.max(0, Math.min(100, Number(pPrPct) || 20));
    const prRatio = Math.round(pctNum) / 100;

    setSaving(true);
    try {
      if (editing) {
        await updatePersona(editing.id, {
          display_name: pName.trim(),
          backstory: pBackstory.trim(),
          personality_traits: splitComma(pTraits),
          must_avoid: splitComma(pAvoid),
          allowed_genres: pGenres.length ? pGenres : [...ALL_GENRES],
          account_id: pAccountId || null,
          pr_ratio_cap: prRatio,
        });
        toast.success(`已更新人设「${pName.trim()}」`);
      } else {
        if (!pKey.trim()) {
          toast.error("请填写唯一人设标识（如 persona_maya）");
          setSaving(false);
          return;
        }
        await createPersona({
          persona_id: pKey.trim(),
          display_name: pName.trim(),
          backstory: pBackstory.trim(),
          personality_traits: splitComma(pTraits),
          writing_style: { casing: pCasing },
          must_avoid: splitComma(pAvoid),
          allowed_genres: pGenres.length ? pGenres : [...ALL_GENRES],
          account_id: pAccountId || null,
          pr_ratio_cap: prRatio,
        });
        toast.success(`已创建人设「${pName.trim()}」`);
      }
      setModalOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["personas"] });
    } catch (err) {
      toast.error(`保存人设失败：${errorMessage(err)}`);
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!confirmDelete) return;
    setSaving(true);
    try {
      await deletePersona(confirmDelete.id);
      setConfirmDelete(null);
      await queryClient.invalidateQueries({ queryKey: ["personas"] });
      toast.success(`已删除人设「${confirmDelete.name}」`);
    } catch (err) {
      toast.error(`删除失败：${errorMessage(err)}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <Users className="h-5 w-5 text-primary" aria-hidden="true" />
            {t("写作人设库", "Writing Personas")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "为每个运营账号定制稳定的性格标签、口语习惯、禁忌话题与 PR 占比上限，支持一键试听口吻",
              "Configure personality traits, casing style, taboo topics, and PR ratio caps per account with instant voice previews",
            )}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => void refetch()} disabled={isFetching}>
            <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
            {t("刷新", "Refresh")}
          </Button>
          <Button size="sm" onClick={openCreateModal}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {t("新建人设", "New Persona")}
          </Button>
        </div>
      </div>

      {/* Card Wall */}
      {isLoading ? (
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
          {[1, 2, 3].map((n) => (
            <div key={n} className="h-72 animate-pulse rounded-lg border border-border bg-white" />
          ))}
        </div>
      ) : personas.length === 0 ? (
        <div className="rounded-lg border border-dashed border-border bg-white p-12 text-center text-sm text-muted-foreground">
          还没有创建任何写作人设。点击右上角「新建人设」开始配置。
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
          {personas.map((p, idx) => {
            const boundAcc = p.account_id ? accountMap[p.account_id] : null;
            const style = (p.writing_style || {}) as Record<string, unknown>;
            const casingRaw = String(style.casing || "sentence_case");
            const casingLabel = CASING_LABELS[casingRaw] ?? casingRaw;
            const prPct = Math.round((p.pr_ratio_cap ?? 0.2) * 100);
            const sampleIdx = previewSampleIdx[p.id];
            const showPreview = sampleIdx !== undefined;

            return (
              <article
                key={p.id}
                className="flex flex-col justify-between rounded-lg border border-border bg-white p-5 shadow-sm transition hover:border-primary/40 hover:shadow"
              >
                <div className="space-y-4">
                  {/* Top identity */}
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <div
                        className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-sm font-bold ${
                          AVATAR_TONES[idx % AVATAR_TONES.length]
                        }`}
                      >
                        {p.name.slice(0, 2).toUpperCase()}
                      </div>
                      <div className="min-w-0">
                        <h2 className="truncate text-base font-bold text-foreground">{p.name}</h2>
                        <p className="truncate font-mono text-xs text-muted-foreground">
                          {p.persona_key} · v{p.version}
                        </p>
                      </div>
                    </div>
                    <Badge tone={p.confirmation_status === "confirmed" ? "success" : "info"}>
                      {p.confirmation_status === "confirmed" ? "已确认" : "草稿"}
                    </Badge>
                  </div>

                  {/* Bound account + Casing */}
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="inline-flex items-center gap-1 rounded-md bg-muted px-2 py-1 font-medium text-foreground">
                      <UserCheck className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                      {boundAcc ? `@${boundAcc.handle.replace(/^@/, "")}` : "未绑定账号"}
                    </span>
                    <span className="rounded-md border border-border px-2 py-1 text-muted-foreground">
                      {casingLabel}
                    </span>
                  </div>

                  {/* Backstory */}
                  {p.backstory && (
                    <p className="line-clamp-3 text-sm leading-relaxed text-slate-600">
                      {p.backstory}
                    </p>
                  )}

                  {/* PR Ratio Bar */}
                  <div className="rounded-md bg-slate-50 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="text-muted-foreground">PR 贴占比上限</span>
                      <span className="font-medium text-foreground">
                        {formatPrRatioHint(p.pr_ratio_cap ?? 0.2)}
                      </span>
                    </div>
                    <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full rounded-full bg-accent-pr"
                        style={{ width: `${Math.min(100, prPct)}%` }}
                      />
                    </div>
                  </div>

                  {/* Traits & Genres */}
                  <div className="space-y-2">
                    {(p.personality_traits || []).length > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {p.personality_traits.map((t) => (
                          <Badge key={t} tone="default">
                            {t}
                          </Badge>
                        ))}
                      </div>
                    )}
                    <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                      <span>适用体裁：</span>
                      {(p.allowed_genres || []).map((g) => (
                        <span
                          key={g}
                          className="rounded border border-border bg-white px-1.5 py-0.5 text-foreground"
                        >
                          {GENRE_LABELS[g] ?? g}
                        </span>
                      ))}
                    </div>
                    {(p.must_avoid_topics || []).length > 0 && (
                      <p className="flex items-center gap-1 text-xs text-rose-700">
                        <Ban className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        <span className="truncate">禁忌：{p.must_avoid_topics.join("、")}</span>
                      </p>
                    )}
                  </div>

                  {/* Voice Preview Box */}
                  {showPreview && (
                    <div className="rounded-md border border-primary/25 bg-primary/5 p-3">
                      <div className="mb-1 flex items-center justify-between text-xs">
                        <span className="flex items-center gap-1 font-semibold text-primary">
                          <MessageCircle className="h-3.5 w-3.5" aria-hidden="true" />
                          语气示例（按当前大小写习惯）
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setPreviewSampleIdx((prev) => ({
                              ...prev,
                              [p.id]: ((prev[p.id] ?? 0) + 1) % 3,
                            }))
                          }
                          className="text-primary hover:underline"
                        >
                          换一句
                        </button>
                      </div>
                      <p className="text-sm leading-relaxed text-foreground">
                        “{generateVoicePreview(p, sampleIdx)}”
                      </p>
                    </div>
                  )}
                </div>

                {/* Card Footer Actions */}
                <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3.5">
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() =>
                      setPreviewSampleIdx((prev) => ({
                        ...prev,
                        [p.id]: prev[p.id] === undefined ? 0 : (prev[p.id] + 1) % 3,
                      }))
                    }
                  >
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                    {showPreview ? "再试写一句" : "试写一句"}
                  </Button>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setLifeBiblePersona(p)}
                      title="配置日常贴生活设定与事实账本"
                    >
                      <BookOpen className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                      生活设定 & 账本
                    </Button>
                    <Button variant="outline" size="sm" asChild>
                      <Link href="/studio">
                        <PenSquare className="h-3.5 w-3.5" aria-hidden="true" />
                        去创作
                      </Link>
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => openEditModal(p)}>
                      <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                      编辑
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`删除人设 ${p.name}`}
                      onClick={() => setConfirmDelete(p)}
                      className="text-rose-600 hover:bg-rose-50 hover:text-rose-700"
                    >
                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                    </Button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Create / Edit Persona Dialog */}
      <Dialog.Root open={modalOpen} onOpenChange={setModalOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-[92vw] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-lg border border-border bg-white p-6 shadow-xl focus:outline-none">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <Dialog.Title className="text-base font-bold text-foreground">
                {editing ? `编辑人设：${editing.name}` : "新建写作人设"}
              </Dialog.Title>
              <Dialog.Close asChild>
                <button type="button" aria-label="关闭弹窗" className="rounded p-1 text-muted-foreground hover:bg-muted">
                  <X className="h-4 w-4" />
                </button>
              </Dialog.Close>
            </div>

            <div className="mt-4 space-y-3.5 text-sm">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-foreground">人设名称 *</label>
                  <input
                    value={pName}
                    onChange={(e) => setPName(e.target.value)}
                    placeholder="如：Maya · 纽约插画师"
                    className="h-9 w-full rounded-md border border-border px-3 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-foreground">唯一标识 *</label>
                  <input
                    value={pKey}
                    disabled={Boolean(editing)}
                    onChange={(e) => setPKey(e.target.value)}
                    placeholder="如：persona_maya"
                    className="h-9 w-full rounded-md border border-border px-3 font-mono text-xs disabled:bg-muted"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-foreground">绑定 Threads 账号</label>
                  <select
                    value={pAccountId}
                    onChange={(e) => setPAccountId(e.target.value)}
                    className="h-9 w-full rounded-md border border-border bg-white px-3 text-xs"
                  >
                    <option value="">暂不绑定</option>
                    {accounts.map((a) => (
                      <option key={a.id} value={a.id}>
                        @{a.handle.replace(/^@/, "")} ({a.display_name})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-foreground">
                    PR 贴占比上限（%）
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={100}
                    value={pPrPct}
                    onChange={(e) => setPPrPct(e.target.value)}
                    className="h-9 w-full rounded-md border border-border px-3 font-mono text-sm"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-semibold text-foreground">背景故事与人设设定</label>
                <textarea
                  rows={3}
                  value={pBackstory}
                  onChange={(e) => setPBackstory(e.target.value)}
                  placeholder="职业、城市、日常习惯与说话视角…"
                  className="w-full rounded-md border border-border p-3 text-sm"
                />
              </div>

              {!editing && (
                <div>
                  <label className="mb-1 block text-xs font-semibold text-foreground">英文大小写习惯</label>
                  <select
                    value={pCasing}
                    onChange={(e) => setPCasing(e.target.value as "sentence_case" | "all_lowercase")}
                    className="h-9 w-full rounded-md border border-border bg-white px-3 text-xs"
                  >
                    <option value="sentence_case">自然句首大写（适合理性/叙事人设）</option>
                    <option value="all_lowercase">全小写随性口语（适合 Gen-Z 轻松口吻）</option>
                  </select>
                </div>
              )}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-foreground">性格标签（逗号分隔）</label>
                  <input
                    value={pTraits}
                    onChange={(e) => setPTraits(e.target.value)}
                    className="h-9 w-full rounded-md border border-border px-3 text-xs"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-foreground">禁忌话题（逗号分隔）</label>
                  <input
                    value={pAvoid}
                    onChange={(e) => setPAvoid(e.target.value)}
                    className="h-9 w-full rounded-md border border-border px-3 text-xs"
                  />
                </div>
              </div>

              <div>
                <span className="mb-1.5 block text-xs font-semibold text-foreground">允许创作的体裁</span>
                <div className="flex flex-wrap gap-2">
                  {ALL_GENRES.map((g) => {
                    const checked = pGenres.includes(g);
                    return (
                      <button
                        key={g}
                        type="button"
                        onClick={() => toggleGenre(g)}
                        className={`rounded-md border px-2.5 py-1 text-xs font-medium transition ${
                          checked
                            ? "border-primary bg-primary/10 text-primary"
                            : "border-border bg-white text-muted-foreground hover:bg-muted"
                        }`}
                      >
                        {GENRE_LABELS[g] ?? g}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            <div className="mt-5 flex justify-end gap-2 border-t border-border pt-4">
              <Button variant="outline" size="sm" onClick={() => setModalOpen(false)}>
                取消
              </Button>
              <Button size="sm" onClick={() => void handleSave()} disabled={saving}>
                {saving ? "保存中…" : editing ? "保存修改" : "确认创建"}
              </Button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      <ConfirmDialog
        open={Boolean(confirmDelete)}
        onOpenChange={(open) => {
          if (!open) setConfirmDelete(null);
        }}
        title={`确认删除人设「${confirmDelete?.name ?? ""}」？`}
        description="删除后无法恢复，相关账号需重新绑定其他写作人设。"
        confirmLabel="确认删除"
        tone="danger"
        onConfirm={() => void handleConfirmDelete()}
      />

      <PersonaLifeBibleDrawer
        persona={lifeBiblePersona}
        open={Boolean(lifeBiblePersona)}
        onOpenChange={(open) => {
          if (!open) setLifeBiblePersona(null);
        }}
      />
    </main>
  );
}
