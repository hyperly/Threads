"use client";

import { useQuery } from "@tanstack/react-query";
import { Radio, ShieldCheck, WifiOff } from "lucide-react";
import { SimpleTooltip } from "@/components/ui/tooltip";
import { fetchRuntimeMode } from "@/lib/api";
import { useLocale } from "@/lib/i18n/locale";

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
  const { t } = useLocale();

  if (isLoading) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted px-2.5 py-1 text-xs text-muted-foreground">
        {t("检测模式…", "Checking…")}
      </span>
    );
  }

  if (isError || !data) {
    return (
      <SimpleTooltip content={t("无法获取后端运行模式，请检查后端服务状态", "Unable to reach backend runtime mode endpoint")}>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-warning/40 bg-warning/15 px-2.5 py-1 text-xs font-semibold text-amber-900">
          <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />
          {t("后端离线", "Offline")}
        </span>
      </SimpleTooltip>
    );
  }

  if (data.publish_dry_run) {
    return (
      <SimpleTooltip
        content={t(
          `当前为演练模式（THREADS_PUBLISH_DRY_RUN=true）：点击发布仅模拟走完流程，不会向真实 Threads 账号发帖。内容引擎：${data.llm_live ? "在线模型" : "离线规则"}`,
          `Dry-Run mode (THREADS_PUBLISH_DRY_RUN=true): publishing is simulated and never posts live. Engine: ${data.llm_live ? "Live LLM" : "Mock Rules"}`,
        )}
      >
        <span
          role="status"
          aria-label={t("当前处于演练模式", "Dry-run mode active")}
          className="inline-flex cursor-help items-center gap-1.5 rounded-full border border-success/30 bg-success/10 px-2.5 py-1 text-xs font-semibold text-emerald-800"
        >
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
          {t("演练模式", "Dry-Run")}
        </span>
      </SimpleTooltip>
    );
  }

  return (
    <SimpleTooltip
      content={t(
        `当前为真实发布模式（THREADS_PUBLISH_DRY_RUN=false）：通过并立即发布或到期排期将直接发到真实 Threads 账号！内容引擎：${data.llm_live ? "在线模型" : "离线规则"}`,
        `LIVE Publish mode (THREADS_PUBLISH_DRY_RUN=false): approving/publishing posts directly to live Threads! Engine: ${data.llm_live ? "Live LLM" : "Mock Rules"}`,
      )}
    >
      <span
        role="status"
        aria-label={t("当前处于真实发布模式", "Live publish mode active")}
        className="inline-flex cursor-help items-center gap-1.5 rounded-full border border-danger/40 bg-danger px-2.5 py-1 text-xs font-semibold text-white shadow-sm"
      >
        <Radio className="h-3.5 w-3.5 animate-pulse" aria-hidden="true" />
        {t("真实发布", "LIVE")}
      </span>
    </SimpleTooltip>
  );
}
