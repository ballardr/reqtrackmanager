import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import type { ArtefactLinksApi } from "../api/artefactLinks";
import type { EndReasonRow } from "../api/endState";
import { requiredCaptions } from "../testing/requiredMarkers";
import { EndDialog } from "./EndDialog";

const REASONS: EndReasonRow[] = [
  { id: "r-sup", name: "Superseded", display_order: 0, is_enabled: true, source: "org", kind: "superseded", end_kind: "withdrawn" },
  { id: "r-ret", name: "Retired", display_order: 1, is_enabled: true, source: "org", kind: "retired", end_kind: "withdrawn" },
  { id: "r-rev", name: "Revoked", display_order: 2, is_enabled: true, source: "org", kind: "revoked", end_kind: "withdrawn" },
  { id: "r-off", name: "Obsolete", display_order: 3, is_enabled: false, source: "project_local", kind: "retired", end_kind: "withdrawn" },
  { id: "r-not", name: "Not needed", display_order: 4, is_enabled: true, source: "org", kind: "not_needed", end_kind: "abandoned" },
  { id: "r-rep", name: "Replaced", display_order: 5, is_enabled: true, source: "org", kind: "replaced", end_kind: "abandoned" },
  { id: "r-oth", name: "Other", display_order: 6, is_enabled: true, source: "org", kind: "other", end_kind: null },
];

/** A link finder that answers one candidate record. */
const links = {
  candidates: async () => ({
    items: [{ type: "decision", id: "dec-2", label: "DEC-002 Use the new gateway" }],
    total: 1,
  }),
} as unknown as ArtefactLinksApi;

const meta: Meta<typeof EndDialog> = {
  title: "Components/EndDialog",
  component: EndDialog,
  args: {
    endKind: "withdrawn", recordLabel: "Decision", artefactType: "decision", recordId: "dec-1", projectId: "project-1", reasons: REASONS, links,
    onEnd: fn(async () => true), onClose: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof EndDialog>;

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
    await waitFor(() => expect(args.onEnd).toHaveBeenCalledWith({ reason_id: "r-ret", note: undefined }));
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
    await waitFor(() => expect(args.onEnd).toHaveBeenCalledWith({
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
    await waitFor(() => expect(args.onEnd).toHaveBeenCalledWith({ reason_id: "r-rev", note: "Approval taken back" }));
  },
};

/** A refusal is shown in the dialog, which stays open and keeps what was typed. */
export const RefusalKeepsTheDialogOpen: Story = {
  args: { onEnd: fn(async () => { throw new Error("Another record still depends on this one."); }) },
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

/** Abandon offers only the reasons that serve an abandoned record (and Other), and a Replaced reason names a successor. */
export const AbandonOffersItsOwnReasons: Story = {
  args: { endKind: "abandoned" },
  play: async ({ args }) => {
    const body = within(document.body);
    await expect(body.getByRole("dialog", { name: "Abandon this decision" })).toBeInTheDocument();
    await expect(body.queryByRole("option", { name: "Retired" })).not.toBeInTheDocument();
    await expect(body.getByRole("option", { name: "Not needed" })).toBeInTheDocument();
    await expect(body.getByRole("option", { name: "Other" })).toBeInTheDocument();
    await userEvent.selectOptions(body.getByLabelText(/^Reason/), "r-rep");
    await userEvent.type(body.getByLabelText("Replaced by"), "gateway");
    await userEvent.click(await body.findByRole("button", { name: "DEC-002 Use the new gateway" }));
    await userEvent.click(body.getByRole("button", { name: "Abandon" }));
    await waitFor(() => expect(args.onEnd).toHaveBeenCalledWith({
      reason_id: "r-rep", note: undefined, successor_type: "decision", successor_id: "dec-2",
    }));
  },
};
