"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import * as Dialog from "@radix-ui/react-dialog";
import { flexRender, type SortingState } from "@tanstack/react-table";
import {
  getCoreRowModel,
  getSortedRowModel,
  useLegacyTable,
  type LegacyColumnDef,
} from "@tanstack/react-table/legacy";
import { toast } from "sonner";
import {
  AlertTriangle,
  ArrowUpDown,
  BarChart3,
  BookMarked,
  Brain,
  Download,
  ExternalLink,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  TrendingUp,
  Users,
  X,
} from "lucide-react";
import {
  Area,
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { PaginationBar } from "@/components/biz/PaginationBar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useLocale } from "@/lib/i18n/locale";
import {
  checkMemoryContradictions,
  ContradictionCheckResult,
  createMemory,
  deleteMemory,
  deletePublishedPost,
  fetchAccounts,
  fetchDailyFollowers,
  fetchElementAnalytics,
  fetchMemories,
  fetchPublishedPostsAnalytics,
  importAccountHistory,
  PostMemoryItem,
  PublishedPostAnalyticsItem,
  recordDailyFollowers,
  submitReviewConclusion,
  triggerInsightsCollect,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { GENRE_LABELS } from "@/lib/dictionaries/terms";

type TabKey = "posts" | "followers" | "memory" | "elements";

function fmtHandle(h: string) {
  if (!h) return "@unknown";
  return h.startsWith("@") ? h : `@${h}`;
}

function fmtDateTime(iso: string | null) {
  if (!iso) return "-";
  return new Date(iso).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function fmtPct(rate: number | null) {
  if (rate === null || rate === undefined) return "-";
  return `${(rate * 100).toFixed(2)}%`;
}

interface SimpleTooltipProps {
  active?: boolean;
  label?: string;
  payload?: Array<{ name?: string; value?: number | string; color?: string }>;
}

function ChartTooltip({ active, label, payload }: SimpleTooltipProps) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="rounded-md border border-border bg-white/95 p-2.5 text-xs shadow-md">
      <p className="mb-1 font-semibold text-foreground">{label}</p>
      {payload.map((entry, idx) => (
        <div key={idx} className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-muted-foreground">
            <span
              className="inline-block h-2 w-2 rounded-full"
              style={{ backgroundColor: entry.color || "#4f46e5" }}
            />
            {entry.name}
          </span>
          <span className="font-mono font-semibold text-foreground">
            {typeof entry.value === "number" ? entry.value.toLocaleString() : entry.value}
          </span>
        </div>
      ))}
    </div>
  );
}

export default function AnalyticsView({
  initialTab = "posts",
}: {
  initialTab?: TabKey;
  inboxMode?: boolean;
}) {
  const queryClient = useQueryClient();
  const { locale, t } = useLocale();
  const [tab, setTab] = useState<TabKey>(initialTab);
  const [selectedAccountId, setSelectedAccountId] = useState<string>("");
  const [busyKey, setBusyKey] = useState<string | null>(null);

  // Posts tab state (server-paginated + virtualized)
  const [postSearch, setPostSearch] = useState("");
  const [debouncedPostSearch, setDebouncedPostSearch] = useState("");
  const [postTypeFilter, setPostTypeFilter] = useState("");
  const [postOffset, setPostOffset] = useState(0);
  const [postLimit, setPostLimit] = useState(50);
  const [sorting, setSorting] = useState<SortingState>([{ id: "views", desc: true }]);
  const [activePost, setActivePost] = useState<PublishedPostAnalyticsItem | null>(null);
  const [deleteReason, setDeleteReason] = useState("");
  const [confirmDeletePost, setConfirmDeletePost] = useState<PublishedPostAnalyticsItem | null>(null);
  const postsScrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedPostSearch(postSearch.trim());
      setPostOffset(0);
    }, 260);
    return () => window.clearTimeout(timer);
  }, [postSearch]);

  // Followers tab state
  const [followerCountInput, setFollowerCountInput] = useState("");

  // Memory tab state
  const [newMemoryBody, setNewMemoryBody] = useState("");
  const [newMemoryTag, setNewMemoryTag] = useState("");
  const [contradictionDraft, setContradictionDraft] = useState("");
  const [contradictionRes, setContradictionRes] = useState<ContradictionCheckResult | null>(null);
  const [confirmDeleteMem, setConfirmDeleteMem] = useState<PostMemoryItem | null>(null);

  // Elements tab state
  const [wbCaseId, setWbCaseId] = useState("");
  const [wbPostIds, setWbPostIds] = useState("");
  const [wbConstraint, setWbConstraint] = useState("");
  const [wbSummary, setWbSummary] = useState("");

  const { data: accounts = [] } = useQuery({
    queryKey: ["accounts"],
    queryFn: () => fetchAccounts(),
    staleTime: 60_000,
  });

  const activeAccountIdForWrite = selectedAccountId || accounts[0]?.id || "";

  const {
    data: postsData,
    isLoading: postsLoading,
    isFetching: postsFetching,
    refetch: refetchPosts,
  } = useQuery({
    queryKey: ["analytics-posts", selectedAccountId, postTypeFilter, debouncedPostSearch, postOffset, postLimit],
    queryFn: () =>
      fetchPublishedPostsAnalytics({
        account_id: selectedAccountId || undefined,
        post_type: postTypeFilter || undefined,
        q: debouncedPostSearch || undefined,
        sort_by: "views",
        offset: postOffset,
        limit: postLimit,
      }),
    staleTime: 30_000,
  });

  const { data: followers = [], isLoading: followersLoading } = useQuery({
    queryKey: ["analytics-followers", selectedAccountId],
    queryFn: () => fetchDailyFollowers(selectedAccountId || undefined),
    staleTime: 30_000,
  });

  const { data: memories = [], isLoading: memoriesLoading } = useQuery({
    queryKey: ["analytics-memories", selectedAccountId],
    queryFn: () => fetchMemories(selectedAccountId || undefined),
    staleTime: 30_000,
  });

  const { data: board, isLoading: boardLoading } = useQuery({
    queryKey: ["analytics-elements"],
    queryFn: () => fetchElementAnalytics(),
    staleTime: 30_000,
  });

  const filteredPosts = postsData?.items ?? [];
  const totalPosts = postsData?.total_posts ?? 0;

  const columns = useMemo<LegacyColumnDef<PublishedPostAnalyticsItem>[]>(
    () => [
      {
        accessorKey: "body",
        header: t("帖子内容", "Post"),
        enableSorting: false,
        cell: ({ row }) => {
          const p = row.original;
          return (
            <div className="max-w-md">
              <div className="mb-1 flex flex-wrap items-center gap-1.5">
                <span className="text-xs font-semibold text-foreground">
                  {fmtHandle(p.account_handle)}
                </span>
                <Badge tone={p.post_type === "PR贴" ? "pr" : "muted"}>
                  {p.post_type === "PR贴" ? t("PR 贴", "PR") : t("日常贴", "Daily")}
                </Badge>
                {p.genre && (
                  <span className="text-xs text-muted-foreground">
                    {locale === "en-US" ? p.genre : (GENRE_LABELS[p.genre] ?? p.genre)}
                  </span>
                )}
                {p.is_deleted && <Badge tone="danger">{t("已删帖", "Deleted")}</Badge>}
                {p.skepticism_comments_count > 0 && (
                  <Badge tone="warning">
                    {t(`质疑 ${p.skepticism_comments_count}`, `Skeptical ${p.skepticism_comments_count}`)}
                  </Badge>
                )}
              </div>
              <p className="line-clamp-2 text-sm text-slate-700">{p.body}</p>
            </div>
          );
        },
      },
      {
        id: "views",
        accessorFn: (row) => row.views ?? -1,
        header: t("浏览量", "Views"),
        cell: ({ row }) => (
          <span className="font-mono text-sm font-bold text-primary">
            {row.original.views !== null ? row.original.views.toLocaleString() : "-"}
          </span>
        ),
      },
      {
        accessorKey: "engagement",
        header: t("互动数", "Engagement"),
        cell: ({ row }) => (
          <span className="font-mono text-sm text-foreground">
            {row.original.engagement.toLocaleString()}
          </span>
        ),
      },
      {
        id: "engagement_rate",
        accessorFn: (row) => row.engagement_rate ?? -1,
        header: t("互动率", "Eng. Rate"),
        cell: ({ row }) => (
          <span className="font-mono text-xs text-muted-foreground">
            {fmtPct(row.original.engagement_rate)}
          </span>
        ),
      },
      {
        id: "views_median_ratio",
        accessorFn: (row) => row.views_median_ratio ?? -1,
        header: t("相对本号中位数", "vs Account Median"),
        cell: ({ row }) => {
          const r = row.original.views_median_ratio;
          if (r === null) return <Badge tone="muted">{t("样本不足", "Low sample")}</Badge>;
          return (
            <Badge tone={r >= 1.5 ? "success" : r >= 0.8 ? "info" : "warning"}>
              {r}x {t("中位数", "median")}
            </Badge>
          );
        },
      },
      {
        id: "published_at",
        accessorFn: (row) => (row.published_at ? new Date(row.published_at).getTime() : 0),
        header: t("发布时间", "Published"),
        cell: ({ row }) => (
          <span className="whitespace-nowrap font-mono text-xs text-muted-foreground">
            {fmtDateTime(row.original.published_at)}
          </span>
        ),
      },
      {
        id: "actions",
        header: "",
        enableSorting: false,
        cell: ({ row }) => (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setActivePost(row.original);
              setDeleteReason("");
            }}
          >
            {t("详情", "Detail")}
          </Button>
        ),
      },
    ],
    [locale, t],
  );

  const table = useLegacyTable({
    data: filteredPosts,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  const tableRows = table.getRowModel().rows;
  const postsVirtualizer = useVirtualizer({
    count: tableRows.length,
    getScrollElement: () => postsScrollRef.current,
    estimateSize: () => 86,
    overscan: 8,
  });
  const virtualPostRows = postsVirtualizer.getVirtualItems();
  const postsPadTop = virtualPostRows.length > 0 ? virtualPostRows[0].start : 0;
  const postsPadBottom =
    virtualPostRows.length > 0
      ? postsVirtualizer.getTotalSize() - virtualPostRows[virtualPostRows.length - 1].end
      : 0;

  const followerChartData = useMemo(() => {
    return [...followers]
      .sort((a, b) => a.snapshot_date.localeCompare(b.snapshot_date))
      .map((f) => ({
        date: f.snapshot_date.slice(5),
        followers: f.followers_count,
        delta: f.delta_followers ?? 0,
      }));
  }, [followers]);

  const elementChartData = useMemo(() => {
    return (board?.items ?? []).slice(0, 8).map((el) => {
      const eng = el.total_likes + el.total_replies + el.total_reposts + el.total_quotes;
      const denom = Math.max(1, el.published_posts_count || el.use_count || 1);
      return {
        name: `${el.case_id.slice(-6)} · ${el.role}`,
        avgViews: Math.round(el.total_views / denom),
        avgEngagement: Math.round(eng / denom),
      };
    });
  }, [board]);

  const handleCollectInsights = async () => {
    setBusyKey("collect");
    try {
      const res = await triggerInsightsCollect();
      await queryClient.invalidateQueries({ queryKey: ["analytics-posts"] });
      await queryClient.invalidateQueries({ queryKey: ["analytics-elements"] });
      await queryClient.invalidateQueries({ queryKey: ["overview"] });
      toast.success(`已完成互动指标回收（更新 ${res.collected_count ?? 0} 条记录）`);
    } catch (err) {
      toast.error(`指标回收失败：${errorMessage(err)}`);
    } finally {
      setBusyKey(null);
    }
  };

  const handleDeletePostConfirm = async () => {
    if (!confirmDeletePost) return;
    if (deleteReason.trim().length < 2) {
      toast.error("请至少填写 2 个字的删帖原因");
      return;
    }
    setBusyKey("delete-post");
    try {
      await deletePublishedPost(confirmDeletePost.publish_task_id, {
        reason: deleteReason.trim(),
        confirm: true,
      });
      setConfirmDeletePost(null);
      setActivePost(null);
      setDeleteReason("");
      await queryClient.invalidateQueries({ queryKey: ["analytics-posts"] });
      await queryClient.invalidateQueries({ queryKey: ["analytics-memories"] });
      toast.success("已删除该帖子，并标记历史记忆避免重复发布");
    } catch (err) {
      toast.error(`删帖失败：${errorMessage(err)}`);
    } finally {
      setBusyKey(null);
    }
  };

  const handleRecordFollowers = async () => {
    if (!activeAccountIdForWrite) {
      toast.error("请先选择一个账号");
      return;
    }
    setBusyKey("record-followers");
    try {
      const parsed = followerCountInput.trim() ? Number(followerCountInput.trim()) : undefined;
      if (parsed !== undefined && (!Number.isFinite(parsed) || parsed < 0)) {
        toast.error("粉丝数必须为非负整数");
        return;
      }
      await recordDailyFollowers({
        account_id: activeAccountIdForWrite,
        followers_count: parsed,
      });
      setFollowerCountInput("");
      await queryClient.invalidateQueries({ queryKey: ["analytics-followers"] });
      await queryClient.invalidateQueries({ queryKey: ["overview"] });
      toast.success("已记录今日粉丝快照");
    } catch (err) {
      toast.error(`记录粉丝快照失败：${errorMessage(err)}`);
    } finally {
      setBusyKey(null);
    }
  };

  const handleImportHistory = async () => {
    if (!activeAccountIdForWrite) {
      toast.error("请先选择账号");
      return;
    }
    setBusyKey("import-mem");
    try {
      const res = await importAccountHistory(activeAccountIdForWrite);
      await queryClient.invalidateQueries({ queryKey: ["analytics-memories"] });
      toast.success(`已导入 ${res.imported_count} 条历史帖子记忆`);
    } catch (err) {
      toast.error(`导入历史失败：${errorMessage(err)}`);
    } finally {
      setBusyKey(null);
    }
  };

  const handleCreateMemory = async () => {
    if (!activeAccountIdForWrite || !newMemoryBody.trim()) {
      toast.error("请填写记忆内容");
      return;
    }
    setBusyKey("add-mem");
    try {
      await createMemory({
        account_id: activeAccountIdForWrite,
        body: newMemoryBody.trim(),
        storyline_tag: newMemoryTag.trim() || undefined,
      });
      setNewMemoryBody("");
      setNewMemoryTag("");
      await queryClient.invalidateQueries({ queryKey: ["analytics-memories"] });
      toast.success("已新增账号记忆并提取关键事实");
    } catch (err) {
      toast.error(`新增记忆失败：${errorMessage(err)}`);
    } finally {
      setBusyKey(null);
    }
  };

  const handleCheckContradiction = async () => {
    if (!activeAccountIdForWrite || !contradictionDraft.trim()) {
      toast.error("请输入待检测的草稿正文");
      return;
    }
    setBusyKey("check-mem");
    try {
      const res = await checkMemoryContradictions(activeAccountIdForWrite, contradictionDraft.trim());
      setContradictionRes(res);
      if (res.has_contradiction) {
        toast.warning(`检测到 ${res.conflicts.length} 处与历史记忆冲突的事实`);
      } else {
        toast.success("未发现与历史人设/记忆冲突");
      }
    } catch (err) {
      toast.error(`检测失败：${errorMessage(err)}`);
    } finally {
      setBusyKey(null);
    }
  };

  const handleConfirmDeleteMemory = async () => {
    if (!confirmDeleteMem) return;
    setBusyKey("del-mem");
    try {
      await deleteMemory(confirmDeleteMem.id);
      setConfirmDeleteMem(null);
      await queryClient.invalidateQueries({ queryKey: ["analytics-memories"] });
      toast.success("已将该记忆标为已删帖（仍参与人设矛盾检测）");
    } catch (err) {
      toast.error(`操作失败：${errorMessage(err)}`);
    } finally {
      setBusyKey(null);
    }
  };

  const handleWritebackConclusion = async () => {
    if (!wbCaseId.trim() || !wbConstraint.trim()) {
      toast.error("请填写目标案例编号和新增约束条文");
      return;
    }
    setBusyKey("writeback");
    try {
      const postIds = wbPostIds
        .split(/[,，\s]+/)
        .map((x) => x.trim())
        .filter(Boolean);
      await submitReviewConclusion(wbCaseId.trim(), {
        evidence_post_ids: postIds,
        new_constraints: [wbConstraint.trim()],
        summary_note: wbSummary.trim() || undefined,
      });
      setWbConstraint("");
      setWbSummary("");
      await queryClient.invalidateQueries({ queryKey: ["analytics-elements"] });
      toast.success(`已将复盘结论写回案例 ${wbCaseId.trim()} 的约束清单`);
    } catch (err) {
      toast.error(`写回失败：${errorMessage(err)}`);
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <BarChart3 className="h-5 w-5 text-primary" aria-hidden="true" />
            {t("数据与复盘", "Analytics & Insights")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "按浏览与相对中位数复盘已发帖子、追踪粉丝增长曲线、管理账号长期记忆并沉淀参考元素结论",
              "Review post views & median ratios, track follower growth, manage account memory, and score elements",
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label={t("筛选账号", "Filter account")}
            value={selectedAccountId}
            onChange={(e) => {
              setSelectedAccountId(e.target.value);
              setPostOffset(0);
            }}
            className="h-9 rounded-md border border-border bg-white px-3 text-xs text-foreground"
          >
            <option value="">{t("全部账号", "All Accounts")}</option>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {fmtHandle(a.handle)} ({a.display_name})
              </option>
            ))}
          </select>

          <Button
            variant="outline"
            size="sm"
            onClick={() => void handleCollectInsights()}
            disabled={busyKey === "collect"}
          >
            <RefreshCw
              className={`h-4 w-4 ${busyKey === "collect" ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            {busyKey === "collect" ? t("回收中…", "Collecting…") : t("拉取最新指标", "Collect Insights")}
          </Button>
        </div>
      </div>

      {/* Sub-navigation Tabs */}
      <div
        role="tablist"
        aria-label={t("数据复盘维度", "Analytics dimensions")}
        className="flex flex-wrap items-center gap-1.5 rounded-lg border border-border bg-white p-2 shadow-sm"
      >
        {(
          [
            { key: "posts", zh: "帖子表现", en: "Posts", icon: TrendingUp },
            { key: "followers", zh: "粉丝增长", en: "Follower Growth", icon: Users },
            { key: "memory", zh: "账号记忆与一致性", en: "Account Memory", icon: Brain },
            { key: "elements", zh: "参考元素复盘", en: "Element Review", icon: BookMarked },
          ] as const
        ).map((item) => {
          const Icon = item.icon;
          const active = tab === item.key;
          return (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setTab(item.key)}
              className={`inline-flex items-center gap-2 rounded-md px-3.5 py-2 text-sm font-medium transition ${
                active
                  ? "bg-primary text-primary-foreground shadow-sm"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground"
              }`}
            >
              <Icon className="h-4 w-4" aria-hidden="true" />
              {t(item.zh, item.en)}
            </button>
          );
        })}
      </div>

      {/* TAB 1: Posts Performance (TanStack Table + Virtual Scroll + Server Pagination) */}
      {tab === "posts" && (
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-white p-4 shadow-sm">
            <div className="flex flex-wrap items-center gap-2.5 flex-1">
              <div className="relative min-w-[220px] flex-1 max-w-sm">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
                <input
                  type="text"
                  value={postSearch}
                  onChange={(e) => setPostSearch(e.target.value)}
                  placeholder={t("搜索已发帖正文或账号…", "Search published post body or account…")}
                  aria-label={t("搜索已发帖", "Search posts")}
                  className="h-9 w-full rounded-md border border-border bg-white pl-9 pr-3 text-sm focus:border-primary focus:outline-none"
                />
              </div>
              <select
                aria-label={t("按帖子类型筛选", "Filter post type")}
                value={postTypeFilter}
                onChange={(e) => {
                  setPostTypeFilter(e.target.value);
                  setPostOffset(0);
                }}
                className="h-9 rounded-md border border-border bg-white px-3 text-xs"
              >
                <option value="">{t("全部类型", "All Types")}</option>
                <option value="日常贴">{t("日常贴", "Daily")}</option>
                <option value="PR贴">{t("PR 贴", "PR Post")}</option>
              </select>
            </div>
            <div className="flex items-center gap-3 text-xs text-muted-foreground">
              <span>
                {t(
                  `共 ${totalPosts} 篇已发布帖子（点击列头可排序）`,
                  `${totalPosts} published posts (click headers to sort)`,
                )}
              </span>
              <Button variant="ghost" size="sm" onClick={() => void refetchPosts()} disabled={postsFetching}>
                {t("刷新", "Refresh")}
              </Button>
            </div>
          </div>

          <div className="overflow-hidden rounded-lg border border-border bg-white shadow-sm">
            <div ref={postsScrollRef} className="max-h-[600px] overflow-auto">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 z-10 border-b border-border bg-muted/95 text-xs text-muted-foreground backdrop-blur">
                  {table.getHeaderGroups().map((hg) => (
                    <tr key={hg.id}>
                      {hg.headers.map((header) => {
                        const canSort = header.column.getCanSort();
                        return (
                          <th key={header.id} className="px-4 py-3 font-semibold">
                            {header.isPlaceholder ? null : canSort ? (
                              <button
                                type="button"
                                onClick={header.column.getToggleSortingHandler()}
                                className="inline-flex items-center gap-1 hover:text-foreground"
                              >
                                {flexRender(header.column.columnDef.header, header.getContext())}
                                <ArrowUpDown className="h-3.5 w-3.5 opacity-60" aria-hidden="true" />
                              </button>
                            ) : (
                              flexRender(header.column.columnDef.header, header.getContext())
                            )}
                          </th>
                        );
                      })}
                    </tr>
                  ))}
                </thead>
                <tbody className="divide-y divide-border/80">
                  {postsLoading ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-10 text-center text-sm text-muted-foreground">
                        {t("正在加载帖子表现数据…", "Loading published posts…")}
                      </td>
                    </tr>
                  ) : tableRows.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-10 text-center text-sm text-muted-foreground">
                        {t("暂无已发布帖子数据。", "No published posts found.")}
                      </td>
                    </tr>
                  ) : (
                    <>
                      {postsPadTop > 0 && (
                        <tr>
                          <td colSpan={7} style={{ height: `${postsPadTop}px` }} />
                        </tr>
                      )}
                      {virtualPostRows.map((vRow) => {
                        const row = tableRows[vRow.index];
                        return (
                          <tr
                            key={row.id}
                            data-index={vRow.index}
                            ref={postsVirtualizer.measureElement}
                            className="hover:bg-muted/30"
                          >
                            {row.getVisibleCells().map((cell) => (
                              <td key={cell.id} className="px-4 py-3 align-top">
                                {flexRender(cell.column.columnDef.cell, cell.getContext())}
                              </td>
                            ))}
                          </tr>
                        );
                      })}
                      {postsPadBottom > 0 && (
                        <tr>
                          <td colSpan={7} style={{ height: `${postsPadBottom}px` }} />
                        </tr>
                      )}
                    </>
                  )}
                </tbody>
              </table>
            </div>

            <PaginationBar
              total={totalPosts}
              offset={postOffset}
              limit={postLimit}
              loading={postsFetching}
              onPageChange={setPostOffset}
              onLimitChange={(next) => {
                setPostLimit(next);
                setPostOffset(0);
              }}
            />
          </div>
        </section>
      )}

      {/* TAB 2: Followers Growth (Recharts) */}
      {tab === "followers" && (
        <section className="space-y-5">
          <div className="flex flex-wrap items-end justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
            <div>
              <h2 className="text-base font-bold text-foreground">记录每日粉丝快照</h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                留空则自动通过接口拉取（演练模式使用模拟值），也可手动录入当前粉丝总数
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="number"
                min={0}
                value={followerCountInput}
                onChange={(e) => setFollowerCountInput(e.target.value)}
                placeholder="手动粉丝数（选填）"
                aria-label="粉丝数"
                className="h-9 w-44 rounded-md border border-border px-3 text-sm"
              />
              <Button
                size="sm"
                onClick={() => void handleRecordFollowers()}
                disabled={busyKey === "record-followers"}
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
                {busyKey === "record-followers" ? "记录中…" : "记录今日快照"}
              </Button>
            </div>
          </div>

          <div className="rounded-lg border border-border bg-white p-5 shadow-sm">
            <h2 className="mb-4 text-base font-bold text-foreground">粉丝总量与每日增量曲线</h2>
            <div className="h-[300px] w-full">
              {followersLoading ? (
                <div className="h-full w-full animate-pulse rounded bg-muted/40" />
              ) : followerChartData.length === 0 ? (
                <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
                  暂无粉丝快照记录，请先点击上方「记录今日快照」。
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={followerChartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                    <defs>
                      <linearGradient id="followersGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.25} />
                        <stop offset="95%" stopColor="#4f46e5" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis dataKey="date" tick={{ fontSize: 12, fill: "#64748b" }} tickLine={false} />
                    <YAxis yAxisId="left" tick={{ fontSize: 12, fill: "#64748b" }} axisLine={false} tickLine={false} />
                    <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 12, fill: "#64748b" }} axisLine={false} tickLine={false} />
                    <Tooltip content={<ChartTooltip />} />
                    <Legend wrapperStyle={{ fontSize: "12px" }} />
                    <Area
                      yAxisId="left"
                      type="monotone"
                      dataKey="followers"
                      name="总粉丝数"
                      stroke="#4f46e5"
                      strokeWidth={2}
                      fill="url(#followersGrad)"
                    />
                    <Bar
                      yAxisId="right"
                      dataKey="delta"
                      name="当日净增"
                      fill="#10b981"
                      radius={[4, 4, 0, 0]}
                      maxBarSize={22}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>

          <div className="overflow-hidden rounded-lg border border-border bg-white shadow-sm">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border bg-muted/70 text-xs text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold">日期</th>
                  <th className="px-4 py-3 text-right font-semibold">粉丝总数</th>
                  <th className="px-4 py-3 text-right font-semibold">较上次增量</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/80">
                {followers.map((f) => (
                  <tr key={f.id}>
                    <td className="px-4 py-2.5 font-mono text-xs">{f.snapshot_date}</td>
                    <td className="px-4 py-2.5 text-right font-mono font-semibold">
                      {f.followers_count.toLocaleString()}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-xs">
                      {f.delta_followers === null ? (
                        <span className="text-muted-foreground">基线</span>
                      ) : (
                        <span className={f.delta_followers >= 0 ? "text-emerald-700" : "text-rose-600"}>
                          {f.delta_followers >= 0 ? `+${f.delta_followers}` : f.delta_followers}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* TAB 3: Account Memory & Contradiction Detection */}
      {tab === "memory" && (
        <section className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-5">
            {/* Add / Import Memory */}
            <div className="rounded-lg border border-border bg-white p-5 shadow-sm space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-bold text-foreground">新增账号记忆</h2>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void handleImportHistory()}
                  disabled={busyKey === "import-mem"}
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  导入历史帖子
                </Button>
              </div>
              <input
                type="text"
                value={newMemoryTag}
                onChange={(e) => setNewMemoryTag(e.target.value)}
                placeholder="故事线标签（选填，如：搬家/新工作）"
                className="h-9 w-full rounded-md border border-border px-3 text-sm"
              />
              <textarea
                rows={3}
                value={newMemoryBody}
                onChange={(e) => setNewMemoryBody(e.target.value)}
                placeholder="输入该账号曾发布过的关键生活事实（系统会自动提取人物、地点、时间等要素）…"
                className="w-full rounded-md border border-border p-3 text-sm"
              />
              <Button
                size="sm"
                onClick={() => void handleCreateMemory()}
                disabled={busyKey === "add-mem" || !newMemoryBody.trim()}
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                保存记忆
              </Button>
            </div>

            {/* Contradiction Tester */}
            <div className="rounded-lg border border-border bg-white p-5 shadow-sm space-y-3">
              <h2 className="text-base font-bold text-foreground">草稿人设一致性检测</h2>
              <p className="text-xs text-muted-foreground">
                输入拟发正文，核对是否与该账号过往发帖（含已删帖）的人设事实矛盾
              </p>
              <textarea
                rows={3}
                value={contradictionDraft}
                onChange={(e) => setContradictionDraft(e.target.value)}
                placeholder="粘贴待检查的草稿正文…"
                className="w-full rounded-md border border-border p-3 text-sm"
              />
              <Button
                variant="outline"
                size="sm"
                onClick={() => void handleCheckContradiction()}
                disabled={busyKey === "check-mem" || !contradictionDraft.trim()}
              >
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                检测矛盾
              </Button>

              {contradictionRes && (
                <div
                  className={`rounded-md border p-3 text-xs ${
                    contradictionRes.has_contradiction
                      ? "border-rose-200 bg-rose-50 text-rose-900"
                      : "border-emerald-200 bg-emerald-50 text-emerald-900"
                  }`}
                >
                  {contradictionRes.has_contradiction ? (
                    <div className="space-y-1.5">
                      <p className="font-semibold">发现 {contradictionRes.conflicts.length} 处冲突：</p>
                      {contradictionRes.conflicts.map((c, idx) => (
                        <p key={idx}>
                          • 【{c.conflict_field}】历史为「{c.previous_fact}」，草稿为「{c.draft_fact}」
                        </p>
                      ))}
                    </div>
                  ) : (
                    <p className="font-semibold">检查通过：与历史记忆一致，未发现事实矛盾。</p>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="rounded-lg border border-border bg-white p-5 shadow-sm lg:col-span-7">
            <h2 className="mb-3 text-base font-bold text-foreground">
              历史记忆条目（{memories.length}）
            </h2>
            {memoriesLoading ? (
              <p className="text-sm text-muted-foreground">正在加载记忆条目…</p>
            ) : memories.length === 0 ? (
              <p className="text-sm text-muted-foreground">暂无记忆条目，可从左侧导入历史帖子或手动补充。</p>
            ) : (
              <div className="max-h-[600px] space-y-3 overflow-y-auto pr-1">
                {memories.map((m) => (
                  <div
                    key={m.id}
                    className={`rounded-md border p-3.5 ${
                      m.is_deleted ? "border-rose-200 bg-rose-50/40" : "border-border bg-slate-50/50"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Badge tone="muted">{m.source_type}</Badge>
                        {m.storyline_tag && <Badge tone="info">{m.storyline_tag}</Badge>}
                        {m.is_deleted && <Badge tone="danger">已删帖（仍参与检测）</Badge>}
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs text-muted-foreground">
                          {fmtDateTime(m.created_at)}
                        </span>
                        {!m.is_deleted && (
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteMem(m)}
                            className="text-xs text-rose-600 hover:underline"
                          >
                            标记删除
                          </button>
                        )}
                      </div>
                    </div>
                    <p className="mt-2 whitespace-pre-wrap text-sm text-foreground">{m.body}</p>
                    {Object.keys(m.extracted_facts || {}).length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {Object.entries(m.extracted_facts).map(([k, v]) => (
                          <span
                            key={k}
                            className="rounded bg-white px-2 py-0.5 text-xs text-muted-foreground border border-border"
                          >
                            {k}: {typeof v === "string" ? v : JSON.stringify(v)}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {/* TAB 4: Element Review & Conclusion Writeback */}
      {tab === "elements" && (
        <section className="space-y-5">
          {elementChartData.length > 0 && (
            <div className="rounded-lg border border-border bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-base font-bold text-foreground">高频参考元素平均表现对比</h2>
              <div className="h-[260px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={elementChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} />
                    <YAxis yAxisId="left" tick={{ fontSize: 12, fill: "#64748b" }} axisLine={false} tickLine={false} />
                    <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 12, fill: "#64748b" }} axisLine={false} tickLine={false} />
                    <Tooltip content={<ChartTooltip />} />
                    <Legend wrapperStyle={{ fontSize: "12px" }} />
                    <Bar yAxisId="left" dataKey="avgViews" name="平均浏览量" fill="#4f46e5" radius={[4, 4, 0, 0]} maxBarSize={28} />
                    <Line yAxisId="right" type="monotone" dataKey="avgEngagement" name="平均互动" stroke="#10b981" strokeWidth={2} />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="overflow-hidden rounded-lg border border-border bg-white shadow-sm lg:col-span-8">
              <div className="border-b border-border px-4 py-3">
                <h2 className="text-base font-bold text-foreground">元素级效果明细</h2>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                    <thead className="border-b border-border bg-muted/70 text-xs text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2.5">来源案例 / 角色</th>
                      <th className="px-4 py-2.5 text-right">引用 / 打回</th>
                      <th className="px-4 py-2.5 text-right">累计浏览</th>
                      <th className="px-4 py-2.5 text-right">综合评分</th>
                      <th className="px-4 py-2.5 text-right">质疑次数</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/80">
                    {boardLoading ? (
                      <tr>
                        <td colSpan={5} className="px-4 py-8 text-center text-muted-foreground">
                          加载中…
                        </td>
                      </tr>
                    ) : (board?.items ?? []).length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-4 py-8 text-center text-muted-foreground">
                          暂无元素级回流数据。
                        </td>
                      </tr>
                    ) : (
                      (board?.items ?? []).map((el) => (
                        <tr key={el.element_id} className="hover:bg-muted/30">
                          <td className="px-4 py-2.5">
                            <button
                              type="button"
                              onClick={() => setWbCaseId(el.case_id)}
                              className="text-left hover:text-primary"
                            >
                              <p className="font-semibold text-foreground">{el.case_id}</p>
                              <p className="text-xs text-muted-foreground">
                                {el.case_title_zh || el.role} · {el.role}
                              </p>
                            </button>
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono">
                            {el.use_count}
                            {el.reject_count > 0 && (
                              <span className="ml-1 text-xs text-rose-600">/{el.reject_count}拒</span>
                            )}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono font-semibold text-primary">
                            {el.total_views.toLocaleString()}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono">
                            {el.element_score.toFixed(1)}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono">
                            {el.skeptic_count > 0 ? (
                              <Badge tone="danger">{el.skeptic_count}</Badge>
                            ) : (
                              "0"
                            )}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="rounded-lg border border-border bg-white p-5 shadow-sm space-y-3 lg:col-span-4">
              <h2 className="text-base font-bold text-foreground">沉淀复盘结论到案例库</h2>
              <p className="text-xs text-muted-foreground">
                将双周复盘中验证有效的经验或避坑条文写回具体案例，后续创作会自动继承
              </p>
              <input
                type="text"
                value={wbCaseId}
                onChange={(e) => setWbCaseId(e.target.value)}
                placeholder="目标案例编号（点击左侧行可自动填入）"
                className="h-9 w-full rounded-md border border-border px-3 text-sm"
              />
              <input
                type="text"
                value={wbPostIds}
                onChange={(e) => setWbPostIds(e.target.value)}
                placeholder="依据帖子 ID（选填，逗号分隔）"
                className="h-9 w-full rounded-md border border-border px-3 text-sm"
              />
              <textarea
                rows={3}
                value={wbConstraint}
                onChange={(e) => setWbConstraint(e.target.value)}
                placeholder="新增约束条文，例如：结尾避免使用感叹号反问，容易引发广告感"
                className="w-full rounded-md border border-border p-3 text-sm"
              />
              <input
                type="text"
                value={wbSummary}
                onChange={(e) => setWbSummary(e.target.value)}
                placeholder="复盘备注（选填）"
                className="h-9 w-full rounded-md border border-border px-3 text-sm"
              />
              <Button
                size="sm"
                className="w-full"
                onClick={() => void handleWritebackConclusion()}
                disabled={busyKey === "writeback"}
              >
                写回案例约束
              </Button>
            </div>
          </div>
        </section>
      )}

      {/* Slide-over Published Post Detail Drawer */}
      <Dialog.Root
        open={Boolean(activePost)}
        onOpenChange={(open) => {
          if (!open) setActivePost(null);
        }}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/35 backdrop-blur-xs" />
          <Dialog.Content className="fixed right-0 top-0 z-50 flex h-full w-full max-w-xl flex-col border-l border-border bg-white shadow-xl focus:outline-none">
            <div className="flex items-center justify-between border-b border-border px-5 py-4">
              <div>
                <Dialog.Title className="text-base font-bold text-foreground">
                  已发布帖子详情与走势
                </Dialog.Title>
                <Dialog.Description className="text-xs text-muted-foreground">
                  {activePost ? `${fmtHandle(activePost.account_handle)} · ${fmtDateTime(activePost.published_at)}` : ""}
                </Dialog.Description>
              </div>
              <Dialog.Close asChild>
                <button
                  type="button"
                  aria-label="关闭详情"
                  className="rounded-md p-1.5 text-muted-foreground hover:bg-muted"
                >
                  <X className="h-4 w-4" />
                </button>
              </Dialog.Close>
            </div>

            {activePost && (
              <div className="flex-1 space-y-5 overflow-y-auto p-5">
                <div className="rounded-md border border-border bg-slate-50 p-4">
                  <div className="mb-2 flex items-center gap-2">
                    <Badge tone={activePost.post_type === "PR贴" ? "pr" : "muted"}>
                      {activePost.post_type === "PR贴" ? "PR 贴" : "日常贴"}
                    </Badge>
                    {activePost.genre && (
                      <span className="text-xs text-muted-foreground">
                        {GENRE_LABELS[activePost.genre] ?? activePost.genre}
                      </span>
                    )}
                    {activePost.is_deleted && <Badge tone="danger">已删帖</Badge>}
                  </div>
                  <p className="whitespace-pre-wrap text-sm leading-relaxed text-foreground">
                    {activePost.body}
                  </p>
                </div>

                {/* D1/D3/D7 Snapshot Curve */}
                <div className="rounded-md border border-border p-4">
                  <h3 className="mb-2 text-sm font-bold text-foreground">多帖龄回流曲线（D1 / D3 / D7）</h3>
                  {activePost.snapshots.length === 0 ? (
                    <p className="text-xs text-muted-foreground">暂无快照记录，可点击页面顶部「拉取最新指标」。</p>
                  ) : (
                    <div className="h-44 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart
                          data={activePost.snapshots.map((s) => ({
                            age: `D${s.post_age_days}`,
                            views: s.views ?? 0,
                            engagement: s.engagement,
                          }))}
                        >
                          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                          <XAxis dataKey="age" tick={{ fontSize: 12 }} />
                          <YAxis tick={{ fontSize: 12 }} />
                          <Tooltip content={<ChartTooltip />} />
                          <Line type="monotone" dataKey="views" name="浏览量" stroke="#4f46e5" strokeWidth={2} />
                          <Line type="monotone" dataKey="engagement" name="互动量" stroke="#10b981" strokeWidth={2} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </div>

                {/* Jump to Inbox */}
                <div className="flex items-center justify-between rounded-md border border-border bg-primary/5 p-3.5 text-sm">
                  <span>
                    待回复评论：<strong className="font-mono">{activePost.pending_comments_count}</strong> 条
                    {activePost.skepticism_comments_count > 0 && (
                      <span className="ml-2 text-rose-600">
                        （含 {activePost.skepticism_comments_count} 条质疑）
                      </span>
                    )}
                  </span>
                  <Link
                    href="/inbox"
                    className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                  >
                    去收件箱处理 <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                  </Link>
                </div>

                {/* Safe Delete Published Post */}
                {!activePost.is_deleted && (
                  <div className="space-y-2.5 rounded-md border border-rose-200 bg-rose-50/50 p-4">
                    <h3 className="flex items-center gap-1.5 text-sm font-bold text-rose-900">
                      <AlertTriangle className="h-4 w-4 text-rose-600" aria-hidden="true" />
                      风险操作：删除已发布帖子
                    </h3>
                    <p className="text-xs text-rose-800">
                      删除后将在平台移除原帖，并在账号记忆中标为已删帖以防重复发布。
                    </p>
                    <input
                      type="text"
                      value={deleteReason}
                      onChange={(e) => setDeleteReason(e.target.value)}
                      placeholder="必填：请输入删帖原因（至少 2 个字）"
                      className="h-9 w-full rounded-md border border-rose-200 bg-white px-3 text-sm"
                    />
                    <Button
                      variant="destructive"
                      size="sm"
                      disabled={deleteReason.trim().length < 2}
                      onClick={() => setConfirmDeletePost(activePost)}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      删除此帖子
                    </Button>
                  </div>
                )}
              </div>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      {/* Confirm Dialogs */}
      <ConfirmDialog
        open={Boolean(confirmDeletePost)}
        onOpenChange={(open) => {
          if (!open) setConfirmDeletePost(null);
        }}
        title="确认删除这条已发布帖子？"
        description={`删帖原因：「${deleteReason}」。此操作不可撤销，系统会同步标记对应历史记忆为已删除。`}
        confirmLabel="确认删除"
        tone="danger"
        onConfirm={() => void handleDeletePostConfirm()}
      />

      <ConfirmDialog
        open={Boolean(confirmDeleteMem)}
        onOpenChange={(open) => {
          if (!open) setConfirmDeleteMem(null);
        }}
        title="将此记忆标记为已删除？"
        description="标记后该记忆仍会参与草稿人设矛盾检测，以防止后续发帖出现前后矛盾。"
        confirmLabel="确认标记"
        tone="danger"
        onConfirm={() => void handleConfirmDeleteMemory()}
      />
    </main>
  );
}
