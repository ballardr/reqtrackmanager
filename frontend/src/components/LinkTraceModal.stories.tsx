import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { LINKS_PROJECT_ID } from "../testing/artefactLinksFixtures";
import { freshArgs } from "../testing/freshArgs";
import { buildSupersessionApi, buildUniverseApi, FOCUS_ID, SUPERSESSION_FOCUS_ID } from "../testing/linkTraceUniverse";
import { buildUser, withRouter, withStatefulAuth } from "../testing/storybook-helpers";
import { LinkTraceModal } from "./LinkTraceModal";

const fakes = freshArgs({ api: () => buildUniverseApi() });

/**
 * The dialog behind the Links panel's "Trace" button: Tree and Map tabs over the same record.
 */
const meta: Meta<typeof LinkTraceModal> = {
  title: "Components/LinkTraceModal",
  component: LinkTraceModal,
  decorators: [withStatefulAuth(buildUser()), withRouter("/")],
  // The trace views are part of the a11y acceptance: violations fail here, not just show in the UI.
  parameters: { a11y: { test: "error" } },
  beforeEach: fakes.beforeEach,
  args: {
    projectId: LINKS_PROJECT_ID, artefactType: "requirement", artefactId: FOCUS_ID, rootLabel: "REQ-002 Store reports",
    ...fakes.args, onClose: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof LinkTraceModal>;

const dialog = () => within(document.body).getByRole("dialog", { name: "Trace: REQ-002 Store reports" });

export const SwitchesBetweenTreeAndMap: Story = {
  play: async () => {
    const body = within(document.body);
    await expect(await body.findByRole("tab", { name: "Tree", selected: true })).toBeInTheDocument();
    await expect(await within(dialog()).findByRole("region", { name: /Upstream/ })).toBeInTheDocument();
    await userEvent.click(body.getByRole("tab", { name: "Map" }));
    await expect(await within(dialog()).findByRole("region", { name: /Map of the records linked to/ })).toBeInTheDocument();
    await userEvent.click(body.getByRole("tab", { name: "Tree" }));
    await expect(await within(dialog()).findByRole("region", { name: /Downstream/ })).toBeInTheDocument();
  },
};

export const ClosesWhenARecordLinkIsFollowed: Story = {
  play: async ({ args }) => {
    const link = await within(dialog()).findByRole("link", { name: "REQ-001 Keep reports" });
    link.addEventListener("click", (e) => e.preventDefault());
    await userEvent.click(link);
    await expect(args.onClose).toHaveBeenCalled();
  },
};

export const HideInactiveRecordsAppliesToBothViews: Story = {
  args: { api: buildSupersessionApi(), artefactType: "decision", artefactId: SUPERSESSION_FOCUS_ID, rootLabel: "DEC-002 Adopt dual-redundant controllers" },
  play: async () => {
    const body = within(document.body);
    const dialogEl = within(await body.findByRole("dialog", { name: /^Trace:/ }));
    await dialogEl.findByRole("link", { name: "DEC-001 Single controller with hot-swap" });
    await userEvent.click(dialogEl.getByRole("checkbox", { name: "Hide inactive records" }));
    await waitFor(() => expect(dialogEl.queryByRole("link", { name: /DEC-001/ })).not.toBeInTheDocument());
    await expect(await dialogEl.findByRole("link", { name: "AV-PERF-001 Acquire GPS lock" })).toBeInTheDocument();
    // The choice follows the user to the other view.
    await userEvent.click(body.getByRole("tab", { name: "Map" }));
    await dialogEl.findByRole("link", { name: /AV-PERF-001/ });
    await expect(dialogEl.queryByRole("link", { name: /DEC-001/ })).not.toBeInTheDocument();
  },
};

/** Opens and closes the dialog on either of two records, as a person moving between records does. */
function TwoRecords(props: React.ComponentProps<typeof LinkTraceModal>) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div>
      <button onClick={() => setOpen(FOCUS_ID)}>First record</button>
      <button onClick={() => setOpen("dec-1")}>Second record</button>
      {open && (
        <LinkTraceModal {...props} artefactId={open} artefactType={open === FOCUS_ID ? "requirement" : "decision"} rootLabel={open} onClose={() => setOpen(null)} />
      )}
    </div>
  );
}

/** The view last chosen is the one the dialog opens on, for a record of any type. */
export const OpensOnTheViewLastUsed: Story = {
  render: (args) => <TwoRecords {...args} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "First record" }));
    await expect(await body.findByRole("tab", { name: "Tree", selected: true })).toBeInTheDocument();
    await userEvent.click(body.getByRole("tab", { name: "Map" }));
    await userEvent.click(body.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(body.queryByRole("dialog")).not.toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Second record" }));
    await expect(await body.findByRole("tab", { name: "Map", selected: true })).toBeInTheDocument();
    await expect(await body.findByRole("region", { name: /Map of the records linked to DEC-001/ })).toBeInTheDocument();
  },
};

/** A stored value that names no view reads as Tree. */
export const AnUnknownStoredViewReadsAsTree: Story = {
  decorators: [withStatefulAuth(buildUser({ ui_preferences: { "view_mode:link_trace": "globe" } }))],
  play: async () => {
    await expect(await within(document.body).findByRole("tab", { name: "Tree", selected: true })).toBeInTheDocument();
  },
};
