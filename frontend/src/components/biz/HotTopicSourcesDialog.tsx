"use client";

import * as React from "react";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import { toast } from "sonner";
import { Globe, Plus, RefreshCw, Rss, Trash2, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  CustomRssFeedItem,
  fetchHotTopicSources,
  refreshHotTopics,
  updateHotTopicSources,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  currentMarket: string;
  onRefreshed?: () => void;
}

const PRESET_RSS_FEEDS: Array<{ name: string; url: string; market: string }> = [
  { name: "Reddit Coffee", url: "https://www.reddit.com/r/Coffee/.rss", market: "US" },
  { name: "Reddit AskReddit", url: "https://www.reddit.com/r/AskReddit/.rss", market: "US" },
  { name: "Hacker News", url: "https://hnrss.org/frontpage", market: "ALL" },
  { name: "BBC Culture", url: "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml", market: "ALL" },
];

export function HotTopicSourcesDialog({ open, onOpenChange, currentMarket, onRefreshed }: Props) {
  const queryClient = useQueryClient();
  const [googleEnabled, setGoogleEnabled] = useState(true);
  const [wikiEnabled, setWikiEnabled] = useState(true);
  const [demoEnabled, setDemoEnabled] = useState(true);
  const [feeds, setFeeds] = useState<CustomRssFeedItem[]>([]);

  const [newName, setNewName] = useState("");
  const [newUrl, setNewUrl] = useState("");
  const [newMarket, setNewMarket] = useState("ALL");
  const [saving, setSaving] = useState(false);

  const { data: sourcesData, isLoading } = useQuery({
    queryKey: ["hot-topic-sources"],
    enabled: open,
    queryFn: async () => {
      const res = await fetchHotTopicSources();
      setGoogleEnabled(res.google_trends_enabled);
      setWikiEnabled(res.wikimedia_enabled);
      setDemoEnabled(res.demo_fallback_enabled);
      setFeeds(res.custom_rss_feeds || []);
      return res;
    },
  });

  const handleAddFeed = (preset?: { name: string; url: string; market: string }) => {
    const name = (preset ? preset.name : newName).trim();
    const url = (preset ? preset.url : newUrl).trim();
    const market = (preset ? preset.market : newMarket).trim().toUpperCase() || "ALL";
    if (!url) {
      toast.error("请输入 RSS / Atom 订阅地址");
      return;
    }
    if (!/^https?:\/\//i.test(url)) {
      toast.error("地址需以 http:// 或 https:// 开头");
      return;
    }
    if (feeds.some((f) => f.url.toLowerCase() === url.toLowerCase())) {
      toast.info("该 RSS 源已在列表中");
      return;
    }
    setFeeds((prev) => [
      ...prev,
      {
        id: `rss_${Date.now()}_${prev.length}`,
        name: name || url.replace(/^https?:\/\//i, "").split("/")[0],
        url,
        market,
        enabled: true,
      },
    ]);
    if (!preset) {
      setNewName("");
      setNewUrl("");
    }
  };

  const handleSave = async (andRefresh: boolean) => {
    setSaving(true);
    try {
      await updateHotTopicSources({
        google_trends_enabled: googleEnabled,
        wikimedia_enabled: wikiEnabled,
        demo_fallback_enabled: demoEnabled,
        custom_rss_feeds: feeds,
      });
      await queryClient.invalidateQueries({ queryKey: ["hot-topic-sources"] });
      if (andRefresh) {
        const res = await refreshHotTopics(currentMarket);
        toast.success(
          `热点源配置已保存并拉取完成：新增 ${res.added_active} 条可用热点（数据源：${
            res.sources_used.join("、") || "无"
          }）`,
        );
        onRefreshed?.();
      } else {
        toast.success("热点源配置已保存");
      }
      onOpenChange(false);
    } catch (err) {
      toast.error(`保存失败：${errorMessage(err)}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 flex max-h-[90vh] w-[94vw] max-w-2xl -translate-x-1/2 -translate-y-1/2 flex-col rounded-xl border border-border bg-card shadow-2xl focus:outline-none">
          {/* Header */}
          <div className="flex items-center justify-between border-b border-border px-6 py-4">
            <div>
              <Dialog.Title className="flex items-center gap-2 text-base font-bold text-foreground">
                <Rss className="h-4 w-4 text-primary" />
                今日热点拉取源配置
              </Dialog.Title>
              <p className="mt-0.5 text-xs text-muted-foreground">
                配置当前工作区拉取热点的内置公共源开关，以及任意公开 RSS / Atom 订阅源（自动过滤灾害与政治红线）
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

          {/* Content */}
          <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5 text-xs">
            {isLoading ? (
              <div className="h-40 animate-pulse rounded-lg bg-muted" />
            ) : (
              <>
                {/* Built-in sources */}
                <section className="space-y-2.5">
                  <div className="font-bold uppercase tracking-wider text-muted-foreground">
                    一、内置公共热点源
                  </div>
                  {(sourcesData?.builtin_sources || []).map((src) => {
                    const checked =
                      src.key === "google_trends"
                        ? googleEnabled
                        : src.key === "wikimedia"
                          ? wikiEnabled
                          : demoEnabled;
                    const toggle = (val: boolean) => {
                      if (src.key === "google_trends") setGoogleEnabled(val);
                      else if (src.key === "wikimedia") setWikiEnabled(val);
                      else setDemoEnabled(val);
                    };
                    return (
                      <label
                        key={src.key}
                        className="flex items-start justify-between gap-3 rounded-lg border border-border bg-background/60 p-3 cursor-pointer hover:border-primary/40"
                      >
                        <div className="space-y-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <Globe className="h-3.5 w-3.5 text-primary shrink-0" />
                            <span className="font-semibold text-foreground">{src.name}</span>
                            <Badge tone={checked ? "success" : "muted"}>{checked ? "已启用" : "已关闭"}</Badge>
                          </div>
                          <p className="text-muted-foreground">{src.description}</p>
                          <div className="font-mono text-[11px] text-muted-foreground break-all">
                            源地址：{src.url_template}
                          </div>
                        </div>
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => toggle(e.target.checked)}
                          className="mt-1 h-4 w-4 shrink-0"
                        />
                      </label>
                    );
                  })}
                </section>

                {/* Custom RSS / Atom Feeds */}
                <section className="space-y-3 border-t border-border pt-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-bold uppercase tracking-wider text-muted-foreground">
                      二、自定义公开 RSS / Atom 订阅源（仅当前工作区可见）
                    </div>
                    <span className="text-[11px] text-muted-foreground">最多 20 个，支持 Reddit `.rss` / 媒体 RSS</span>
                  </div>

                  {/* Quick presets */}
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] text-muted-foreground">快捷添加示例：</span>
                    {PRESET_RSS_FEEDS.map((p) => (
                      <button
                        key={p.url}
                        type="button"
                        onClick={() => handleAddFeed(p)}
                        className="rounded-md border border-border bg-muted/40 px-2 py-1 text-[11px] font-medium text-foreground hover:border-primary hover:bg-primary/5"
                      >
                        + {p.name}
                      </button>
                    ))}
                  </div>

                  {/* Add form */}
                  <div className="grid grid-cols-1 gap-2 rounded-lg border border-border bg-muted/30 p-3 sm:grid-cols-12">
                    <input
                      value={newName}
                      onChange={(e) => setNewName(e.target.value)}
                      placeholder="源名称（如：Reddit Coffee）"
                      className="h-8 rounded-md border border-border bg-card px-2.5 text-xs sm:col-span-3"
                    />
                    <input
                      value={newUrl}
                      onChange={(e) => setNewUrl(e.target.value)}
                      placeholder="https://example.com/rss.xml"
                      className="h-8 rounded-md border border-border bg-card px-2.5 font-mono text-xs sm:col-span-5"
                    />
                    <select
                      value={newMarket}
                      onChange={(e) => setNewMarket(e.target.value)}
                      className="h-8 rounded-md border border-border bg-card px-2 text-xs sm:col-span-2"
                    >
                      <option value="ALL">全部市场</option>
                      <option value="US">US</option>
                      <option value="CA">CA</option>
                      <option value="GB">GB</option>
                      <option value="AU">AU</option>
                      <option value="SG">SG</option>
                    </select>
                    <Button size="sm" variant="outline" className="h-8 sm:col-span-2" onClick={() => handleAddFeed()}>
                      <Plus className="h-3.5 w-3.5" />
                      添加
                    </Button>
                  </div>

                  {/* Feed list */}
                  {feeds.length === 0 ? (
                    <div className="rounded-lg border border-dashed border-border p-4 text-center text-muted-foreground">
                      暂未添加自定义 RSS 源，可点击上方快捷示例或输入任意公开 RSS/Atom 地址添加。
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {feeds.map((feed, idx) => (
                        <div
                          key={feed.id || feed.url}
                          className="flex items-center justify-between gap-3 rounded-lg border border-border bg-background/60 p-2.5"
                        >
                          <div className="min-w-0 flex-1 space-y-0.5">
                            <div className="flex items-center gap-2">
                              <span className="font-semibold text-foreground">{feed.name}</span>
                              <Badge tone="default">{feed.market}</Badge>
                              <Badge tone={feed.enabled ? "success" : "muted"}>
                                {feed.enabled ? "启用" : "停用"}
                              </Badge>
                            </div>
                            <div className="truncate font-mono text-[11px] text-muted-foreground" title={feed.url}>
                              {feed.url}
                            </div>
                          </div>
                          <div className="flex shrink-0 items-center gap-1.5">
                            <input
                              type="checkbox"
                              checked={feed.enabled}
                              onChange={(e) =>
                                setFeeds((prev) =>
                                  prev.map((item, i) =>
                                    i === idx ? { ...item, enabled: e.target.checked } : item,
                                  ),
                                )
                              }
                            />
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => setFeeds((prev) => prev.filter((_, i) => i !== idx))}
                              className="h-7 w-7 text-rose-600 hover:bg-rose-50"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              </>
            )}
          </div>

          {/* Footer */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border bg-muted/20 px-6 py-3.5">
            <span className="text-[11px] text-muted-foreground">
              仅允许公开 `http/https` 地址，自动拦截内网地址以保障安全
            </span>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={() => onOpenChange(false)}>
                取消
              </Button>
              <Button variant="outline" size="sm" disabled={saving} onClick={() => void handleSave(false)}>
                仅保存
              </Button>
              <Button size="sm" disabled={saving} onClick={() => void handleSave(true)}>
                <RefreshCw className={`h-3.5 w-3.5 ${saving ? "animate-spin" : ""}`} />
                保存并立即拉取
              </Button>
            </div>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
