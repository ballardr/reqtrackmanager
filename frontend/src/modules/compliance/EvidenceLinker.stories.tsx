import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { TextStress } from "../../testing/TextStress";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { EvidenceLinker } from "./EvidenceLinker";

const LINKED = [{ id: "ev-1", title: "Access review minutes" }];
const CANDIDATES = [LINKED[0], { id: "ev-2", title: "Penetration test report" }];

const meta: Meta<typeof EvidenceLinker> = {
  title: "Modules/Compliance/EvidenceLinker",
  component: EvidenceLinker,
  args: { noun: "this requirement", linked: LINKED, candidates: CANDIDATES, onLink: fn(async () => {}), onUnlink: fn(async () => {}) },
};
export default meta;

type Story = StoryObj<typeof EvidenceLinker>;

/** The group is named for what the evidence is linked to, and the picker offers only evidence not yet linked. */
export const LinkedAndLinkable: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const group = canvas.getByRole("group", { name: "Evidence for this requirement" });
    await expect(within(group).getByText("Access review minutes")).toBeInTheDocument();

    const picker = within(group).getByLabelText("Link existing evidence to this requirement");
    await expect(within(picker).queryByRole("option", { name: "Access review minutes" })).not.toBeInTheDocument();
    await userEvent.selectOptions(picker, "ev-2");
    await userEvent.click(within(group).getByRole("button", { name: "Link" }));
    await waitFor(() => expect(args.onLink).toHaveBeenCalledWith("ev-2"));

    await userEvent.click(within(group).getByRole("button", { name: "Unlink Access review minutes" }));
    await expect(args.onUnlink).toHaveBeenCalledWith("ev-1");
  },
};

export const NothingLinked: Story = {
  args: { linked: [], emptyText: "No evidence linked to this required action yet." },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("No evidence linked to this required action yet.")).toBeInTheDocument();
  },
};

/** With no other evidence there is no picker, only the caller's own controls. */
export const NothingToLink: Story = {
  args: { candidates: LINKED, extra: <button className="btn">Upload new evidence</button> },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: "Link" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Upload new evidence" })).toBeInTheDocument();
  },
};

/** A long or unbroken title is cut in its own cell and the Unlink button stays on its row. */
export const LongText: Story = {
  render: (args) => (
    <TextStress render={(long) => (
      <EvidenceLinker
        {...args}
        linked={[
          { id: "ev-1", title: stressText(long, "Access review minutes") },
          { id: "ev-2", title: stressText(long, "Penetration test report", "word") },
        ]}
      />
    )} />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

export const LightTheme: Story = { ...LinkedAndLinkable };
export const DarkTheme: Story = { ...LinkedAndLinkable, globals: { theme: "dark" } };
