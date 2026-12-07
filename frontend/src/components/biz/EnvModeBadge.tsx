"use client";

import { useQuery } from "@tanstack/react-query";
import { Radio, ShieldCheck, WifiOff } from "lucide-react";
import { SimpleTooltip } from "@/components/ui/tooltip";
import { fetchRuntimeMode } from "@/lib/api";

export function useRuntimeMode() {
  return useQuery({
    queryKey: ["system", "runtime-mode"],
    queryFn: fetchRuntimeMode,
    staleTime: 60_000,
    retry: 1,
  });
}

export function EnvModeBadge() {
  const { data, isError, isLoading } = useRuntimeMode();

  if (isLoading) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted px-2.5 py-1 text-xs text-muted-foreground">
        检测模式…
      </span>
    );
  }

  if (isError || !data) {
    return (
      <SimpleTooltip content="无法获取后端运行模式，请检查后端服务状态">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-warning/40 bg-warning/15 px-2.5 py-1 text-xs font-semibold text-amber-900">
          <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />
          后端离线
        </span>
      </SimpleTooltip>
    );
  }

  if (data.publish_dry_run) {
    return (
      <SimpleTooltip
        content={`当前为演练模式（THREADS_PUBLISH_DRY_RUN=true）：点击发布仅模拟走完流程，不会向真实 Threads 账号发帖。内容引擎：${data.llm_live ? "在线模型" : "离线规则"}`}
      >
        <span
          role="status"
          aria-label="当前处于演练模式"
          className="inline-flex cursor-help items-center gap-1.5 rounded-full border border-success/30 bg-success/10 px-2.5 py-1 text-xs font-semibold text-emerald-800"
        >
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
          演练模式
        </span>
      </SimpleTooltip>
    );
  }

  return (
    <SimpleTooltip
      content={`当前为真实发布模式（THREADS_PUBLISH_DRY_RUN=false）：通过并立即发布或到期排期将直接发到真实 Threads 账号！内容引擎：${data.llm_live ? "在线模型" : "离线规则"}`}
    >
      <span
        role="status"
        aria-label="当前处于真实发布模式"
        className="inline-flex cursor-help items-center gap-1.5 rounded-full border border-danger/40 bg-danger px-2.5 py-1 text-xs font-semibold text-white shadow-sm"
      >
        <Radio className="h-3.5 w-3.5 animate-pulse" aria-hidden="true" />
        真实发布
      </span>
    </SimpleTooltip>
  );
}
