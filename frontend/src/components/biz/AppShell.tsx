"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import {
  BarChart3,
  BookMarked,
  BookOpen,
  Building2,
  CalendarClock,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  Cpu,
  CreditCard,
  FileStack,
  Inbox,
  Languages,
  LayoutDashboard,
  Menu,
  MessageSquareQuote,
  Moon,
  PenSquare,
  Plug,
  Rocket,
  ScrollText,
  Search,
  ShieldAlert,
  Sparkles,
  Sun,
  Tag,
  TrendingUp,
  UserCheck,
  UserCog,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import { AuthGate } from "@/components/biz/AuthGate";
import { EnvModeBadge } from "@/components/biz/EnvModeBadge";
import { NotificationCenter } from "@/components/biz/NotificationCenter";
import { UserMenu } from "@/components/biz/UserMenu";
import { WorkspaceSwitcher } from "@/components/biz/WorkspaceSwitcher";
import { fetchAuthStatus } from "@/lib/api";
import { useLocale } from "@/lib/i18n/locale";
import { useTheme } from "@/lib/theme/theme";
import { cn } from "@/lib/utils";

export interface NavItem {
  href: string;
  label: string;
  labelEn: string;
  desc: string;
  descEn: string;
  icon: LucideIcon;
  keywords?: string[];
}

export interface NavGroup {
  title: string;
  titleEn: string;
  items: NavItem[];
}

export const NAV_GROUPS: NavGroup[] = [
  {
    title: "工作台",
    titleEn: "Workspace",
    items: [
      { href: "/", label: "今日概览", labelEn: "Overview", desc: "待办事项、告警与本周数据概览", descEn: "Today's tasks, alerts & trends", icon: LayoutDashboard, keywords: ["overview", "首页", "总览"] },
      { href: "/review", label: "待审核", labelEn: "Review Desk", desc: "预览成稿、质检核对与排期放行", descEn: "Preview drafts, QC checks & approve", icon: CheckSquare, keywords: ["review", "审核台", "审批"] },
      { href: "/schedule", label: "排期日历", labelEn: "Schedule", desc: "分账号时区泳道与定时发布管理", descEn: "Per-account timezone calendar", icon: CalendarClock, keywords: ["publish", "schedule", "排期", "日历"] },
      { href: "/inbox", label: "互动收件箱", labelEn: "Inbox", desc: "已发帖评论同步、质疑标记与回复审批", descEn: "Comments, skepticism & replies", icon: Inbox, keywords: ["inbox", "评论", "互动", "回复"] },
    ],
  },
  {
    title: "内容生产",
    titleEn: "Production",
    items: [
      { href: "/studio", label: "创作", labelEn: "Studio", desc: "选题、组装参考元素与多版本对比生成", descEn: "Compose & compare multi-variants", icon: PenSquare, keywords: ["studio", "工作台", "生成", "创作"] },
      { href: "/autopilot", label: "日常贴自动发", labelEn: "Daily Autopilot", desc: "独立日常贴模块：按人设与热点自动排产、防自相矛盾、人工可随时精修兜底", descEn: "Standalone daily-life autopilot with persona consistency, hot topics & human rescue", icon: Sparkles, keywords: ["autopilot", "daily", "日常", "日常贴", "热点", "自动发"] },
      { href: "/drafts", label: "稿件库", labelEn: "Drafts", desc: "全部候选稿件检索（待审 / 需修改 / 已通过 / 已打回）", descEn: "All candidate drafts & statuses", icon: FileStack, keywords: ["drafts", "稿件", "候选", "历史"] },
    ],
  },
  {
    title: "数据",
    titleEn: "Analytics",
    items: [
      { href: "/insights/posts", label: "帖子表现", labelEn: "Posts", desc: "已发帖子浏览、互动率与相对中位数复盘", descEn: "Post views, engagement & median ratio", icon: BarChart3, keywords: ["analytics", "insights", "posts", "帖子", "数据"] },
      { href: "/insights/growth", label: "粉丝增长", labelEn: "Growth", desc: "每日粉丝快照与涨粉趋势曲线", descEn: "Follower growth & daily deltas", icon: TrendingUp, keywords: ["followers", "growth", "粉丝", "涨粉"] },
      { href: "/insights/elements", label: "元素复盘", labelEn: "Elements", desc: "参考元素效果对比与复盘结论写回", descEn: "Element performance & writebacks", icon: BookMarked, keywords: ["elements", "复盘", "元素"] },
    ],
  },
  {
    title: "素材与规则",
    titleEn: "Library & Rules",
    items: [
      { href: "/library/cases", label: "案例库", labelEn: "Case Library", desc: "参考案例、引用记录、准入与批量更新", descEn: "Reference cases, usages & import", icon: BookOpen, keywords: ["cases", "案例", "素材"] },
      { href: "/library/insertions", label: "植入语料", labelEn: "Insertions", desc: "自然隐晦称呼、禁止句式、禁用话术与质疑词", descEn: "Aliases, banned phrases & skepticism words", icon: MessageSquareQuote, keywords: ["insertions", "语料", "植入", "禁用词"] },
      { href: "/personas", label: "人设", labelEn: "Personas", desc: "写作人设、语气风格与 PR 占比上限", descEn: "Voices, styles & PR ratio caps", icon: Users, keywords: ["persona", "人设"] },
      { href: "/brand", label: "品牌与市场", labelEn: "Brand & Market", desc: "品牌包、市场包、合规红线与版本回退", descEn: "Brand packs, markets & versions", icon: Tag, keywords: ["brand", "market", "品牌", "市场"] },
    ],
  },
  {
    title: "设置",
    titleEn: "Settings",
    items: [
      { href: "/settings/accounts", label: "Threads 账号", labelEn: "Accounts", desc: "账号授权令牌、时区与默认发布窗口", descEn: "OAuth tokens, timezones & windows", icon: UserCheck, keywords: ["accounts", "账号", "token"] },
      { href: "/settings/organization", label: "组织与合规", labelEn: "Organization", desc: "演练保护、四眼审核、BYO Meta App、API Key 与数据导出", descEn: "Governance, four-eyes, API keys, invites & compliance", icon: Building2, keywords: ["organization", "governance", "api-keys", "invitations", "four-eyes", "组织", "合规", "密钥", "邀请"] },
      { href: "/settings/llm", label: "LLM 网关与提示词", labelEn: "LLM Gateway", desc: "多厂商合规路由、BYOK 密钥、Token 计量与提示词版本", descEn: "Providers, BYOK keys, token metering & prompt versions", icon: Cpu, keywords: ["llm", "byok", "openai", "anthropic", "deepseek", "prompt", "模型", "网关", "提示词"] },
      { href: "/settings/members", label: "成员与权限", labelEn: "Members & Roles", desc: "团队成员账号、RBAC 角色分配与启停", descEn: "Team members, RBAC roles & passwords", icon: UserCog, keywords: ["members", "users", "rbac", "成员", "权限"] },
      { href: "/settings/integrations", label: "集成与诊断", labelEn: "Integrations", desc: "Meta 应用凭据、保活诊断与审计日志", descEn: "Meta credentials & diagnostics", icon: Plug, keywords: ["test-api", "meta", "诊断", "集成"] },
      { href: "/settings/billing", label: "套餐与用量", labelEn: "Billing & Quotas", desc: "LLM 生成额度、账号上限、发帖用量与套餐升级", descEn: "Plan tiers, LLM & publish quotas", icon: CreditCard, keywords: ["billing", "plan", "quota", "套餐", "用量", "额度"] },
      { href: "/settings/audit", label: "审计日志", labelEn: "Audit Logs", desc: "全站案例、品牌、发帖、诊断与成员操作审计", descEn: "Cross-module operation audit trail", icon: ScrollText, keywords: ["audit", "logs", "审计", "日志"] },
      { href: "/register", label: "注册与邀请入驻", labelEn: "Sign Up & Invite", desc: "自助开通新租户（14 天试用）或凭邀请令牌加入工作区", descEn: "Self-register new tenant or accept team invite", icon: Rocket, keywords: ["register", "signup", "invite", "onboarding", "注册", "邀请"] },
      { href: "/platform", label: "平台运营后台", labelEn: "Platform Ops", desc: "独立鉴权：全局急停开关、租户启停、任务重试与指标监控", descEn: "Isolated ops console: kill switch, tenants, jobs & metrics", icon: ShieldAlert, keywords: ["platform", "ops", "kill-switch", "metrics", "平台", "急停", "监控"] },
    ],
  },
];

const MOBILE_BOTTOM_HREFS = ["/", "/review", "/schedule", "/inbox", "/studio"] as const;

const ALL_NAV_ITEMS: NavItem[] = NAV_GROUPS.flatMap((g) => g.items);

function isRouteActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { locale, toggleLocale, t } = useLocale();
  const { resolvedTheme, toggleTheme } = useTheme();
  const { data: auth } = useQuery({
    queryKey: ["auth-status"],
    queryFn: () => fetchAuthStatus(),
    staleTime: 60_000,
    retry: false,
  });
  const isAdmin = !auth?.auth_enabled || auth?.role === "admin" || auth?.role === "owner";
  const visibleGroups = React.useMemo(
    () => (isAdmin ? NAV_GROUPS : NAV_GROUPS.filter((g) => g.title !== "设置")),
    [isAdmin],
  );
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
        item.labelEn.toLowerCase().includes(q) ||
        item.desc.toLowerCase().includes(q) ||
        item.descEn.toLowerCase().includes(q) ||
        item.href.toLowerCase().includes(q) ||
        (item.keywords || []).some((k) => k.toLowerCase().includes(q)),
    );
  }, [query]);

  const mobileBottomItems = React.useMemo(
    () =>
      MOBILE_BOTTOM_HREFS.map((href) => ALL_NAV_ITEMS.find((i) => i.href === href)).filter(
        (x): x is NavItem => Boolean(x),
      ),
    [],
  );

  const renderNavList = (isCollapsed: boolean) => (
    <nav aria-label={t("主导航", "Main navigation")} className="flex-1 space-y-5 overflow-y-auto px-2.5 py-4">
      {visibleGroups.map((group) => (
        <div key={group.title}>
          {!isCollapsed && (
            <div className="mb-1.5 px-2.5 text-xs font-semibold tracking-wide text-slate-400">
              {t(group.title, group.titleEn)}
            </div>
          )}
          <ul className="space-y-0.5">
            {group.items.map((item) => {
              const Icon = item.icon;
              const active = isRouteActive(pathname, item.href);
              const label = t(item.label, item.labelEn);
              const desc = t(item.desc, item.descEn);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    title={isCollapsed ? `${label} — ${desc}` : desc}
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
                    {!isCollapsed && <span className="truncate">{label}</span>}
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
      <AuthGate />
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
              <WorkspaceSwitcher />
              {activeItem && (
                <span className="truncate text-sm font-semibold text-foreground">
                  {t(activeItem.label, activeItem.labelEn)}
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setSearchOpen(true);
              }}
              aria-label={t("全局快速跳转", "Quick jump")}
              className="inline-flex items-center gap-2 rounded-md border border-border bg-muted/60 px-2.5 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground sm:px-3"
            >
              <Search className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">{t("快速跳转页面…", "Jump to page…")}</span>
              <kbd className="hidden rounded border border-border bg-white px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground md:inline">
                Ctrl K
              </kbd>
            </button>

            <button
              type="button"
              onClick={toggleTheme}
              title={
                resolvedTheme === "dark"
                  ? t("切换为浅色模式", "Switch to Light Mode")
                  : t("切换为暗色模式", "Switch to Dark Mode")
              }
              aria-label={t("切换明暗主题", "Toggle dark mode")}
              className="inline-flex items-center justify-center rounded-md border border-border bg-white p-1.5 text-muted-foreground transition hover:bg-muted hover:text-foreground"
            >
              {resolvedTheme === "dark" ? (
                <Sun className="h-3.5 w-3.5 text-amber-400" aria-hidden="true" />
              ) : (
                <Moon className="h-3.5 w-3.5" aria-hidden="true" />
              )}
            </button>

            <button
              type="button"
              onClick={toggleLocale}
              title={t("切换为英文导航", "Switch to Chinese")}
              aria-label={t("切换语言", "Toggle language")}
              className="inline-flex items-center gap-1 rounded-md border border-border bg-white px-2 py-1.5 text-xs font-medium text-muted-foreground transition hover:bg-muted hover:text-foreground"
            >
              <Languages className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="font-mono">{locale === "zh-CN" ? "EN" : "中文"}</span>
            </button>

            <NotificationCenter />
            <EnvModeBadge />
            <UserMenu />
          </div>
        </header>

        {/* Unified Content Container (padded at bottom for mobile quick nav) */}
        <div className="mx-auto w-full max-w-[1440px] flex-1 pb-16 lg:pb-0">{children}</div>
      </div>

      {/* Mobile Bottom Navigation Bar (< lg) */}
      <nav
        aria-label={t("移动端快捷导航", "Mobile quick navigation")}
        className="fixed inset-x-0 bottom-0 z-30 flex items-center justify-around border-t border-border bg-white/95 px-1 py-1.5 backdrop-blur lg:hidden"
      >
        {mobileBottomItems.map((item) => {
          const Icon = item.icon;
          const active = isRouteActive(pathname, item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex min-w-[56px] flex-col items-center gap-0.5 rounded-md px-2 py-1 text-[11px] font-medium transition",
                active ? "text-primary font-semibold" : "text-muted-foreground hover:text-foreground",
              )}
            >
              <Icon className={cn("h-5 w-5", active && "text-primary")} aria-hidden="true" />
              <span className="truncate">{t(item.label, item.labelEn)}</span>
            </Link>
          );
        })}
      </nav>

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
