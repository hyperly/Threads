import React, { useState } from "react";
import type { Meta, StoryObj } from "@storybook/nextjs";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "./ConfirmDialog";

const meta: Meta<typeof ConfirmDialog> = {
  title: "Business/ConfirmDialog",
  component: ConfirmDialog,
};

export default meta;
type Story = StoryObj<typeof ConfirmDialog>;

function DangerTypedConfirmDemo() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="destructive" onClick={() => setOpen(true)}>
        打开高危确认框（需输入校验词）
      </Button>
      <ConfirmDialog
        open={open}
        onOpenChange={setOpen}
        title="确认立即向真实 Threads 账号发布？"
        description="当前处于【真实发布模式】，确认后将立即调用官方接口对外发布，不可撤回。"
        tone="danger"
        confirmLabel="确认真实发布"
        requireConfirmText="PUBLISH"
        onConfirm={() => setOpen(false)}
      />
    </>
  );
}

function InputReasonDemo() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}>
        打开带原因输入的归档确认框
      </Button>
      <ConfirmDialog
        open={open}
        onOpenChange={setOpen}
        title="归档参考案例 TH-DATING-005"
        description="归档后该案例将不再被内容创作自动检索，随时可从归档库恢复。"
        tone="warning"
        inputLabel="归档原因"
        inputPlaceholder="例如：近期多次引发广告感质疑"
        inputRequired
        confirmLabel="确认归档"
        onConfirm={() => setOpen(false)}
      />
    </>
  );
}

export const HighRiskWithTypedVerification: Story = {
  render: () => <DangerTypedConfirmDemo />,
};

export const WithRequiredReasonInput: Story = {
  render: () => <InputReasonDemo />,
};
