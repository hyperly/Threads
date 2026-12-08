"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  MessageSquareQuote,
  Plus,
  Save,
  ShieldAlert,
  X,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  fetchBrands,
  fetchMarkets,
  updateBrand,
  upsertMarketPack,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";

function ChipEditorCard({
  title,
  description,
  icon,
  tone,
  items,
  placeholder,
  onChange,
}: {
  title: string;
  description: string;
  icon: React.ReactNode;
  tone: "success" | "warning" | "danger" | "pr";
  items: string[];
  placeholder: string;
  onChange: (next: string[]) => void;
}) {
  const [draft, setDraft] = useState("");

  const addPhrase = () => {
    const clean = draft.trim();
    if (!clean) return;
    if (items.some((x) => x.toLowerCase() === clean.toLowerCase())) {
      toast.info("该语料已存在");
      return;
    }
    onChange([...items, clean]);
    setDraft("");
  };

  return (
    <section className="flex flex-col justify-between rounded-lg border border-border bg-white p-5 shadow-sm">
      <div>
        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-2 text-base font-bold text-foreground">
              {icon}
              {title}
            </h2>
            <p className="mt-1 text-xs text-muted-foreground">{description}</p>
          </div>
          <Badge tone={tone}>{items.length} 条</Badge>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {items.length === 0 ? (
            <p className="text-xs text-muted-foreground">暂无语料，可在下方输入框添加。</p>
          ) : (
            items.map((phrase) => (
              <span
                key={phrase}
                className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted/60 px-3 py-1 text-xs font-medium text-foreground"
              >
                <span>{phrase}</span>
                <button
                  type="button"
                  aria-label={`移除 ${phrase}`}
                  onClick={() => onChange(items.filter((x) => x !== phrase))}
                  className="rounded-full p-0.5 text-muted-foreground hover:bg-muted hover:text-danger"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))
          )}
        </div>
      </div>

      <div className="mt-4 flex items-center gap-2 border-t border-border pt-3.5">
        <input
          type="text"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              addPhrase();
            }
          }}
          placeholder={placeholder}
          className="h-9 flex-1 rounded-md border border-border px-3 text-xs"
        />
        <Button type="button" variant="outline" size="sm" onClick={addPhrase}>
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          添加
        </Button>
      </div>
    </section>
  );
}

export default function InsertionsView() {
  const queryClient = useQueryClient();
  const { t } = useLocale();
  const [selectedBrandId, setSelectedBrandId] = useState("");
  const [approvedAliases, setApprovedAliases] = useState<string[]>([]);
  const [forbiddenPatterns, setForbiddenPatterns] = useState<string[]>([]);
  const [bannedPhrases, setBannedPhrases] = useState<string[]>([]);
  const [skepticismKeywords, setSkepticismKeywords] = useState<string[]>([]);
  const [savingBrand, setSavingBrand] = useState(false);
  const [savingMarket, setSavingMarket] = useState(false);

  const { data: brands = [], isLoading: brandsLoading } = useQuery({
    queryKey: ["brands"],
    queryFn: () => fetchBrands(),
    staleTime: 60_000,
  });

  const { data: markets = [] } = useQuery({
    queryKey: ["markets"],
    queryFn: () => fetchMarkets(),
    staleTime: 60_000,
  });

  useEffect(() => {
    if (!selectedBrandId && brands.length > 0) {
      setSelectedBrandId(brands[0].brand_id);
    }
  }, [brands, selectedBrandId]);

  const activeBrand = brands.find((b) => b.brand_id === selectedBrandId) ?? null;
  const activeMarket = activeBrand
    ? markets.find((m) => m.market_id === activeBrand.market) ?? null
    : null;

  useEffect(() => {
    if (!activeBrand) return;
    setApprovedAliases([...(activeBrand.approved_aliases ?? [])]);
    setForbiddenPatterns([...(activeBrand.forbidden_source_patterns ?? [])]);
    setBannedPhrases([...(activeBrand.banned_phrases ?? [])]);
  }, [activeBrand]);

  useEffect(() => {
    if (!activeMarket) {
      setSkepticismKeywords([]);
      return;
    }
    setSkepticismKeywords([...(activeMarket.skepticism_keywords ?? [])]);
  }, [activeMarket]);

  const handleSaveBrandLexicon = async () => {
    if (!activeBrand) return;
    setSavingBrand(true);
    try {
      const updated = await updateBrand(activeBrand.brand_id, {
        name: activeBrand.name,
        category: activeBrand.category,
        market: activeBrand.market,
        core_message: activeBrand.core_message,
        value_explanation: activeBrand.value_explanation,
        approved_aliases: approvedAliases,
        forbidden_source_patterns: forbiddenPatterns,
        banned_phrases: bannedPhrases,
        forbidden_competitors: activeBrand.forbidden_competitors,
        dos: activeBrand.dos,
        donts: activeBrand.donts,
        case_library_source: activeBrand.case_library_source,
        change_note: "在植入语料库更新隐晦称呼与禁用话术",
      });
      await queryClient.invalidateQueries({ queryKey: ["brands"] });
      toast.success(`品牌植入语料已保存为 ${updated.name} v${updated.version}`);
    } catch (err) {
      toast.error(`保存品牌语料失败：${errorMessage(err)}`);
    } finally {
      setSavingBrand(false);
    }
  };

  const handleSaveMarketSkepticism = async () => {
    if (!activeMarket) return;
    setSavingMarket(true);
    try {
      await upsertMarketPack(activeMarket.market_id, {
        ...activeMarket,
        skepticism_keywords: skepticismKeywords,
      });
      await queryClient.invalidateQueries({ queryKey: ["markets"] });
      toast.success(`市场 ${activeMarket.market_id} 的观众质疑敏感词已更新`);
    } catch (err) {
      toast.error(`保存市场敏感词失败：${errorMessage(err)}`);
    } finally {
      setSavingMarket(false);
    }
  };

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <MessageSquareQuote className="h-5 w-5 text-accent-pr" aria-hidden="true" />
            {t("植入语料与词库管理", "Insertion Lexicon & Guardrails")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "集中维护品牌的自然隐晦称呼、禁止来源句式、营销禁用词以及对应市场的观众质疑触发词",
              "Manage natural brand aliases, forbidden patterns, banned ad phrases, and market skepticism keywords",
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label={t("选择品牌", "Select brand")}
            value={selectedBrandId}
            onChange={(e) => setSelectedBrandId(e.target.value)}
            className="h-9 rounded-md border border-border bg-white px-3 text-xs"
          >
            {brands.map((b) => (
              <option key={b.brand_id} value={b.brand_id}>
                {b.name} (v{b.version} · {b.market})
              </option>
            ))}
          </select>
          <Button variant="outline" size="sm" asChild>
            <Link href="/brand">{t("完整品牌与市场配置 →", "Full Brand & Market →")}</Link>
          </Button>
          <Button size="sm" onClick={() => void handleSaveBrandLexicon()} disabled={savingBrand || !activeBrand}>
            <Save className="h-4 w-4" aria-hidden="true" />
            {savingBrand ? t("保存中…", "Saving…") : t("保存品牌语料", "Save Lexicon")}
          </Button>
        </div>
      </div>

      {brandsLoading ? (
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="h-52 animate-pulse rounded-lg border border-border bg-white" />
          ))}
        </div>
      ) : !activeBrand ? (
        <div className="rounded-lg border border-dashed border-border bg-white p-10 text-center text-sm text-muted-foreground">
          请先在「品牌与市场」中创建一个品牌包。
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
          <ChipEditorCard
            title="认可的自然隐晦称呼"
            description="创作 PR 贴时可自然替代直呼品牌名的口语表达，降低广告感"
            icon={<CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden="true" />}
            tone="success"
            items={approvedAliases}
            placeholder="输入隐晦称呼并按回车，如：that yellow dating app"
            onChange={setApprovedAliases}
          />

          <ChipEditorCard
            title="禁止的来源标签句式"
            description="命中后会触发自动质检阻断，防止生硬生搬硬套的广告开头"
            icon={<Ban className="h-4 w-4 text-rose-600" aria-hidden="true" />}
            tone="danger"
            items={forbiddenPatterns}
            placeholder="输入禁止句式并按回车，如：use my promo code"
            onChange={setForbiddenPatterns}
          />

          <ChipEditorCard
            title="禁用营销话术清单"
            description="所有生成正文与评论回复草稿均不得包含以下硬广或夸张话术"
            icon={<ShieldAlert className="h-4 w-4 text-amber-600" aria-hidden="true" />}
            tone="warning"
            items={bannedPhrases}
            placeholder="输入禁用话术并按回车，如：download now"
            onChange={setBannedPhrases}
          />

          <div className="flex flex-col gap-3">
            <ChipEditorCard
              title={`观众质疑敏感词（${activeMarket ? activeMarket.market_id : "未关联市场"}）`}
              description="同步读者评论时命中这些词将自动标为「含质疑」并在收件箱置顶提醒"
              icon={<AlertTriangle className="h-4 w-4 text-accent-pr" aria-hidden="true" />}
              tone="pr"
              items={skepticismKeywords}
              placeholder="输入质疑关键词并按回车，如：scripted / bot / fake ad"
              onChange={setSkepticismKeywords}
            />
            {activeMarket && (
              <div className="flex justify-end">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void handleSaveMarketSkepticism()}
                  disabled={savingMarket}
                >
                  <Save className="h-3.5 w-3.5" aria-hidden="true" />
                  {savingMarket ? "保存中…" : `保存 ${activeMarket.market_id} 市场敏感词`}
                </Button>
              </div>
            )}
          </div>
        </div>
      )}
    </main>
  );
}
