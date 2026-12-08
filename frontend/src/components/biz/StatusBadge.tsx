"use client";

import { Badge } from "@/components/ui/badge";
import { SimpleTooltip } from "@/components/ui/tooltip";
import { getStatusMeta, type StatusMeta } from "@/lib/dictionaries/status";
import { useLocale } from "@/lib/i18n/locale";
import { cn } from "@/lib/utils";

export function StatusBadge({
  dict,
  value,
  className,
}: {
  dict: Record<string, StatusMeta>;
  value: string | null | undefined;
  className?: string;
}) {
  const { locale } = useLocale();
  const meta = getStatusMeta(dict, value);
  const Icon = meta.icon;
  const label = locale === "en-US" && meta.labelEn ? meta.labelEn : meta.label;
  const tooltip = locale === "en-US" && meta.tooltipEn ? meta.tooltipEn : meta.tooltip;
  const content = (
    <Badge tone={meta.tone} className={cn("whitespace-nowrap", className)}>
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </Badge>
  );
  return tooltip ? <SimpleTooltip content={tooltip}>{content}</SimpleTooltip> : content;
}
