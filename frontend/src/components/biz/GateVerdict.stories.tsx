import type { Meta, StoryObj } from "@storybook/nextjs";
import { GateVerdict } from "./GateVerdict";

const meta: Meta<typeof GateVerdict> = {
  title: "Business/GateVerdict",
  component: GateVerdict,
};

export default meta;
type Story = StoryObj<typeof GateVerdict>;

export const PassedReadyToSchedule: Story = {
  args: {
    gatePassed: true,
    needsProductCheck: false,
    personaOk: true,
    memoryConflicts: [],
    aiScore100: 16,
  },
};

export const NeedsProductCheck: Story = {
  args: {
    gatePassed: true,
    needsProductCheck: true,
    personaOk: true,
    memoryConflicts: [],
    aiScore100: 28,
  },
};

export const BlockedWithConflicts: Story = {
  args: {
    gatePassed: false,
    needsProductCheck: true,
    personaOk: false,
    personaError: "人设要求全小写口语（all_lowercase），但检测到多处句首大写",
    memoryConflicts: [
      {
        rule_id: "MEM-4",
        message: "历史记忆显示居住城市为 New York，但当前草稿提到刚搬到 Seattle",
      },
    ],
    aiScore100: 62,
  },
};
