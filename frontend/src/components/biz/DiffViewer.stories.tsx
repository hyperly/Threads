import type { Meta, StoryObj } from "@storybook/nextjs";
import { OverlapDiffViewer, VersionDiffViewer } from "./DiffViewer";

const meta: Meta<typeof OverlapDiffViewer> = {
  title: "Business/DiffViewer",
  component: OverlapDiffViewer,
};

export default meta;
type Story = StoryObj<typeof OverlapDiffViewer>;

export const CleanNoOverlap: Story = {
  args: {
    sourceLabel: "参考案例原帖",
    sourceText:
      "Mentioned a tiny used bookstore once on Tuesday. He planned our Saturday walk right past it.",
    targetLabel: "当前成稿",
    targetText:
      "casually brought up an old vinyl shop last week and somehow our sunday coffee walk ended right outside its door.",
    minWords: 5,
  },
};

export const OverlapDetected: Story = {
  args: {
    sourceLabel: "参考案例原帖",
    sourceText:
      "Mentioned a tiny used bookstore once in passing on Tuesday and he planned our Saturday walk right past it.",
    targetLabel: "当前成稿（含连续重合）",
    targetText:
      "i mentioned a tiny used bookstore once in passing on tuesday and then we ended up grabbing coffee nearby.",
    minWords: 5,
  },
};

export const VersionWordDiff: Story = {
  render: () => (
    <VersionDiffViewer
      oldLabel="历史版本 v1"
      oldText="Just sat at a coffee shop for two hours people-watching and everyone on dating apps looks tired."
      newLabel="当前版本 v2"
      newText="sat at a corner coffee shop for two hours people-watching and honestly everyone on dating apps is just tired of small talk."
    />
  ),
};
