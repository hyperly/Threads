import React, { useState } from "react";
import type { Meta, StoryObj } from "@storybook/nextjs";
import { ThreadsPostPreview } from "./ThreadsPostPreview";

const meta: Meta<typeof ThreadsPostPreview> = {
  title: "Business/ThreadsPostPreview",
  component: ThreadsPostPreview,
};

export default meta;
type Story = StoryObj<typeof ThreadsPostPreview>;

function InteractivePreview({ initialBody, fitPoint }: { initialBody: string; fitPoint?: string | null }) {
  const [body, setBody] = useState(initialBody);
  const [edited, setEdited] = useState(initialBody);
  const [isEditing, setIsEditing] = useState(false);

  return (
    <div className="max-w-xl">
      <ThreadsPostPreview
        handle="maya_nyc"
        displayName="Maya Lin"
        body={body}
        apiBase="http://127.0.0.1:8001"
        isEditing={isEditing}
        editedBody={edited}
        onEditedBodyChange={setEdited}
        onStartEdit={() => {
          setEdited(body);
          setIsEditing(true);
        }}
        onCancelEdit={() => setIsEditing(false)}
        onSaveEdit={() => {
          setBody(edited);
          setIsEditing(false);
        }}
        fitPoint={fitPoint}
      />
    </div>
  );
}

export const DailyPostInteractive: Story = {
  render: () => (
    <InteractivePreview initialBody="mentioned a tiny used bookstore once in passing on tuesday and he planned our saturday walk right past it. honestly still thinking about that." />
  ),
};

export const PrPostWithFitPoint: Story = {
  render: () => (
    <InteractivePreview
      initialBody="matched with someone over late-night muay thai recovery ramen spots and we spent two hours debating broth ratios. zero small talk."
      fitPoint="muay thai"
    />
  ),
};
