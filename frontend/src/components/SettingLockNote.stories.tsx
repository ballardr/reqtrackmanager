import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import type { LockedSetting } from "../api/configurationLocks";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { SettingLockNote } from "./SettingLockNote";

const LOCK: LockedSetting = {
  key: "workflow_capture:content_rule", name: "Workflow flow check", sources: ["House rules"], required: "Steps required",
  value: "steps_required",
};

const meta: Meta<typeof SettingLockNote> = {
  title: "Components/SettingLockNote",
  component: SettingLockNote,
};
export default meta;

type Story = StoryObj<typeof SettingLockNote>;

export const Locked: Story = {
  args: { lock: LOCK },
  play: async ({ canvasElement }) => {
    const note = within(canvasElement).getByRole("note");
    await expect(note).toHaveTextContent("Workflow flow check is locked by “House rules”, which requires Steps required.");
  },
};

export const TwoProfiles: Story = {
  args: { lock: { ...LOCK, sources: ["House rules", "Safety"] } },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("note")).toHaveTextContent("“House rules”, “Safety”");
  },
};

export const NotLocked: Story = {
  args: { lock: undefined },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("note")).not.toBeInTheDocument();
  },
};

/** Long profile names and values wrap inside the note and never widen it. */
export const LongText: Story = {
  render: () => (
    <TextStress render={(long) => (
      <SettingLockNote lock={{ ...LOCK, sources: [stressText(long, "House rules")], required: stressText(long, "Steps required", "summary") }} />
    )} />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
