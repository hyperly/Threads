import type { Meta, StoryObj } from "@storybook/nextjs";
import { CalendarClock, Send, Trash2 } from "lucide-react";
import { Button } from "./button";

const meta: Meta<typeof Button> = {
  title: "UI/Button",
  component: Button,
  argTypes: {
    variant: {
      control: "select",
      options: ["default", "secondary", "outline", "ghost", "destructive", "destructiveOutline", "success"],
    },
    size: {
      control: "select",
      options: ["sm", "md", "lg", "icon"],
    },
  },
};

export default meta;
type Story = StoryObj<typeof Button>;

export const Default: Story = {
  args: {
    children: "通过并排期",
    variant: "default",
    size: "md",
  },
};

export const AllVariants: Story = {
  render: () => (
    <div className="flex flex-wrap items-center gap-3">
      <Button variant="default">
        <CalendarClock className="h-4 w-4" />
        Primary Action
      </Button>
      <Button variant="secondary">Secondary</Button>
      <Button variant="outline">Outline</Button>
      <Button variant="ghost">Ghost</Button>
      <Button variant="success">
        <Send className="h-4 w-4" />
        Success
      </Button>
      <Button variant="destructiveOutline">打回稿件</Button>
      <Button variant="destructive">
        <Trash2 className="h-4 w-4" />
        删除帖子
      </Button>
    </div>
  ),
};
