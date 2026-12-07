"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

function tokenizeWords(text: string): Array<{ word: string; norm: string; start: number; end: number }> {
  const tokens: Array<{ word: string; norm: string; start: number; end: number }> = [];
  const re = /[A-Za-z0-9']+|\p{Script=Han}/gu;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text)) !== null) {
    tokens.push({
      word: m[0],
      norm: m[0].toLowerCase(),
      start: m.index,
      end: m.index + m[0].length,
    });
  }
  return tokens;
}

/** 找出两段文本中连续 N 个及以上单词（默认 5-gram）完全重合的字符区间 */
function findOverlapSpans(sourceText: string, targetText: string, n = 5): {
  sourceSpans: Array<[number, number]>;
  targetSpans: Array<[number, number]>;
  overlapCount: number;
} {
  const srcTokens = tokenizeWords(sourceText);
  const tgtTokens = tokenizeWords(targetText);
  if (srcTokens.length < n || tgtTokens.length < n) {
    return { sourceSpans: [], targetSpans: [], overlapCount: 0 };
  }

  const tgtMap = new Map<string, number[]>();
  for (let i = 0; i <= tgtTokens.length - n; i++) {
    const key = tgtTokens
      .slice(i, i + n)
      .map((t) => t.norm)
      .join(" ");
    const arr = tgtMap.get(key) ?? [];
    arr.push(i);
    tgtMap.set(key, arr);
  }

  const srcIntervals: Array<[number, number]> = [];
  const tgtIntervals: Array<[number, number]> = [];
  const matchedKeys = new Set<string>();

  for (let i = 0; i <= srcTokens.length - n; i++) {
    const key = srcTokens
      .slice(i, i + n)
      .map((t) => t.norm)
      .join(" ");
    const tgtHits = tgtMap.get(key);
    if (tgtHits) {
      matchedKeys.add(key);
      srcIntervals.push([srcTokens[i].start, srcTokens[i + n - 1].end]);
      for (const ti of tgtHits) {
        tgtIntervals.push([tgtTokens[ti].start, tgtTokens[ti + n - 1].end]);
      }
    }
  }

  const merge = (intervals: Array<[number, number]>) => {
    if (intervals.length === 0) return [];
    const sorted = [...intervals].sort((a, b) => a[0] - b[0]);
    const merged: Array<[number, number]> = [sorted[0]];
    for (let i = 1; i < sorted.length; i++) {
      const last = merged[merged.length - 1];
      if (sorted[i][0] <= last[1]) {
        last[1] = Math.max(last[1], sorted[i][1]);
      } else {
        merged.push(sorted[i]);
      }
    }
    return merged;
  };

  return {
    sourceSpans: merge(srcIntervals),
    targetSpans: merge(tgtIntervals),
    overlapCount: matchedKeys.size,
  };
}

function renderWithSpans(text: string, spans: Array<[number, number]>, markClass: string) {
  if (!spans.length) return <>{text}</>;
  const parts: React.ReactNode[] = [];
  let cursor = 0;
  spans.forEach(([s, e], idx) => {
    if (s > cursor) parts.push(<span key={`t-${idx}`}>{text.slice(cursor, s)}</span>);
    parts.push(
      <mark key={`m-${idx}`} className={markClass}>
        {text.slice(s, e)}
      </mark>,
    );
    cursor = e;
  });
  if (cursor < text.length) parts.push(<span key="end">{text.slice(cursor)}</span>);
  return <>{parts}</>;
}

/** 轻量词级 LCS Diff，用于版本对比 */
function computeWordDiff(oldText: string, newText: string): Array<{ type: "same" | "del" | "add"; text: string }> {
  const a = oldText.split(/(\s+)/);
  const b = newText.split(/(\s+)/);
  const m = a.length;
  const n = b.length;
  if (m * n > 250_000) {
    return [
      { type: "del", text: oldText },
      { type: "add", text: newText },
    ];
  }
  const dp: number[][] = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const out: Array<{ type: "same" | "del" | "add"; text: string }> = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      out.push({ type: "same", text: a[i] });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      out.push({ type: "del", text: a[i] });
      i++;
    } else {
      out.push({ type: "add", text: b[j] });
      j++;
    }
  }
  while (i < m) out.push({ type: "del", text: a[i++] });
  while (j < n) out.push({ type: "add", text: b[j++] });
  return out;
}

export function OverlapDiffViewer({
  sourceLabel,
  sourceText,
  targetLabel,
  targetText,
  minWords = 5,
}: {
  sourceLabel: string;
  sourceText: string;
  targetLabel: string;
  targetText: string;
  minWords?: number;
}) {
  const { sourceSpans, targetSpans, overlapCount } = React.useMemo(
    () => findOverlapSpans(sourceText, targetText, minWords),
    [sourceText, targetText, minWords],
  );

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-xs">
        <span className="font-semibold text-foreground">参考原帖 vs 当前成稿（连续 {minWords} 词查重）</span>
        <span
          className={cn(
            "rounded-full px-2 py-0.5 font-semibold",
            overlapCount > 0 ? "bg-danger/10 text-danger" : "bg-success/10 text-emerald-800",
          )}
        >
          {overlapCount > 0 ? `发现 ${overlapCount} 处连续重合` : "无连续 5 词照搬"}
        </span>
      </div>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <div className="rounded-md border border-border bg-muted/40 p-3">
          <div className="mb-1 text-xs font-semibold text-muted-foreground">{sourceLabel}</div>
          <p className="whitespace-pre-wrap text-xs leading-relaxed text-foreground">
            {renderWithSpans(sourceText, sourceSpans, "rounded bg-rose-200/80 px-0.5 font-semibold text-rose-950")}
          </p>
        </div>
        <div className="rounded-md border border-border bg-white p-3">
          <div className="mb-1 text-xs font-semibold text-muted-foreground">{targetLabel}</div>
          <p className="whitespace-pre-wrap text-xs leading-relaxed text-foreground">
            {renderWithSpans(targetText, targetSpans, "rounded bg-rose-200/80 px-0.5 font-semibold text-rose-950")}
          </p>
        </div>
      </div>
    </div>
  );
}

export function VersionDiffViewer({
  oldLabel,
  oldText,
  newLabel,
  newText,
}: {
  oldLabel: string;
  oldText: string;
  newLabel: string;
  newText: string;
}) {
  const chunks = React.useMemo(() => computeWordDiff(oldText, newText), [oldText, newText]);
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>
          对比：<strong className="text-foreground">{oldLabel}</strong> →{" "}
          <strong className="text-foreground">{newLabel}</strong>
        </span>
        <span className="flex items-center gap-2">
          <span className="rounded bg-rose-100 px-1.5 py-0.5 text-rose-800 line-through">删去</span>
          <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-emerald-800">新增</span>
        </span>
      </div>
      <div className="whitespace-pre-wrap rounded-md border border-border bg-white p-3 text-xs leading-relaxed text-foreground">
        {chunks.map((c, idx) =>
          c.type === "same" ? (
            <span key={idx}>{c.text}</span>
          ) : c.type === "del" ? (
            <del key={idx} className="rounded bg-rose-100 px-0.5 text-rose-800">
              {c.text}
            </del>
          ) : (
            <ins key={idx} className="rounded bg-emerald-100 px-0.5 text-emerald-900 no-underline">
              {c.text}
            </ins>
          ),
        )}
      </div>
    </div>
  );
}
