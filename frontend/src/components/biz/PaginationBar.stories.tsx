import React, { useState } from "react";
import type { Meta, StoryObj } from "@storybook/nextjs";
import { PaginationBar } from "./PaginationBar";

const meta: Meta<typeof PaginationBar> = {
  title: "Business/PaginationBar",
  component: PaginationBar,
};

export default meta;
type Story = StoryObj<typeof PaginationBar>;

function InteractivePagination() {
  const [offset, setOffset] = useState(0);
  const [limit, setLimit] = useState(20);
  return (
    <div className="overflow-hidden rounded-lg border border-border bg-white">
      <div className="p-4 text-xs text-muted-foreground">
        Current slice: offset={offset}, limit={limit}
      </div>
      <PaginationBar
        total={186}
        offset={offset}
        limit={limit}
        onPageChange={setOffset}
        onLimitChange={(next) => {
          setLimit(next);
          setOffset(0);
        }}
      />
    </div>
  );
}

export const Interactive: Story = {
  render: () => <InteractivePagination />,
};
