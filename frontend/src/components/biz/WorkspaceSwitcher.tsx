"use client";

import Link from "next/link";
import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { Check, ChevronDown, Layers, Settings2 } from "lucide-react";
import { toast } from "sonner";

import { fetchBrands } from "@/lib/api";
import { useLocale } from "@/lib/i18n/locale";
import { useWorkspace } from "@/lib/workspace/workspace";

export function WorkspaceSwitcher() {
  const { activeBrandId, setActiveBrandId } = useWorkspace();
  const { t } = useLocale();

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

  const activeBrand = brands.find((b) => b.brand_id === activeBrandId) ?? brands[0] ?? null;

  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          aria-label={t("切换品牌工作区", "Switch brand workspace")}
          className="hidden items-center gap-1.5 rounded-md border border-border bg-muted/70 px-2.5 py-1 text-xs font-semibold text-foreground transition hover:bg-muted sm:inline-flex"
        >
          <Layers className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
          <span className="max-w-[140px] truncate">
            {activeBrand ? `${activeBrand.name} · ${activeBrand.market}` : "Duet · US"}
          </span>
          <ChevronDown className="h-3 w-3 text-muted-foreground" aria-hidden="true" />
        </button>
      </DropdownMenu.Trigger>

      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={6}
          className="z-50 w-64 rounded-lg border border-border bg-white p-1.5 shadow-md"
        >
          <div className="px-2.5 py-1.5 text-xs font-semibold text-muted-foreground">
            {t("切换品牌工作区", "Switch Workspace")}
          </div>

          {brands.length === 0 ? (
            <div className="px-2.5 py-3 text-xs text-muted-foreground">
              {t("暂无品牌包", "No brands configured")}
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
                        `已切换当前工作区至 ${b.name} (${b.market})`,
                        `Switched workspace to ${b.name} (${b.market})`,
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
  );
}
