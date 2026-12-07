"use client";

import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold transition-colors",
  {
    variants: {
      tone: {
        default: "border-primary/20 bg-primary/10 text-primary",
        info: "border-info/25 bg-info/10 text-sky-800",
        success: "border-success/25 bg-success/10 text-emerald-800",
        warning: "border-warning/30 bg-warning/15 text-amber-900",
        danger: "border-danger/30 bg-danger/10 text-rose-800",
        muted: "border-border bg-muted text-muted-foreground",
        pr: "border-accent-pr/30 bg-accent-pr/10 text-purple-800",
      },
    },
    defaultVariants: {
      tone: "default",
    },
  },
);

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
