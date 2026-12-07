"use client";

import { cn } from "@/lib/utils";

export function ScoreMeter({
  label,
  score,
  max = 100,
  threshold = 40,
  lowerIsBetter = true,
  className,
}: {
  label?: string;
  score: number;
  max?: number;
  threshold?: number;
  lowerIsBetter?: boolean;
  className?: string;
}) {
  const clamped = Math.max(0, Math.min(max, Math.round(score)));
  const pct = (clamped / max) * 100;
  const thresholdPct = (threshold / max) * 100;
  const isDanger = lowerIsBetter ? clamped > threshold : clamped < threshold;
  const isWarning = lowerIsBetter
    ? clamped > threshold * 0.7 && clamped <= threshold
    : clamped >= threshold && clamped < threshold * 1.25;

  const barColor = isDanger ? "bg-danger" : isWarning ? "bg-warning" : "bg-success";
  const textColor = isDanger ? "text-danger" : isWarning ? "text-amber-700" : "text-emerald-700";

  return (
    <div className={cn("space-y-1", className)}>
      {label && (
        <div className="flex items-center justify-between text-xs">
          <span className="font-medium text-muted-foreground">{label}</span>
          <span className={cn("font-mono font-bold", textColor)}>
            {clamped} / {max}
          </span>
        </div>
      )}
      <div className="relative h-2 w-full overflow-hidden rounded-full bg-muted">
        <div className={cn("h-full rounded-full transition-all", barColor)} style={{ width: `${pct}%` }} />
        <div
          title={`警戒阈值：${threshold}`}
          className="absolute top-0 h-full w-0.5 bg-slate-900/50"
          style={{ left: `${thresholdPct}%` }}
        />
      </div>
    </div>
  );
}
