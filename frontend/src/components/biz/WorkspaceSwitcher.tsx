"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { Building2, Check, ChevronDown, Layers, Plus, Settings2, X } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  createWorkspace,
  fetchAuthStatus,
  fetchBrands,
  fetchWorkspaces,
  switchWorkspace,
} from "@/lib/api";
import { setClientActiveWorkspaceId } from "@/lib/api/client";
import { errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";
import { useWorkspace } from "@/lib/workspace/workspace";

export function WorkspaceSwitcher() {
  const queryClient = useQueryClient();
  const { activeBrandId, setActiveBrandId } = useWorkspace();
  const { t } = useLocale();
  const [createOpen, setCreateOpen] = useState(false);
  const [wsName, setWsName] = useState("");
  const [wsSlug, setWsSlug] = useState("");
  const [creating, setCreating] = useState(false);
  const [switchingId, setSwitchingId] = useState<string | null>(null);

  const { data: auth } = useQuery({
    queryKey: ["auth-status"],
    queryFn: () => fetchAuthStatus(),
    staleTime: 60_000,
    retry: false,
  });

  const { data: workspaces = [] } = useQuery({
    queryKey: ["workspaces"],
    queryFn: () => fetchWorkspaces(),
    staleTime: 60_000,
    retry: false,
  });

  const { data: brands = [] } = useQuery({
    queryKey: ["brands"],
    queryFn: () => fetchBrands(),
    staleTime: 60_000,
    retry: false,
  });

  useEffect(() => {
    if (brands.length > 0 && (!activeBrandId || !brands.some((b) => b.brand_id === activeBrandId))) {
      setActiveBrandId(brands[0].brand_id);
    }
  }, [brands, activeBrandId, setActiveBrandId]);

  const activeWorkspace = workspaces.find((w) => w.is_current) ?? workspaces[0] ?? null;
  const activeBrand = brands.find((b) => b.brand_id === activeBrandId) ?? brands[0] ?? null;
  const canCreateWorkspace =
    !auth?.auth_enabled || auth?.role === "owner" || auth?.role === "admin";

  const handleSwitchWorkspace = async (workspaceId: string, name: string) => {
    if (workspaceId === activeWorkspace?.id) return;
    setSwitchingId(workspaceId);
    try {
      await switchWorkspace(workspaceId);
      setClientActiveWorkspaceId(workspaceId);
      setActiveBrandId("");
      await queryClient.invalidateQueries();
      toast.success(t(`已切换至工作区「${name}」`, `Switched to workspace "${name}"`));
    } catch (err) {
      toast.error(t(`切换工作区失败：${errorMessage(err)}`, `Switch failed: ${errorMessage(err)}`));
    } finally {
      setSwitchingId(null);
    }
  };

  const handleCreateWorkspace = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedName = wsName.trim();
    const trimmedSlug = wsSlug
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9\-_]+/g, "-")
      .replace(/^-+|-+$/g, "");
    if (!trimmedName || trimmedSlug.length < 2) {
      toast.error(t("请填写工作区名称和至少 2 位的英文标识", "Provide a name and slug (2+ chars)"));
      return;
    }
    setCreating(true);
    try {
      const created = await createWorkspace({ name: trimmedName, slug: trimmedSlug });
      setWsName("");
      setWsSlug("");
      setCreateOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["workspaces"] });
      toast.success(t(`已创建工作区「${created.name}」`, `Created workspace "${created.name}"`));
    } catch (err) {
      toast.error(t(`创建失败：${errorMessage(err)}`, `Create failed: ${errorMessage(err)}`));
    } finally {
      setCreating(false);
    }
  };

  const triggerLabel = activeBrand
    ? `${activeWorkspace ? `${activeWorkspace.name} / ` : ""}${activeBrand.name} · ${activeBrand.market}`
    : activeWorkspace
      ? activeWorkspace.name
      : t("未配置工作区", "Workspace");

  return (
    <>
      <DropdownMenu.Root>
        <DropdownMenu.Trigger asChild>
          <button
            type="button"
            aria-label={t("切换工作区与品牌", "Switch workspace and brand")}
            className="hidden items-center gap-1.5 rounded-md border border-border bg-muted/70 px-2.5 py-1 text-xs font-semibold text-foreground transition hover:bg-muted sm:inline-flex"
          >
            <Layers className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
            <span className="max-w-[190px] truncate">{triggerLabel}</span>
            <ChevronDown className="h-3 w-3 text-muted-foreground" aria-hidden="true" />
          </button>
        </DropdownMenu.Trigger>

        <DropdownMenu.Portal>
          <DropdownMenu.Content
            align="start"
            sideOffset={6}
            className="z-[60] w-72 rounded-lg border border-border bg-card p-1.5 text-card-foreground shadow-lg"
          >
            <div className="flex items-center justify-between px-2.5 py-1.5 text-xs font-semibold text-muted-foreground">
              <span className="inline-flex items-center gap-1.5">
                <Building2 className="h-3.5 w-3.5" aria-hidden="true" />
                {t("租户工作区（隔离空间）", "Tenant Workspaces")}
              </span>
              {canCreateWorkspace && (
                <button
                  type="button"
                  onClick={() => setCreateOpen(true)}
                  className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[11px] font-medium text-primary hover:bg-primary/10"
                >
                  <Plus className="h-3 w-3" aria-hidden="true" />
                  {t("新建", "New")}
                </button>
              )}
            </div>

            {workspaces.length === 0 ? (
              <div className="px-2.5 py-2 text-xs text-muted-foreground">
                {t("默认工作区", "Default workspace")}
              </div>
            ) : (
              workspaces.map((ws) => (
                <DropdownMenu.Item
                  key={ws.id}
                  disabled={switchingId === ws.id}
                  onSelect={() => void handleSwitchWorkspace(ws.id, ws.name)}
                  className="flex cursor-pointer items-center justify-between rounded-md px-2.5 py-2 text-xs outline-none hover:bg-muted focus:bg-muted"
                >
                  <div className="min-w-0">
                    <p className="truncate font-semibold text-foreground">{ws.name}</p>
                    <p className="truncate font-mono text-[11px] text-muted-foreground">
                      {ws.slug} · {ws.role}
                    </p>
                  </div>
                  {ws.is_current && <Check className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />}
                </DropdownMenu.Item>
              ))
            )}

            <DropdownMenu.Separator className="my-1.5 h-px bg-border" />

            <div className="px-2.5 py-1.5 text-xs font-semibold text-muted-foreground">
              {t("当前工作区品牌包", "Workspace Brands")}
            </div>

            {brands.length === 0 ? (
              <div className="px-2.5 py-2 text-xs text-muted-foreground">
                {t("暂无品牌包，请前往品牌与市场创建", "No brands yet")}
              </div>
            ) : (
              brands.map((b) => {
                const selected = b.brand_id === activeBrand?.brand_id;
                return (
                  <DropdownMenu.Item
                    key={b.brand_id}
                    onSelect={() => {
                      setActiveBrandId(b.brand_id);
                      toast.success(
                        t(
                          `已切换当前品牌至 ${b.name} (${b.market})`,
                          `Switched brand to ${b.name} (${b.market})`,
                        ),
                      );
                    }}
                    className="flex cursor-pointer items-center justify-between rounded-md px-2.5 py-2 text-xs outline-none hover:bg-muted focus:bg-muted"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-foreground">{b.name}</p>
                      <p className="truncate font-mono text-[11px] text-muted-foreground">
                        {b.brand_id} · {b.market} · v{b.version}
                      </p>
                    </div>
                    {selected && <Check className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />}
                  </DropdownMenu.Item>
                );
              })
            )}

            <DropdownMenu.Separator className="my-1.5 h-px bg-border" />
            <DropdownMenu.Item asChild>
              <Link
                href="/brand"
                className="flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-2 text-xs font-medium text-primary outline-none hover:bg-muted focus:bg-muted"
              >
                <Settings2 className="h-3.5 w-3.5" aria-hidden="true" />
                {t("管理品牌与市场配置", "Manage brands & markets")}
              </Link>
            </DropdownMenu.Item>
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>

      <Dialog.Root open={createOpen} onOpenChange={setCreateOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-[60] bg-slate-900/40 backdrop-blur-xs" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-[60] w-[92vw] max-w-sm -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-card p-5 text-card-foreground shadow-lg focus:outline-none">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <Dialog.Title className="text-base font-bold">
                {t("新建隔离工作区", "Create Workspace")}
              </Dialog.Title>
              <Dialog.Close asChild>
                <button
                  type="button"
                  aria-label={t("关闭", "Close")}
                  className="rounded p-1 text-muted-foreground hover:bg-muted"
                >
                  <X className="h-4 w-4" />
                </button>
              </Dialog.Close>
            </div>
            <form onSubmit={(e) => void handleCreateWorkspace(e)} className="mt-4 space-y-3 text-sm">
              <div>
                <label className="mb-1 block text-xs font-semibold">
                  {t("工作区名称", "Workspace Name")}
                </label>
                <input
                  value={wsName}
                  onChange={(e) => {
                    const v = e.target.value;
                    setWsName(v);
                    if (!wsSlug) {
                      const auto = v
                        .toLowerCase()
                        .replace(/[^a-z0-9]+/g, "-")
                        .replace(/^-+|-+$/g, "")
                        .slice(0, 32);
                      if (auto) setWsSlug(auto);
                    }
                  }}
                  placeholder={t("例如：北美品牌矩阵 / 客户 A", "e.g. North America Client A")}
                  className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold">
                  {t("工作区英文标识 (slug)", "Workspace Slug")}
                </label>
                <input
                  value={wsSlug}
                  onChange={(e) => setWsSlug(e.target.value)}
                  placeholder="client-a-us"
                  pattern="^[a-z0-9][a-z0-9\-_]*$"
                  className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-sm"
                  required
                />
              </div>
              <p className="text-xs text-muted-foreground">
                {t(
                  "每个工作区拥有完全独立的品牌包、Threads 账号、稿件库与发布排期。",
                  "Each workspace has isolated brands, accounts, drafts, and schedules.",
                )}
              </p>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                  {t("取消", "Cancel")}
                </Button>
                <Button type="submit" disabled={creating}>
                  {creating ? t("创建中…", "Creating…") : t("创建工作区", "Create")}
                </Button>
              </div>
            </form>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </>
  );
}
