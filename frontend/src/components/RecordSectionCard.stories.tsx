import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { buildUser, withStatefulAuth } from "../testing/storybook-helpers";
import { sidewaysOverflow } from "../testing/containerFits";
import { stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { HeadingToolbar } from "./headingActions";
import { RecordSectionCard } from "./RecordSectionCard";

/** A list that opens a record in its place. */
function Interactive({ title = "Profiles" }: { title?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <RecordSectionCard sectionKey="story-profiles" title={title} recordOpen={open}>
      {open ? (
        <>
          <button type="button" className="btn" onClick={() => setOpen(false)}>Back to {title}</button>
          <h2>Safety critical</h2>
        </>
      ) : (
        <>
          <HeadingToolbar><button type="button" className="btn btn-primary">New profile</button></HeadingToolbar>
          <button type="button" className="btn" onClick={() => setOpen(true)}>Safety critical</button>
        </>
      )}
    </RecordSectionCard>
  );
}

const meta: Meta<typeof Interactive> = {
  title: "Components/RecordSectionCard",
  component: Interactive,
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} }))],
};
export default meta;

type Story = StoryObj<typeof Interactive>;

/** The heading names the list and holds its controls; an opened record's own header takes its place. */
export const HeadingOnTheListOnly: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const heading = canvas.getByRole("heading", { name: "Profiles" });
    const add = canvas.getByRole("button", { name: "New profile" });
    await expect(Math.abs(heading.getBoundingClientRect().top - add.getBoundingClientRect().top)).toBeLessThan(20);
    await userEvent.click(canvas.getByRole("button", { name: "Safety critical" }));
    await expect(canvas.queryByRole("heading", { name: "Profiles" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Back to Profiles" }));
    await expect(canvas.getByRole("heading", { name: "Profiles" })).toBeVisible();
  },
};

export const LongText: Story = {
  render: () => <TextStress render={(long) => <Interactive title={stressText(long, "Profiles")} />} />,
  play: async ({ canvasElement }) => {
    for (const side of ["short", "long"]) {
      await expect(sidewaysOverflow(canvasElement.querySelector<HTMLElement>(`[data-stress="${side}"]`)!, side)).toEqual([]);
    }
  },
};

export const DarkTheme: Story = { globals: { theme: "dark" } };
