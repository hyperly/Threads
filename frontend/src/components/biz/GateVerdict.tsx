"use client";

import { AlertTriangle, CheckCircle2, ShieldAlert, XCircle } from "lucide-react";
import { ScoreMeter } from "@/components/biz/ScoreMeter";
import { TermHint } from "@/components/ui/tooltip";
import { TERMS } from "@/lib/dictionaries/terms";
import { cn } from "@/lib/utils";

export interface GateVerdictProps {
  gatePassed: boolean;
  needsProductCheck: boolean;
  personaOk: boolean;
  personaError?: string;
  memoryConflicts: Array<{ rule_id: string; message: string }>;
  aiScore100: number;
}

export function GateVerdict({
  gatePassed,
  needsProductCheck,
  personaOk,
  personaError,
  memoryConflicts,
  aiScore100,
}: GateVerdictProps) {
  const aiOk = aiScore100 <= 40;
  const memOk = memoryConflicts.length === 0;

  const verdictTone = !gatePassed ? "danger" : needsProductCheck ? "warning" : "success";

  return (
    <div className="space-y-3">
      {/* Top Verdict Banner */}
      <div
        className={cn(
          "flex items-center gap-2.5 rounded-md border px-3 py-2.5",
          verdictTone === "danger"
            ? "border-danger/30 bg-danger/10 text-rose-900"
            : verdictTone === "warning"
              ? "border-warning/35 bg-warning/15 text-amber-950"
              : "border-success/30 bg-success/10 text-emerald-900",
        )}
      >
        {verdictTone === "danger" ? (
          <ShieldAlert className="h-5 w-5 shrink-0 text-danger" aria-hidden="true" />
        ) : verdictTone === "warning" ? (
          <AlertTriangle className="h-5 w-5 shrink-0 text-amber-700" aria-hidden="true" />
        ) : (
          <CheckCircle2 className="h-5 w-5 shrink-0 text-success" aria-hidden="true" />
        )}
        <div className="min-w-0 flex-1">
          <div className="text-sm font-bold">
            {verdictTone === "danger"
              ? "结论：需修改后方可发布"
              : verdictTone === "warning"
                ? "结论：需人工核对产品功能"
                : "结论：自动质检通过，可排期发布"}
          </div>
        </div>
      </div>

      {/* 3 Core Checks */}
      <div className="space-y-2 rounded-md border border-border bg-muted/40 p-3 text-xs">
        <div className="flex items-center justify-between">
          <span className="flex items-center gap-1.5 font-medium text-foreground">
            {personaOk ? (
              <CheckCircle2 className="h-4 w-4 text-success" aria-hidden="true" />
            ) : (
              <XCircle className="h-4 w-4 text-danger" aria-hidden="true" />
            )}
            <TermHint label={TERMS.qg7.label} hint={TERMS.qg7.hint} />
          </span>
          <span className={cn("font-semibold", personaOk ? "text-emerald-700" : "text-danger")}>
            {personaOk ? "符合人设" : "不符"}
          </span>
        </div>

        <div className="flex items-center justify-between">
          <span className="flex items-center gap-1.5 font-medium text-foreground">
            {memOk ? (
              <CheckCircle2 className="h-4 w-4 text-success" aria-hidden="true" />
            ) : (
              <XCircle className="h-4 w-4 text-danger" aria-hidden="true" />
            )}
            <TermHint label={TERMS.mem4.label} hint={TERMS.mem4.hint} />
          </span>
          <span className={cn("font-semibold", memOk ? "text-emerald-700" : "text-danger")}>
            {memOk ? "无历史矛盾" : `${memoryConflicts.length} 处冲突`}
          </span>
        </div>

        <div className="space-y-1.5 pt-1">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 font-medium text-foreground">
              {aiOk ? (
                <CheckCircle2 className="h-4 w-4 text-success" aria-hidden="true" />
              ) : (
                <XCircle className="h-4 w-4 text-danger" aria-hidden="true" />
              )}
              <TermHint label={TERMS.qc1.label} hint={TERMS.qc1.hint} />
            </span>
            <span className={cn("font-mono font-bold", aiOk ? "text-emerald-700" : "text-danger")}>
              {aiScore100} / 100
            </span>
          </div>
          <ScoreMeter score={aiScore100} threshold={40} />
        </div>

        {!personaOk && personaError && (
          <p className="rounded-sm border border-danger/30 bg-danger/10 p-2 text-xs text-rose-900">
            <strong>人设冲突：</strong>
            {personaError}
          </p>
        )}
        {memoryConflicts.map((mc, idx) => (
          <p key={idx} className="rounded-sm border border-danger/30 bg-danger/10 p-2 text-xs text-rose-900">
            <strong>历史记忆冲突：</strong>
            {mc.message}
          </p>
        ))}
      </div>
    </div>
  );
}
