"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import * as Dialog from "@radix-ui/react-dialog";
import {
  BarChart3,
  BookOpen,
  CalendarClock,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  Inbox,
  LayoutDashboard,
  Menu,
  PenSquare,
  Plug,
  Search,
  Sparkles,
  Tag,
  UserCheck,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import { EnvModeBadge } from "@/components/biz/EnvModeBadge";
import { cn } from "@/lib/utils";

export interface NavItem {
  href: string;
  label: string;
  desc: string;
  icon: LucideIcon;
  keywords?: string[];
}

export interface NavGroup {
  title: string;
  items: NavItem[];
}

export const NAV_GROUPS: NavGroup[] = [
  {
    title: "工作台",
    items: [
      { href: "/", label: "今日概览", desc: "待办事项、告警与本周数据概览", icon: LayoutDashboard, keywords: ["overview", "首页", "总览"] },
      { href: "/review", label: "待审核", desc: "预览成稿、质检核对与排期放行", icon: CheckSquare, keywords: ["review", "审核台", "审批"] },
      { href: "/schedule", label: "排期日历", desc: "分账号时区泳道与定时发布管理", icon: CalendarClock, keywords: ["publish", "schedule", "排期", "日历"] },
      { href: "/inbox", label: "互动收件箱", desc: "已发帖评论同步、质疑标记与回复审批", icon: Inbox, keywords: ["inbox", "评论", "互动", "回复"] },
    ],
  },
  {
    title: "内容生产",
    items: [
      { href: "/studio", label: "创作", desc: "选题、组装参考元素与多版本对比生成", icon: PenSquare, keywords: ["studio", "工作台", "生成", "创作"] },
    ],
  },
  {
    title: "数据",
    items: [
      { href: "/insights", label: "数据与复盘", desc: "帖子表现、账号记忆、涨粉与元素复盘", icon: BarChart3, keywords: ["analytics", "insights", "复盘", "数据"] },
    ],
  },
  {
    title: "素材与规则",
    items: [
      { href: "/library/cases", label: "案例库", desc: "参考案例、引用记录、准入与批量更新", icon: BookOpen, keywords: ["cases", "案例", "素材"] },
      { href: "/personas", label: "人设", desc: "写作人设、语气风格与 PR 占比上限", icon: Users, keywords: ["persona", "人设"] },
      { href: "/brand", label: "品牌与市场", desc: "品牌包、市场包、合规红线与版本回退", icon: Tag, keywords: ["brand", "market", "品牌", "市场"] },
    ],
  },
  {
    title: "设置",
    items: [
      { href: "/settings/accounts", label: "Threads 账号", desc: "账号授权令牌、时区与默认发布窗口", icon: UserCheck, keywords: ["accounts", "账号", "token"] },
      { href: "/settings/integrations", label: "集成与诊断", desc: "Meta 应用凭据、保活诊断与审计日志", icon: Plug, keywords: ["test-api", "meta", "诊断", "集成"] },
    ],
  },
];

const ALL_NAV_ITEMS: NavItem[] = NAV_GROUPS.flatMap((g) => g.items);

function isRouteActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [collapsed, setCollapsed] = React.useState(false);
  const [mobileOpen, setMobileOpen] = React.useState(false);
  const [searchOpen, setSearchOpen] = React.useState(false);
  const [query, setQuery] = React.useState("");

  React.useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  React.useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  const activeItem = ALL_NAV_ITEMS.find((item) => isRouteActive(pathname, item.href));

  const filteredItems = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return ALL_NAV_ITEMS;
    return ALL_NAV_ITEMS.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.desc.toLowerCase().includes(q) ||
        item.href.toLowerCase().includes(q) ||
        (item.keywords || []).some((k) => k.toLowerCase().includes(q)),
    );
  }, [query]);

  const renderNavList = (isCollapsed: boolean) => (
    <nav aria-label="主导航" className="flex-1 space-y-5 overflow-y-auto px-2.5 py-4">
      {NAV_GROUPS.map((group) => (
        <div key={group.title}>
          {!isCollapsed && (
            <div className="mb-1.5 px-2.5 text-xs font-semibold tracking-wide text-slate-400">
              {group.title}
            </div>
          )}
          <ul className="space-y-0.5">
            {group.items.map((item) => {
              const Icon = item.icon;
              const active = isRouteActive(pathname, item.href);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    title={isCollapsed ? `${item.label} — ${item.desc}` : item.desc}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm font-medium transition-colors",
                      isCollapsed && "justify-center px-2",
                      active
                        ? "bg-primary text-primary-foreground shadow-sm"
                        : "text-slate-700 hover:bg-slate-100 hover:text-slate-900",
                    )}
                  >
                    <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    {!isCollapsed && <span className="truncate">{item.label}</span>}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      {/* Desktop Sidebar */}
      <aside
        className={cn(
          "sticky top-0 hidden h-screen shrink-0 flex-col border-r border-border bg-white transition-all duration-200 lg:flex",
          collapsed ? "w-16" : "w-56",
        )}
      >
        <div className={cn("flex h-14 items-center border-b border-border px-3", collapsed ? "justify-center" : "justify-between")}>
          <Link href="/" className="flex items-center gap-2 overflow-hidden">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary text-white shadow-sm">
              <Sparkles className="h-4 w-4" aria-hidden="true" />
            </span>
            {!collapsed && (
              <div className="min-w-0">
                <div className="truncate text-sm font-bold text-foreground">Threads 工作台</div>
                <div className="truncate text-xs text-muted-foreground">内容运营系统</div>
              </div>
            )}
          </Link>
          {!collapsed && (
            <button
              type="button"
              onClick={() => setCollapsed(true)}
              aria-label="折叠侧边栏"
              className="rounded-sm p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
          )}
        </div>

        {renderNavList(collapsed)}

        {collapsed && (
          <div className="border-t border-border p-2">
            <button
              type="button"
              onClick={() => setCollapsed(false)}
              aria-label="展开侧边栏"
              className="flex w-full items-center justify-center rounded-md p-2 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        )}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true" aria-label="移动端导航菜单">
          <div className="fixed inset-0 bg-slate-900/40" onClick={() => setMobileOpen(false)} />
          <div className="relative z-10 flex h-full w-64 flex-col bg-white shadow-md">
            <div className="flex h-14 items-center justify-between border-b border-border px-4">
              <span className="text-sm font-bold text-foreground">Threads 内容运营工作台</span>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="关闭菜单"
                className="rounded-sm p-1 text-muted-foreground hover:bg-muted"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {renderNavList(false)}
          </div>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Sticky Top Bar */}
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-border bg-white/95 px-4 backdrop-blur sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="打开导航菜单"
              className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex min-w-0 items-center gap-2">
              <span className="hidden rounded-sm border border-border bg-muted px-2 py-0.5 text-xs font-semibold text-foreground sm:inline-flex">
                Duet · US
              </span>
              {activeItem && (
                <span className="truncate text-sm font-semibold text-foreground">{activeItem.label}</span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setSearchOpen(true);
              }}
              aria-label="全局快速跳转"
              className="inline-flex items-center gap-2 rounded-md border border-border bg-muted/60 px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              <Search className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">快速跳转页面…</span>
              <kbd className="hidden rounded border border-border bg-white px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground md:inline">
                Ctrl K
              </kbd>
            </button>

            <EnvModeBadge />
          </div>
        </header>

        {/* Unified Content Container */}
        <div className="mx-auto w-full max-w-[1440px] flex-1">{children}</div>
      </div>

      {/* Quick Jump Command Palette (Ctrl+K / Cmd+K) */}
      <Dialog.Root open={searchOpen} onOpenChange={setSearchOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[1px]" />
          <Dialog.Content className="fixed left-1/2 top-[18%] z-50 w-[92vw] max-w-lg -translate-x-1/2 overflow-hidden rounded-lg border border-border bg-white shadow-md focus:outline-none">
            <Dialog.Title className="sr-only">快速跳转导航</Dialog.Title>
            <div className="flex items-center gap-2 border-b border-border px-4 py-3">
              <Search className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="输入页面名称或关键词（如 审核、排期、案例、人设）…"
                className="flex-1 bg-transparent text-sm text-foreground outline-none placeholder:text-muted-foreground"
              />
              <button
                type="button"
                onClick={() => setSearchOpen(false)}
                aria-label="关闭搜索"
                className="rounded-sm p-1 text-muted-foreground hover:bg-muted"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <ul className="max-h-80 overflow-y-auto p-2">
              {filteredItems.length === 0 ? (
                <li className="px-3 py-6 text-center text-sm text-muted-foreground">未找到匹配的页面</li>
              ) : (
                filteredItems.map((item) => {
                  const Icon = item.icon;
                  return (
                    <li key={item.href}>
                      <button
                        type="button"
                        onClick={() => {
                          setSearchOpen(false);
                          router.push(item.href);
                        }}
                        className="flex w-full items-center gap-3 rounded-md px-3 py-2.5 text-left transition-colors hover:bg-muted"
                      >
                        <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                        <div className="min-w-0 flex-1">
                          <div className="text-sm font-semibold text-foreground">{item.label}</div>
                          <div className="truncate text-xs text-muted-foreground">{item.desc}</div>
                        </div>
                        <span className="font-mono text-xs text-muted-foreground">{item.href}</span>
                      </button>
                    </li>
                  );
                })
              )}
            </ul>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}
