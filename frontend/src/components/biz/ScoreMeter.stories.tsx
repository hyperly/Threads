import type { Meta, StoryObj } from "@storybook/nextjs";
import { ScoreMeter } from "./ScoreMeter";

const meta: Meta<typeof ScoreMeter> = {
  title: "Business/ScoreMeter",
  component: ScoreMeter,
  argTypes: {
    score: { control: { type: "range", min: 0, max: 100, step: 1 } },
    threshold: { control: { type: "number", min: 0, max: 100 } },
  },
};

export default meta;
type Story = StoryObj<typeof ScoreMeter>;

export const HealthyLowAiFlavor: Story = {
  args: {
    label: "AI 味综合评分（越低越像真人）",
    score: 18,
    max: 100,
    threshold: 40,
    lowerIsBetter: true,
  },
};

export const WarningZone: Story = {
  args: {
    label: "AI 味综合评分（警戒区间）",
    score: 34,
    max: 100,
    threshold: 40,
    lowerIsBetter: true,
  },
};

export const BlockedHighAiFlavor: Story = {
  args: {
    label: "AI 味综合评分（超标阻断）",
    score: 68,
    max: 100,
    threshold: 40,
    lowerIsBetter: true,
  },
};
