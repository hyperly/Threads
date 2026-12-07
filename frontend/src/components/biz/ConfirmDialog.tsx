"use client";

import * as React from "react";
import * as AlertDialog from "@radix-ui/react-alert-dialog";
import { AlertTriangle, Info, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: React.ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "default" | "warning" | "danger";
  /** 若设置，用户必须输入完全一致的文本才可点击确认（用于删帖/回退/高危操作） */
  requireConfirmText?: string;
  /** 若设置，显示一个单行输入（如归档原因），确认时把输入值传回 onConfirm */
  inputLabel?: string;
  inputPlaceholder?: string;
  defaultInputValue?: string;
  inputRequired?: boolean;
  loading?: boolean;
  onConfirm: (inputValue?: string) => void | Promise<void>;
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel = "确认",
  cancelLabel = "取消",
  tone = "default",
  requireConfirmText,
  inputLabel,
  inputPlaceholder,
  defaultInputValue = "",
  inputRequired = false,
  loading = false,
  onConfirm,
}: ConfirmDialogProps) {
  const [typedConfirm, setTypedConfirm] = React.useState("");
  const [inputValue, setInputValue] = React.useState(defaultInputValue);

  React.useEffect(() => {
    if (open) {
      setTypedConfirm("");
      setInputValue(defaultInputValue);
    }
  }, [open, defaultInputValue]);

  const confirmTextMatched = !requireConfirmText || typedConfirm.trim() === requireConfirmText;
  const inputValid = !inputLabel || !inputRequired || inputValue.trim().length > 0;
  const canConfirm = !loading && confirmTextMatched && inputValid;

  const Icon = tone === "danger" ? ShieldAlert : tone === "warning" ? AlertTriangle : Info;

  return (
    <AlertDialog.Root open={open} onOpenChange={onOpenChange}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-[1px] data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0" />
        <AlertDialog.Content className="fixed left-1/2 top-1/2 z-50 w-[92vw] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-white p-5 shadow-md focus:outline-none">
          <div className="flex items-start gap-3">
            <div
              className={cn(
                "mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-md",
                tone === "danger"
                  ? "bg-danger/10 text-danger"
                  : tone === "warning"
                    ? "bg-warning/15 text-amber-800"
                    : "bg-primary/10 text-primary",
              )}
            >
              <Icon className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className="min-w-0 flex-1">
              <AlertDialog.Title className="text-base font-bold text-foreground">{title}</AlertDialog.Title>
              {description && (
                <AlertDialog.Description asChild>
                  <div className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{description}</div>
                </AlertDialog.Description>
              )}
            </div>
          </div>

          {inputLabel && (
            <div className="mt-4">
              <label htmlFor="confirm-dialog-input" className="mb-1 block text-xs font-semibold text-foreground">
                {inputLabel}
              </label>
              <input
                id="confirm-dialog-input"
                type="text"
                value={inputValue}
                onChange={(e) => setInputValue(e.target.value)}
                placeholder={inputPlaceholder}
                className="w-full rounded-sm border border-border bg-white px-3 py-2 text-sm text-foreground"
              />
            </div>
          )}

          {requireConfirmText && (
            <div className="mt-4">
              <label htmlFor="confirm-dialog-verify" className="mb-1 block text-xs font-semibold text-foreground">
                请输入 <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-danger">{requireConfirmText}</code>{" "}
                以确认此操作
              </label>
              <input
                id="confirm-dialog-verify"
                type="text"
                value={typedConfirm}
                onChange={(e) => setTypedConfirm(e.target.value)}
                placeholder={requireConfirmText}
                className="w-full rounded-sm border border-border bg-white px-3 py-2 font-mono text-sm text-foreground"
              />
            </div>
          )}

          <div className="mt-5 flex justify-end gap-2">
            <AlertDialog.Cancel asChild>
              <Button variant="outline" disabled={loading}>
                {cancelLabel}
              </Button>
            </AlertDialog.Cancel>
            <Button
              variant={tone === "danger" ? "destructive" : "default"}
              disabled={!canConfirm}
              onClick={() => void onConfirm(inputLabel ? inputValue.trim() : undefined)}
            >
              {loading ? "处理中..." : confirmLabel}
            </Button>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
