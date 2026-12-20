import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import type { ArtefactLinksApi } from "../api/artefactLinks";
import type { WithdrawalReasonRow } from "../api/endState";
import { requiredCaptions } from "../testing/requiredMarkers";
import { WithdrawDialog } from "./WithdrawDialog";

const REASONS: WithdrawalReasonRow[] = [
  { id: "r-sup", name: "Superseded", display_order: 0, is_enabled: true, source: "org", kind: "superseded" },
  { id: "r-ret", name: "Retired", display_order: 1, is_enabled: true, source: "org", kind: "retired" },
  { id: "r-arc", name: "Archived", display_order: 2, is_enabled: true, source: "org", kind: "archived" },
  { id: "r-rev", name: "Revoked", display_order: 3, is_enabled: true, source: "org", kind: "revoked" },
  { id: "r-off", name: "Obsolete", display_order: 4, is_enabled: false, source: "project_local", kind: "retired" },
];

/** A link finder that answers one candidate record. */
const links = {
  candidates: async () => ({
    items: [{ type: "decision", id: "dec-2", label: "DEC-002 Use the new gateway" }],
    total: 1,
  }),
} as unknown as ArtefactLinksApi;

const meta: Meta<typeof WithdrawDialog> = {
  title: "Components/WithdrawDialog",
  component: WithdrawDialog,
  args: {
    recordLabel: "Decision", artefactType: "decision", recordId: "dec-1", projectId: "project-1", reasons: REASONS, links,
    onWithdraw: fn(async () => true), onClose: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof WithdrawDialog>;

/** Withdraw stays unavailable until a reason is chosen; only the reasons the project enables are offered. */
export const ReasonIsRequired: Story = {
  play: async () => {
    const body = within(document.body);
    await expect(body.getByRole("dialog", { name: "Withdraw this decision" })).toBeInTheDocument();
    await expect(requiredCaptions(document.body)).toEqual(["Reason"]);
    await expect(body.getByRole("button", { name: "Withdraw" })).toBeDisabled();
    await expect(body.queryByRole("option", { name: "Obsolete" })).not.toBeInTheDocument();
  },
};

/** Retired needs no note and no successor: the choice is sent with only its reason. */
export const RetiredSendsOnlyTheReason: Story = {
  play: async ({ args }) => {
    const body = within(document.body);
    await userEvent.selectOptions(body.getByLabelText(/^Reason/), "r-ret");
    await userEvent.click(body.getByRole("button", { name: "Withdraw" }));
    await waitFor(() => expect(args.onWithdraw).toHaveBeenCalledWith({ reason_id: "r-ret", note: undefined }));
    await expect(args.onClose).toHaveBeenCalled();
  },
};

/** Superseded offers a search for the record that replaces this one and sends it with the reason. */
export const SupersededNamesASuccessor: Story = {
  play: async ({ args }) => {
    const body = within(document.body);
    await userEvent.selectOptions(body.getByLabelText(/^Reason/), "r-sup");
    await userEvent.type(body.getByLabelText("Replaced by"), "gateway");
    await userEvent.click(await body.findByRole("button", { name: "DEC-002 Use the new gateway" }));
    await expect(body.getByText("Replaced by DEC-002 Use the new gateway")).toBeInTheDocument();
    await userEvent.click(body.getByRole("button", { name: "Withdraw" }));
    await waitFor(() => expect(args.onWithdraw).toHaveBeenCalledWith({
      reason_id: "r-sup", note: undefined, successor_type: "decision", successor_id: "dec-2",
    }));
  },
};

/** Revoked marks the note required and blocks Withdraw until it holds text. */
export const RevokedRequiresANote: Story = {
  play: async ({ args }) => {
    const body = within(document.body);
    await userEvent.selectOptions(body.getByLabelText(/^Reason/), "r-rev");
    await expect(requiredCaptions(document.body)).toEqual(["Reason", "Note"]);
    await expect(body.getByRole("button", { name: "Withdraw" })).toBeDisabled();
    await userEvent.type(body.getByLabelText(/^Note/), "Approval taken back");
    await userEvent.click(body.getByRole("button", { name: "Withdraw" }));
    await waitFor(() => expect(args.onWithdraw).toHaveBeenCalledWith({ reason_id: "r-rev", note: "Approval taken back" }));
  },
};

/** A refusal is shown in the dialog, which stays open and keeps what was typed. */
export const RefusalKeepsTheDialogOpen: Story = {
  args: { onWithdraw: fn(async () => { throw new Error("Another record still depends on this one."); }) },
  play: async ({ args }) => {
    const body = within(document.body);
    await userEvent.selectOptions(body.getByLabelText(/^Reason/), "r-ret");
    await userEvent.click(body.getByRole("button", { name: "Withdraw" }));
    await expect(await body.findByText("Another record still depends on this one.")).toBeInTheDocument();
    await expect(args.onClose).not.toHaveBeenCalled();
  },
};

/** With no reasons the dialog says so and offers no choice. */
export const NoReasonsAvailable: Story = {
  args: { reasons: [] },
  play: async () => {
    await expect(within(document.body).getByText(/No reasons are available/)).toBeInTheDocument();
  },
};
