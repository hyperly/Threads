"use client";

import * as React from "react";
import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import { HelpCircle } from "lucide-react";
import { cn } from "@/lib/utils";

export const TooltipProvider = TooltipPrimitive.Provider;

export function SimpleTooltip({
  content,
  children,
  side = "top",
}: {
  content?: string | null;
  children: React.ReactNode;
  side?: "top" | "bottom" | "left" | "right";
}) {
  if (!content) return <>{children}</>;
  return (
    <TooltipPrimitive.Root delayDuration={200}>
      <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
      <TooltipPrimitive.Portal>
        <TooltipPrimitive.Content
          side={side}
          sideOffset={6}
          className={cn(
            "z-50 max-w-xs rounded-sm bg-slate-900 px-2.5 py-1.5 text-xs leading-relaxed text-white shadow-md",
          )}
        >
          {content}
          <TooltipPrimitive.Arrow className="fill-slate-900" />
        </TooltipPrimitive.Content>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  );
}

export function TermHint({ label, hint }: { label: string; hint?: string }) {
  if (!hint) return <span>{label}</span>;
  return (
    <SimpleTooltip content={hint}>
      <span className="inline-flex cursor-help items-center gap-1 underline decoration-dotted underline-offset-4">
        {label}
        <HelpCircle className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
      </span>
    </SimpleTooltip>
  );
}
