"use client";

import * as React from "react";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import { toast } from "sonner";
import {
  BookOpen,
  Lock,
  Plus,
  Sparkles,
  Trash2,
  Unlock,
  Wand2,
  X,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  createPersonaFact,
  draftPersonaLifeBible,
  fetchPersonaFacts,
  fetchPersonaLifeBible,
  PersonaFactItem,
  PersonaItem,
  PersonaLifeBible,
  retractPersonaFact,
  updatePersonaFact,
  updatePersonaLifeBible,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";

interface Props {
  persona: PersonaItem | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const DURABILITY_LABELS: Record<string, string> = {
  permanent: "永久硬设定",
  long_term: "长期设定",
  temporary: "短期状态",
  one_off: "单次事件",
};

const CATEGORY_LABELS: Record<string, string> = {
  city: "城市",
  job: "职业",
  pet: "宠物",
  living: "居住",
  relationship: "感情状态",
  hobby: "爱好",
  drink: "饮食偏好",
  event: "生活事件",
  boundary: "人设边界",
};

function joinList(arr: unknown): string {
  return Array.isArray(arr) ? arr.map(String).filter(Boolean).join(", ") : "";
}

function splitList(text: string): string[] {
  return text
    .split(/[,，\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export function PersonaLifeBibleDrawer({ persona, open, onOpenChange }: Props) {
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<"bible" | "facts">("bible");
  const [savingBible, setSavingBible] = useState(false);
  const [drafting, setDrafting] = useState(false);

  // Editable Life Bible fields
  const [city, setCity] = useState("");
  const [neighborhood, setNeighborhood] = useState("");
  const [job, setJob] = useState("");
  const [workSchedule, setWorkSchedule] = useState("");
  const [livingSituation, setLivingSituation] = useState("");
  const [pets, setPets] = useState("");
  const [relationshipStatus, setRelationshipStatus] = useState("");
  const [hobbies, setHobbies] = useState("");
  const [drinks, setDrinks] = useState("");
  const [pillarsText, setPillarsText] = useState("");
  const [petPhrases, setPetPhrases] = useState("");
  const [bannedPhrases, setBannedPhrases] = useState("");
  const [hardBoundaries, setHardBoundaries] = useState("");
  const [casing, setCasing] = useState("sentence_case");
  const [emojiLevel, setEmojiLevel] = useState("light");
  const [rawBible, setRawBible] = useState<PersonaLifeBible>({});

  // New fact form
  const [newFactCat, setNewFactCat] = useState("event");
  const [newFactStatement, setNewFactStatement] = useState("");
  const [newFactDurability, setNewFactDurability] = useState<"permanent" | "long_term" | "temporary" | "one_off">(
    "long_term",
  );
  const [newFactLocked, setNewFactLocked] = useState(true);
  const [addingFact, setAddingFact] = useState(false);

  const hydrateForm = React.useCallback((lb: PersonaLifeBible) => {
    setRawBible(lb || {});
    // Support both native list-of-dicts canon and object canon
    const canonMap: Record<string, string> = {};
    if (Array.isArray(lb?.canon)) {
      for (const item of lb.canon) {
        if (item && typeof item === "object" && item.key) {
          canonMap[String(item.key)] = String(item.value || "");
        }
      }
    } else if (lb?.canon && typeof lb.canon === "object") {
      for (const [k, v] of Object.entries(lb.canon)) {
        canonMap[k] = Array.isArray(v) ? v.map(String).join(", ") : String(v || "");
      }
    }
    setCity(canonMap.city || "");
    setNeighborhood(canonMap.neighborhood || "");
    setJob(canonMap.job || "");
    setWorkSchedule(canonMap.work_schedule || lb?.routine?.weekday || "");
    setLivingSituation(canonMap.living_situation || lb?.routine?.weekend || "");
    setPets(canonMap.pet || canonMap.pets || "");
    setRelationshipStatus(canonMap.relationship_status || "");
    setHobbies(canonMap.hobbies || "");
    setDrinks(canonMap.diet_or_drinks || "");

    const pillars = Array.isArray(lb?.pillars) ? lb.pillars : [];
    setPillarsText(
      pillars
        .map((p) => {
          const w = p.weight !== undefined ? ` | ${p.weight}` : "";
          return `${p.label || p.key || ""}${w}`;
        })
        .filter(Boolean)
        .join("\n"),
    );

    const voice = lb?.voice || {};
    setCasing(String(voice.casing || "all_lowercase"));
    setEmojiLevel("light");
    const sigs = Array.isArray(voice.signature_phrases)
      ? voice.signature_phrases.map((s) => (typeof s === "string" ? s : s.text)).filter(Boolean)
      : [];
    setPetPhrases(sigs.join(", "));
    setBannedPhrases(joinList(voice.banned_words));
    setHardBoundaries(joinList(lb?.opinions));
  }, []);

  const { isLoading: loadingBible } = useQuery({
    queryKey: ["persona-life-bible", persona?.id],
    enabled: open && Boolean(persona?.id),
    queryFn: async () => {
      if (!persona) return null;
      const res = await fetchPersonaLifeBible(persona.id);
      hydrateForm(res.life_bible || {});
      return res;
    },
  });

  const {
    data: facts = [],
    isLoading: loadingFacts,
    refetch: refetchFacts,
  } = useQuery({
    queryKey: ["persona-facts", persona?.id],
    enabled: open && Boolean(persona?.id),
    queryFn: () => fetchPersonaFacts(persona!.id),
  });

  const handleAutoDraft = async () => {
    if (!persona) return;
    setDrafting(true);
    try {
      const res = await draftPersonaLifeBible(persona.id);
      hydrateForm(res.life_bible || {});
      toast.success("已根据现有人设与历史帖子起草生活设定，确认无误后点击「保存生活设定」");
    } catch (err) {
      toast.error(`起草失败：${errorMessage(err)}`);
    } finally {
      setDrafting(false);
    }
  };

  const handleSaveBible = async () => {
    if (!persona) return;
    setSavingBible(true);
    try {
      const parsedPillars = pillarsText
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean)
        .map((line, idx) => {
          const [labelPart, weightPart] = line.split("|").map((s) => s.trim());
          const weightNum = Number(weightPart);
          return {
            key: `pillar_${idx + 1}`,
            label: labelPart,
            weight: Number.isFinite(weightNum) && weightNum > 0 ? weightNum : 0.25,
          };
        });

      const canonList: Array<{ key: string; category: string; value: string; locked: boolean }> = [];
      const pushCanon = (key: string, category: string, val: string) => {
        if (val.trim()) canonList.push({ key, category, value: val.trim(), locked: true });
      };
      pushCanon("city", "location", city);
      pushCanon("neighborhood", "location", neighborhood);
      pushCanon("job", "work", job);
      pushCanon("pet", "pet", pets);
      pushCanon("relationship_status", "relationship", relationshipStatus);
      pushCanon("hobbies", "hobby", hobbies);
      pushCanon("diet_or_drinks", "preference", drinks);

      const nextBible: PersonaLifeBible = {
        ...rawBible,
        canon: canonList,
        pillars: parsedPillars,
        routine: {
          weekday: workSchedule.trim() || "白天工作/创作，晚上散步或运动",
          weekend: livingSituation.trim() || "逛街喝咖啡、整理房间与朋友小聚",
        },
        opinions: splitList(hardBoundaries),
        voice: {
          ...(rawBible.voice || {}),
          casing,
          signature_phrases: splitList(petPhrases).map((text) => ({ text, max_per_5_posts: 1 })),
          banned_words: splitList(bannedPhrases),
        },
      };

      const res = await updatePersonaLifeBible(persona.id, nextBible, true);
      toast.success(`已保存生活设定（v${res.version}，已同步 ${res.synced_facts} 条锁定核心事实）`);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["personas"] }),
        queryClient.invalidateQueries({ queryKey: ["autopilot-accounts"] }),
        queryClient.invalidateQueries({ queryKey: ["persona-facts", persona.id] }),
      ]);
    } catch (err) {
      toast.error(`保存失败：${errorMessage(err)}`);
    } finally {
      setSavingBible(false);
    }
  };

  const handleAddFact = async () => {
    if (!persona || !newFactStatement.trim()) {
      toast.error("请输入事实描述");
      return;
    }
    setAddingFact(true);
    try {
      await createPersonaFact(persona.id, {
        category: newFactCat,
        statement: newFactStatement.trim(),
        durability: newFactDurability,
        locked: newFactLocked,
      });
      setNewFactStatement("");
      await refetchFacts();
      toast.success("已录入事实账本");
    } catch (err) {
      toast.error(`添加失败：${errorMessage(err)}`);
    } finally {
      setAddingFact(false);
    }
  };

  const handleToggleLock = async (fact: PersonaFactItem) => {
    if (!persona) return;
    try {
      await updatePersonaFact(persona.id, fact.id, { locked: !fact.locked });
      await refetchFacts();
    } catch (err) {
      toast.error(`更新失败：${errorMessage(err)}`);
    }
  };

  const handleRetractFact = async (fact: PersonaFactItem) => {
    if (!persona) return;
    try {
      await retractPersonaFact(persona.id, fact.id);
      await refetchFacts();
      toast.success("已将事实标记为撤回（保留留痕防止前后矛盾）");
    } catch (err) {
      toast.error(`撤回失败：${errorMessage(err)}`);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs" />
        <Dialog.Content className="fixed right-0 top-0 z-50 flex h-full w-full max-w-2xl flex-col border-l border-border bg-card shadow-2xl focus:outline-none">
          {/* Header */}
          <div className="flex items-center justify-between border-b border-border px-6 py-4">
            <div className="min-w-0">
              <Dialog.Title className="flex items-center gap-2 text-base font-bold text-foreground">
                <BookOpen className="h-4 w-4 text-primary" aria-hidden="true" />
                {persona ? `${persona.name} · 生活设定与事实账本` : "生活设定与事实账本"}
              </Dialog.Title>
              <p className="mt-0.5 text-xs text-muted-foreground">
                为「AI 日常贴自动发布」提供稳定生活背景与事实一致性底稿，防止前后矛盾与人设违和
              </p>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="关闭"
                className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>

          {/* Tabs */}
          <div className="flex items-center justify-between border-b border-border bg-muted/30 px-6 py-2">
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setActiveTab("bible")}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                  activeTab === "bible"
                    ? "bg-primary text-primary-foreground shadow-xs"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground"
                }`}
              >
                生活设定 (Life Bible)
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("facts")}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                  activeTab === "facts"
                    ? "bg-primary text-primary-foreground shadow-xs"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground"
                }`}
              >
                事实账本 ({facts.filter((f) => f.status === "active").length})
              </button>
            </div>
            {activeTab === "bible" && (
              <Button variant="outline" size="sm" onClick={() => void handleAutoDraft()} disabled={drafting}>
                <Wand2 className="h-3.5 w-3.5" aria-hidden="true" />
                {drafting ? "起草中…" : "一键智能起草"}
              </Button>
            )}
          </div>

          {/* Body */}
          <div className="flex-1 overflow-y-auto px-6 py-5">
            {activeTab === "bible" ? (
              loadingBible ? (
                <div className="space-y-3">
                  {[1, 2, 3].map((i) => (
                    <div key={i} className="h-16 animate-pulse rounded-md bg-muted" />
                  ))}
                </div>
              ) : (
                <div className="space-y-5 text-sm">
                  <section className="space-y-3">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                      一、不可随意漂移的硬设定 (Canon)
                    </h3>
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div>
                        <label className="mb-1 block text-xs font-semibold">常驻城市 (City)</label>
                        <input
                          value={city}
                          onChange={(e) => setCity(e.target.value)}
                          placeholder="如：New York"
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold">常去街区 (Neighborhood)</label>
                        <input
                          value={neighborhood}
                          onChange={(e) => setNeighborhood(e.target.value)}
                          placeholder="如：Brooklyn / Williamsburg"
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold">职业 (Job)</label>
                        <input
                          value={job}
                          onChange={(e) => setJob(e.target.value)}
                          placeholder="如：freelance illustrator"
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold">作息习惯 (Schedule)</label>
                        <input
                          value={workSchedule}
                          onChange={(e) => setWorkSchedule(e.target.value)}
                          placeholder="如：remote, night owl"
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold">宠物（逗号分隔）</label>
                        <input
                          value={pets}
                          onChange={(e) => setPets(e.target.value)}
                          placeholder="如：orange tabby cat named Miso"
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold">感情状态 / 居住情况</label>
                        <input
                          value={relationshipStatus}
                          onChange={(e) => setRelationshipStatus(e.target.value)}
                          placeholder="如：single, lives with a roommate"
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold">居住补充</label>
                        <input
                          value={livingSituation}
                          onChange={(e) => setLivingSituation(e.target.value)}
                          placeholder="如：tiny studio apartment"
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold">常喝 / 饮食偏好（逗号分隔）</label>
                        <input
                          value={drinks}
                          onChange={(e) => setDrinks(e.target.value)}
                          placeholder="如：iced oat latte, matcha"
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        />
                      </div>
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold">日常兴趣爱好（逗号分隔）</label>
                      <input
                        value={hobbies}
                        onChange={(e) => setHobbies(e.target.value)}
                        placeholder="如：thrift shopping, film photography, late-night cooking"
                        className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                      />
                    </div>
                  </section>

                  <section className="space-y-2 border-t border-border pt-4">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                      二、日常内容支柱 (Content Pillars，每行一条，可用 | 附加视角提示)
                    </h3>
                    <textarea
                      rows={4}
                      value={pillarsText}
                      onChange={(e) => setPillarsText(e.target.value)}
                      placeholder={"咖啡与通勤碎碎念 | iced coffee / subway observations\n工作与创作小吐槽 | client feedback / desk setup\n周末漫游与城市小发现 | thrift finds / farmers market"}
                      className="w-full rounded-md border border-border bg-background p-3 font-mono text-xs"
                    />
                  </section>

                  <section className="space-y-3 border-t border-border pt-4">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                      三、口吻指纹与硬边界 (Voice & Boundaries)
                    </h3>
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div>
                        <label className="mb-1 block text-xs font-semibold">英文大小写习惯</label>
                        <select
                          value={casing}
                          onChange={(e) => setCasing(e.target.value)}
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        >
                          <option value="sentence_case">自然句首大写 (sentence_case)</option>
                          <option value="all_lowercase">全小写随性口语 (all_lowercase)</option>
                        </select>
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold">Emoji 频率</label>
                        <select
                          value={emojiLevel}
                          onChange={(e) => setEmojiLevel(e.target.value)}
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        >
                          <option value="none">不使用 (none)</option>
                          <option value="light">偶尔 1 个 (light)</option>
                          <option value="moderate">适度使用 (moderate)</option>
                        </select>
                      </div>
                    </div>
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div>
                        <label className="mb-1 block text-xs font-semibold">常用口头禅（逗号分隔）</label>
                        <input
                          value={petPhrases}
                          onChange={(e) => setPetPhrases(e.target.value)}
                          placeholder="如：honestly, ngl, lowkey"
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-semibold">禁用词 / 营销腔（逗号分隔）</label>
                        <input
                          value={bannedPhrases}
                          onChange={(e) => setBannedPhrases(e.target.value)}
                          placeholder="如：game changer, life hack, drop a comment"
                          className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                        />
                      </div>
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold">绝不触碰的硬边界（逗号分隔）</label>
                      <input
                        value={hardBoundaries}
                        onChange={(e) => setHardBoundaries(e.target.value)}
                        placeholder="如：politics, medical advice, tragedies, crypto"
                        className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs"
                      />
                    </div>
                  </section>
                </div>
              )
            ) : (
              <div className="space-y-4">
                {/* Add new fact */}
                <div className="rounded-lg border border-border bg-muted/30 p-3.5 space-y-2.5">
                  <div className="text-xs font-semibold text-foreground">手动新增一条人设事实</div>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                    <select
                      value={newFactCat}
                      onChange={(e) => setNewFactCat(e.target.value)}
                      className="h-8 rounded-md border border-border bg-card px-2 text-xs"
                    >
                      {Object.entries(CATEGORY_LABELS).map(([k, v]) => (
                        <option key={k} value={k}>
                          {v}
                        </option>
                      ))}
                    </select>
                    <select
                      value={newFactDurability}
                      onChange={(e) =>
                        setNewFactDurability(e.target.value as "permanent" | "long_term" | "temporary" | "one_off")
                      }
                      className="h-8 rounded-md border border-border bg-card px-2 text-xs"
                    >
                      {Object.entries(DURABILITY_LABELS).map(([k, v]) => (
                        <option key={k} value={k}>
                          {v}
                        </option>
                      ))}
                    </select>
                    <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                      <input
                        type="checkbox"
                        checked={newFactLocked}
                        onChange={(e) => setNewFactLocked(e.target.checked)}
                      />
                      锁定硬设定
                    </label>
                  </div>
                  <div className="flex gap-2">
                    <input
                      value={newFactStatement}
                      onChange={(e) => setNewFactStatement(e.target.value)}
                      placeholder="例：Has an orange cat named Miso / Does not drink alcohol"
                      className="h-9 flex-1 rounded-md border border-border bg-card px-3 text-xs"
                    />
                    <Button size="sm" onClick={() => void handleAddFact()} disabled={addingFact}>
                      <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                      添加
                    </Button>
                  </div>
                </div>

                {/* Facts list */}
                {loadingFacts ? (
                  <div className="h-32 animate-pulse rounded-md bg-muted" />
                ) : facts.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-border p-8 text-center text-xs text-muted-foreground">
                    暂无事实记录。保存「生活设定」后会自动同步锁定核心事实，后续每次发帖也会自动沉淀新事实。
                  </div>
                ) : (
                  <div className="space-y-2">
                    {facts.map((fact) => (
                      <div
                        key={fact.id}
                        className={`flex items-start justify-between gap-3 rounded-lg border p-3 text-xs ${
                          fact.status === "retracted"
                            ? "border-border/60 bg-muted/40 opacity-60"
                            : "border-border bg-card"
                        }`}
                      >
                        <div className="space-y-1 min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge tone={fact.locked ? "info" : "default"}>
                              {CATEGORY_LABELS[fact.category] ?? fact.category}
                            </Badge>
                            <span className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground">
                              {DURABILITY_LABELS[fact.durability] ?? fact.durability}
                            </span>
                            <span className="text-[11px] text-muted-foreground">
                              来源：{fact.source_type === "life_bible" ? "生活设定" : fact.source_type === "published_post" ? "已发帖自动沉淀" : "人工录入"}
                            </span>
                            {fact.status !== "active" && (
                              <Badge tone="muted">{fact.status === "retracted" ? "已撤回" : fact.status}</Badge>
                            )}
                          </div>
                          <p className="text-sm text-foreground">{fact.statement}</p>
                        </div>
                        {fact.status === "active" && (
                          <div className="flex shrink-0 items-center gap-1">
                            <Button
                              variant="ghost"
                              size="icon"
                              title={fact.locked ? "取消锁定" : "锁定为不可违背硬设定"}
                              onClick={() => void handleToggleLock(fact)}
                            >
                              {fact.locked ? (
                                <Lock className="h-3.5 w-3.5 text-primary" />
                              ) : (
                                <Unlock className="h-3.5 w-3.5 text-muted-foreground" />
                              )}
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              title="撤回此事实"
                              onClick={() => void handleRetractFact(fact)}
                              className="text-rose-600 hover:bg-rose-50"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Footer */}
          {activeTab === "bible" && (
            <div className="flex items-center justify-between border-t border-border bg-muted/20 px-6 py-3.5">
              <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Sparkles className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                保存后自动将城市、职业、宠物等核心设定锁定写入「事实账本」
              </span>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" onClick={() => onOpenChange(false)}>
                  关闭
                </Button>
                <Button size="sm" onClick={() => void handleSaveBible()} disabled={savingBible}>
                  {savingBible ? "保存中…" : "保存生活设定"}
                </Button>
              </div>
            </div>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
