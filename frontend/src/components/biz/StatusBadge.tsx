"use client";

import { Badge } from "@/components/ui/badge";
import { SimpleTooltip } from "@/components/ui/tooltip";
import { getStatusMeta, type StatusMeta } from "@/lib/dictionaries/status";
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
  const meta = getStatusMeta(dict, value);
  const Icon = meta.icon;
  const content = (
    <Badge tone={meta.tone} className={cn("whitespace-nowrap", className)}>
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{meta.label}</span>
    </Badge>
  );
  return meta.tooltip ? <SimpleTooltip content={meta.tooltip}>{content}</SimpleTooltip> : content;
}
