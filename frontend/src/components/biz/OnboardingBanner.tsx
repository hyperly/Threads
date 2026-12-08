"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Circle, Rocket, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { fetchOnboardingStatus } from "@/lib/api";
import { useLocale } from "@/lib/i18n/locale";

const STEP_ROUTES: Record<string, { href: string; labelEn: string }> = {
  brand_ready: { href: "/brand", labelEn: "Configure first Brand Pack" },
  persona_ready: { href: "/personas", labelEn: "Create writing Persona" },
  account_connected: { href: "/settings/accounts", labelEn: "Connect Threads account (OAuth)" },
  first_post_published: { href: "/studio", labelEn: "Publish your first post" },
};

export function OnboardingBanner() {
  const { t } = useLocale();
  const [dismissed, setDismissed] = useState(false);

  const { data } = useQuery({
    queryKey: ["onboarding-status"],
    queryFn: () => fetchOnboardingStatus(),
    staleTime: 30_000,
    retry: false,
  });

  if (dismissed || !data || data.completed_steps >= data.total_steps) {
    return null;
  }

  const pct = Math.round((data.completed_steps / Math.max(1, data.total_steps)) * 100);

  return (
    <section className="rounded-lg border border-primary/25 bg-primary/5 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-md bg-primary/15 text-primary">
            <Rocket className="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-bold text-foreground">
                {t("新手上线引导清单", "Workspace Onboarding Checklist")}
              </h2>
              <Badge tone="info" className="text-[11px]">
                {data.completed_steps} / {data.total_steps} ({pct}%)
              </Badge>
            </div>
            <p className="text-xs text-muted-foreground">
              {t(
                "完成以下 4 步即可跑通「品牌建档 → 人设配置 → Threads 授权 → 首次发帖」全链路",
                "Complete these 4 steps to go from brand setup to your first published Threads post.",
              )}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setDismissed(true)}
          aria-label={t("暂时隐藏", "Dismiss")}
          className="rounded p-1 text-muted-foreground transition hover:bg-muted hover:text-foreground"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-muted">
        <div
          className="h-full rounded-full bg-primary transition-all duration-300"
          style={{ width: `${pct}%` }}
        />
      </div>

      <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {data.steps.map((step) => {
          const meta = STEP_ROUTES[step.key] ?? { href: "/", labelEn: step.label };
          const isNext = !step.done && data.next_step === step.key;
          return (
            <Link
              key={step.key}
              href={meta.href}
              className={`flex items-center justify-between rounded-md border px-3 py-2 text-xs transition ${
                step.done
                  ? "border-emerald-200/80 bg-emerald-50/50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-300"
                  : isNext
                    ? "border-primary bg-card font-semibold text-foreground shadow-xs hover:bg-muted/50"
                    : "border-border bg-card/80 text-muted-foreground hover:bg-card hover:text-foreground"
              }`}
            >
              <span className="flex min-w-0 items-center gap-2">
                {step.done ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
                ) : (
                  <Circle
                    className={`h-4 w-4 shrink-0 ${isNext ? "text-primary" : "text-muted-foreground/60"}`}
                    aria-hidden="true"
                  />
                )}
                <span className="truncate">{t(step.label, meta.labelEn)}</span>
              </span>
              {!step.done && <ArrowRight className="h-3.5 w-3.5 shrink-0 opacity-70" aria-hidden="true" />}
            </Link>
          );
        })}
      </div>
    </section>
  );
}
