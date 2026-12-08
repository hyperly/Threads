import type { Meta, StoryObj } from "@storybook/nextjs";
import {
  ACCOUNT_STATUS,
  CANDIDATE_STATUS,
  POST_TYPE_META,
  PUBLISH_STATUS,
} from "@/lib/dictionaries/status";
import { StatusBadge } from "./StatusBadge";

const meta: Meta<typeof StatusBadge> = {
  title: "Business/StatusBadge",
  component: StatusBadge,
};

export default meta;
type Story = StoryObj<typeof StatusBadge>;

export const AllDictionaries: Story = {
  render: () => (
    <div className="space-y-4">
      <div>
        <p className="mb-2 text-xs font-semibold text-muted-foreground">Candidate Lifecycle</p>
        <div className="flex flex-wrap gap-2">
          {Object.keys(CANDIDATE_STATUS).map((k) => (
            <StatusBadge key={k} dict={CANDIDATE_STATUS} value={k} />
          ))}
        </div>
      </div>
      <div>
        <p className="mb-2 text-xs font-semibold text-muted-foreground">Publish Task Status</p>
        <div className="flex flex-wrap gap-2">
          {Object.keys(PUBLISH_STATUS).map((k) => (
            <StatusBadge key={k} dict={PUBLISH_STATUS} value={k} />
          ))}
        </div>
      </div>
      <div>
        <p className="mb-2 text-xs font-semibold text-muted-foreground">Account & Post Type</p>
        <div className="flex flex-wrap gap-2">
          {Object.keys(ACCOUNT_STATUS).map((k) => (
            <StatusBadge key={k} dict={ACCOUNT_STATUS} value={k} />
          ))}
          {Object.keys(POST_TYPE_META).map((k) => (
            <StatusBadge key={k} dict={POST_TYPE_META} value={k} />
          ))}
        </div>
      </div>
    </div>
  ),
};
