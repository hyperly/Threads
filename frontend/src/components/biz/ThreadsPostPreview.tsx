"use client";

import * as React from "react";
import { AlertTriangle, CheckCircle2, Heart, MessageCircle, MoreHorizontal, Pencil, Repeat2, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface ThreadsPostPreviewProps {
  handle: string;
  displayName?: string;
  avatarUrl?: string | null;
  body: string;
  renderedAssetUrl?: string | null;
  apiBase: string;
  isEditing: boolean;
  editedBody: string;
  onEditedBodyChange: (v: string) => void;
  onStartEdit: () => void;
  onCancelEdit: () => void;
  onSaveEdit: () => void;
  saving?: boolean;
  fitPoint?: string | null;
  charLimit?: number;
}

function getInitials(name: string): string {
  const clean = name.replace(/^@/, "").trim();
  return (clean.slice(0, 2) || "TH").toUpperCase();
}

export function ThreadsPostPreview({
  handle,
  displayName,
  avatarUrl,
  body,
  renderedAssetUrl,
  apiBase,
  isEditing,
  editedBody,
  onEditedBodyChange,
  onStartEdit,
  onCancelEdit,
  onSaveEdit,
  saving = false,
  fitPoint,
  charLimit = 500,
}: ThreadsPostPreviewProps) {
  const normalizedHandle = handle.startsWith("@") ? handle.slice(1) : handle;
  const activeLength = isEditing ? editedBody.length : body.length;
  const overLimit = activeLength > charLimit;

  return (
    <article
      aria-label="Threads 帖子预览"
      className="rounded-lg border border-border bg-white p-5 shadow-sm"
    >
      <div className="flex gap-3">
        {/* Left Avatar + Threads Thread Line */}
        <div className="flex flex-col items-center">
          {avatarUrl ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={avatarUrl}
              alt={normalizedHandle}
              className="h-10 w-10 rounded-full border border-border object-cover"
            />
          ) : (
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-slate-900 text-xs font-bold text-white">
              {getInitials(displayName || normalizedHandle)}
            </div>
          )}
          <div className="mt-2 w-0.5 flex-1 rounded-full bg-slate-200" />
        </div>

        {/* Right Post Body */}
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-1.5">
              <span className="truncate text-sm font-bold text-foreground">{normalizedHandle || "unassigned"}</span>
              {displayName && (
                <span className="hidden truncate text-xs text-muted-foreground sm:inline">· {displayName}</span>
              )}
              <span className="shrink-0 text-xs text-muted-foreground">· 刚刚</span>
            </div>
            <div className="flex items-center gap-1.5">
              {!isEditing && (
                <Button variant="ghost" size="sm" onClick={onStartEdit} title="快捷键 E">
                  <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                  编辑
                </Button>
              )}
              <MoreHorizontal className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            </div>
          </div>

          {fitPoint && (
            <div className="mt-2 inline-flex items-center gap-1.5 rounded-full border border-accent-pr/25 bg-accent-pr/10 px-2.5 py-0.5 text-xs text-purple-900">
              <span className="font-medium">契合点：</span>
              <strong>{fitPoint}</strong>
            </div>
          )}

          {/* Post Text or In-Place Editor */}
          <div className="mt-2.5">
            {isEditing ? (
              <div className="space-y-2.5">
                <label htmlFor="review-body-editor" className="sr-only">
                  编辑帖子正文
                </label>
                <textarea
                  id="review-body-editor"
                  autoFocus
                  rows={7}
                  value={editedBody}
                  onChange={(e) => onEditedBodyChange(e.target.value)}
                  className={cn(
                    "w-full rounded-md border bg-white p-3 text-[15px] leading-relaxed text-foreground focus:outline-none focus:ring-2",
                    overLimit
                      ? "border-danger focus:ring-danger/40"
                      : "border-primary focus:ring-primary/30",
                  )}
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span
                    className={cn(
                      "inline-flex items-center gap-1 font-mono text-xs font-semibold",
                      overLimit ? "text-danger" : "text-muted-foreground",
                    )}
                  >
                    {overLimit ? (
                      <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                    ) : (
                      <CheckCircle2 className="h-3.5 w-3.5 text-success" aria-hidden="true" />
                    )}
                    {activeLength} / {charLimit} 字符
                  </span>
                  <div className="flex items-center gap-2">
                    <Button variant="outline" size="sm" onClick={onCancelEdit} disabled={saving}>
                      取消
                    </Button>
                    <Button variant="default" size="sm" onClick={onSaveEdit} disabled={saving || overLimit}>
                      {saving ? "保存并复检中…" : "保存并重新质检"}
                    </Button>
                  </div>
                </div>
              </div>
            ) : (
              <p className="whitespace-pre-wrap text-[15px] leading-[1.6] text-foreground">{body}</p>
            )}
          </div>

          {/* Native Media Attachment Preview */}
          {renderedAssetUrl && (
            <div className="mt-3 overflow-hidden rounded-lg border border-border bg-muted/30">
              {renderedAssetUrl.endsWith(".png") ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={`${apiBase}${renderedAssetUrl}`}
                  alt="帖子配图预览"
                  className="max-h-[460px] w-full bg-white object-contain"
                />
              ) : (
                <iframe
                  src={`${apiBase}${renderedAssetUrl}`}
                  title="帖子配图预览"
                  className="h-[420px] w-full bg-white"
                />
              )}
            </div>
          )}

          {/* Threads Action Bar + Char Counter */}
          <div className="mt-3.5 flex items-center justify-between border-t border-border/60 pt-3 text-muted-foreground">
            <div className="flex items-center gap-4" aria-hidden="true">
              <Heart className="h-4 w-4" />
              <MessageCircle className="h-4 w-4" />
              <Repeat2 className="h-4 w-4" />
              <Send className="h-4 w-4" />
            </div>
            <span className={cn("font-mono text-xs", overLimit ? "font-bold text-danger" : "text-muted-foreground")}>
              {activeLength} / {charLimit} 字
            </span>
          </div>
        </div>
      </div>
    </article>
  );
}
