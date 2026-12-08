import type { Meta, StoryObj } from "@storybook/nextjs";
import { Badge } from "./badge";

const meta: Meta<typeof Badge> = {
  title: "UI/Badge",
  component: Badge,
  argTypes: {
    tone: {
      control: "select",
      options: ["default", "info", "success", "warning", "danger", "muted", "pr"],
    },
  },
};

export default meta;
type Story = StoryObj<typeof Badge>;

export const AllTones: Story = {
  render: () => (
    <div className="flex flex-wrap items-center gap-2">
      <Badge tone="default">Default</Badge>
      <Badge tone="info">待处理</Badge>
      <Badge tone="success">已通过</Badge>
      <Badge tone="warning">即将过期</Badge>
      <Badge tone="danger">门禁阻断</Badge>
      <Badge tone="muted">日常贴</Badge>
      <Badge tone="pr">PR 贴（专属色）</Badge>
    </div>
  ),
};
