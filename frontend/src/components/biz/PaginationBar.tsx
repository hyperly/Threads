"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useLocale } from "@/lib/i18n/locale";

export interface PaginationBarProps {
  total: number;
  offset: number;
  limit: number;
  onPageChange: (nextOffset: number) => void;
  onLimitChange?: (nextLimit: number) => void;
  pageSizeOptions?: number[];
  loading?: boolean;
}

export function PaginationBar({
  total,
  offset,
  limit,
  onPageChange,
  onLimitChange,
  pageSizeOptions = [20, 50, 100],
  loading = false,
}: PaginationBarProps) {
  const { t } = useLocale();
  const safeLimit = Math.max(1, limit);
  const currentPage = Math.floor(offset / safeLimit) + 1;
  const totalPages = Math.max(1, Math.ceil(total / safeLimit));
  const startIdx = total === 0 ? 0 : offset + 1;
  const endIdx = Math.min(total, offset + safeLimit);

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border bg-muted/30 px-4 py-2.5 text-xs text-muted-foreground">
      <div className="flex items-center gap-3">
        <span>
          {t(
            `显示第 ${startIdx}–${endIdx} 条，共 ${total} 条`,
            `Showing ${startIdx}–${endIdx} of ${total}`,
          )}
        </span>
        {onLimitChange && (
          <label className="inline-flex items-center gap-1.5">
            <span>{t("每页", "Per page")}</span>
            <select
              aria-label={t("每页条数", "Rows per page")}
              value={safeLimit}
              disabled={loading}
              onChange={(e) => onLimitChange(Number(e.target.value))}
              className="h-7 rounded border border-border bg-white px-2 font-mono text-xs text-foreground"
            >
              {pageSizeOptions.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      <div className="flex items-center gap-2">
        <span className="font-mono">
          {t(`第 ${currentPage} / ${totalPages} 页`, `Page ${currentPage} / ${totalPages}`)}
        </span>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={loading || currentPage <= 1}
          onClick={() => onPageChange(Math.max(0, offset - safeLimit))}
          aria-label={t("上一页", "Previous page")}
        >
          <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
          {t("上一页", "Prev")}
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={loading || currentPage >= totalPages}
          onClick={() => onPageChange(offset + safeLimit)}
          aria-label={t("下一页", "Next page")}
        >
          {t("下一页", "Next")}
          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}
