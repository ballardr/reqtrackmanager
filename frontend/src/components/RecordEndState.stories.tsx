import type { Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter } from "react-router-dom";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../api/client";
import type { EndState, EndStateApi, EndReasonRow } from "../api/endState";
import { buildParts } from "../testing/lifecyclePartsFixtures";
import { recordActionNames } from "../testing/recordActions";
import { withToast } from "../testing/storybook-helpers";
import { Badge } from "./Badge";
import { RecordHeader } from "./RecordHeader";

const REASONS: EndReasonRow[] = [
  { id: "r-ret", name: "Retired", display_order: 0, is_enabled: true, source: "org", kind: "retired", end_kind: "withdrawn" },
  { id: "r-not", name: "Not needed", display_order: 1, is_enabled: true, source: "org", kind: "not_needed", end_kind: "abandoned" },
];

/** An end-state read with every move closed, over which a story opens the ones it shows. */
function stateOf(overrides: Partial<EndState>): EndState {
  return {
    state: "approved", kind: "approved", outcome: null, can_withdraw: false, can_abandon: false, can_reinstate: false, can_restart: false,
    reopen_to: [], links_to_review: 0, has_parts: false, ...overrides,
  };
}

/** Fake calls answering one state; each move returns the state a record would be in afterwards. */
function fakeApi(read: EndState): EndStateApi {
  return {
    get: fn(async () => read), reasons: fn(async () => REASONS),
    withdraw: fn(async () => stateOf({ state: "withdrawn", kind: "withdrawn" })),
    abandon: fn(async () => stateOf({ state: "abandoned", kind: "abandoned" })),
    stillNeeded: fn(async () => undefined),
    reinstate: fn(async () => stateOf({})),
    restart: fn(async () => stateOf({ state: "draft", kind: null })),
    reopen: fn(async () => stateOf({ state: "assessed", kind: null })),
  };
}

const meta: Meta<typeof RecordHeader> = {
  title: "Components/RecordHeader/End state",
  component: RecordHeader,
  decorators: [withToast(), (Story) => <MemoryRouter><div style={{ maxWidth: 720 }}><Story /></div></MemoryRouter>],
  args: {
    recordLabel: "Decision", title: "Use the new gateway", code: "DEC-001", back: { to: "/decisions", label: "Decisions" },
    badges: <Badge tone="accent">Approved</Badge>,
  },
};
export default meta;

type Story = StoryObj<typeof RecordHeader>;

const TARGET = { artefactType: "decision", recordId: "dec-1", projectId: "project-1", onChanged: fn() };

/** Withdraw is a row of the actions menu only where the server says the caller may withdraw. */
export const WithdrawRowOnlyWhenAllowed: Story = {
  args: { endState: { ...TARGET, api: fakeApi(stateOf({ can_withdraw: true })) } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(async () => expect(await recordActionNames(canvas, "Decision")).toContain("Withdraw"));
  },
};

/** A caller who may make no end-state move sees none of the rows. */
export const NoRowsWithoutPermission: Story = {
  args: { endState: { ...TARGET, api: fakeApi(stateOf({})) } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const names = await recordActionNames(canvas, "Decision").catch(() => [] as string[]);
    for (const name of ["Withdraw", "Reinstate", "Restart", "Reopen"]) await expect(names).not.toContain(name);
  },
};

/** Withdrawing opens the reason dialog and, once made, reloads the record. */
export const WithdrawingReloadsTheRecord: Story = {
  args: { endState: { ...TARGET, api: fakeApi(stateOf({ can_withdraw: true })) } },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Decision actions" }));
    await userEvent.click(canvas.getByRole("button", { name: "Decision actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Withdraw" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Withdraw this decision" }));
    await userEvent.selectOptions(dialog.getByLabelText(/^Reason/), "r-ret");
    await userEvent.click(dialog.getByRole("button", { name: "Withdraw" }));
    await waitFor(() => expect(args.endState?.onChanged).toHaveBeenCalled());
  },
};

/** Withdrawing a record with parts ticks the parts nothing else uses, lists the others as kept, and sends the ticked ones with the reason. */
export const WithdrawingTakesTheOfferedParts: Story = {
  args: {
    endState: {
      ...TARGET, artefactType: "architecture_diagram",
      api: { ...fakeApi(stateOf({ can_withdraw: true, has_parts: true })), parts: fn(async () => buildParts().map((p) => ({ ...p, state: "active", state_label: "Active", offered: p.used_by.length === 0 }))) },
    },
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Decision actions" }));
    await userEvent.click(canvas.getByRole("button", { name: "Decision actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Withdraw" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Withdraw this decision" }));
    await expect(await dialog.findByRole("checkbox", { name: "ELM-001 Gateway" })).toBeChecked();
    await expect(dialog.getByText("ELM-002 is also used by DGM-002.")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("checkbox", { name: "CON-001 Gateway to Broker" }));
    await userEvent.selectOptions(dialog.getByLabelText(/^Reason/), "r-ret");
    await userEvent.click(dialog.getByRole("button", { name: "Withdraw" }));
    await waitFor(() => expect(args.endState?.api?.withdraw).toHaveBeenCalledWith(
      expect.anything(), "architecture_diagram", "dec-1",
      expect.objectContaining({ parts: [{ artefact_type: "architecture_element", id: "e1" }] }),
    ));
  },
};

/** A withdrawn record offers Reinstate and Restart; Reinstate asks for a comment. */
export const WithdrawnOffersReinstateAndRestart: Story = {
  args: {
    badges: <Badge tone="muted">Withdrawn</Badge>,
    endState: { ...TARGET, api: fakeApi(stateOf({ state: "withdrawn", kind: "withdrawn", can_reinstate: true, can_restart: true })) },
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(async () => expect(await recordActionNames(canvas, "Decision")).toEqual(expect.arrayContaining(["Reinstate", "Restart"])));
    await userEvent.keyboard("{Escape}");
  },
};

/** A record in a working state offers Abandon, and the dialog offers the reasons that serve an abandoned record. */
export const WorkingRecordOffersAbandon: Story = {
  args: { endState: { ...TARGET, api: fakeApi(stateOf({ state: "draft", kind: "draft", can_abandon: true })) } },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Decision actions" }));
    await userEvent.click(canvas.getByRole("button", { name: "Decision actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Abandon" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Abandon this decision" }));
    await expect(dialog.queryByRole("option", { name: "Retired" })).not.toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByLabelText(/^Reason/), "r-not");
    await userEvent.click(dialog.getByRole("button", { name: "Abandon" }));
    await waitFor(() => expect(args.endState?.onChanged).toHaveBeenCalled());
  },
};

const STALE = {
  last_activity_at: "2026-11-01T00:00:00Z", idle_days: 21, remind_after_days: 14, abandon_after_days: 60,
  remind_at: "2026-11-15T00:00:00Z", abandon_at: "2099-12-31T00:00:00Z", reminded_at: null, remind_source: "organization",
  abandon_source: "organization", reminder_due: true, can_confirm: true,
};

/** A draft under a stale policy offers Still needed to a person who may confirm it; confirming reads the standing again. */
export const StillNeededRestartsTheClock: Story = {
  args: { endState: { ...TARGET, api: fakeApi(stateOf({ state: "draft", kind: "draft", stale: STALE })) } },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Decision actions" }));
    await userEvent.click(canvas.getByRole("button", { name: "Decision actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Still needed" }));
    await waitFor(() => expect(args.endState?.api?.stillNeeded).toHaveBeenCalledWith(
      { projectId: "project-1", organizationId: undefined }, "decision", "dec-1",
    ));
    await expect(await within(document.body).findByText("Recorded as still needed.")).toBeInTheDocument();
  },
};

/** A person who may not confirm sees no Still needed row. */
export const NoStillNeededWithoutPermission: Story = {
  args: { endState: { ...TARGET, api: fakeApi(stateOf({ state: "draft", kind: "draft", stale: { ...STALE, can_confirm: false } })) } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const names = await recordActionNames(canvas, "Decision").catch(() => [] as string[]);
    await expect(names).not.toContain("Still needed");
  },
};

/** A reminded record says so and when the automatic abandon follows; a record whose reminder is not yet due says nothing. */
export const ReminderIsStated: Story = {
  args: { endState: { ...TARGET, api: fakeApi(stateOf({ state: "draft", kind: "draft", stale: { ...STALE, reminded_at: "2026-11-15T01:00:00Z" } })) } },
  play: async ({ canvasElement }) => {
    const note = await within(canvasElement).findByTestId("record-stale");
    await expect(note).toHaveTextContent("No activity for 21 days; a reminder was sent.");
    await expect(note).toHaveTextContent("abandoned automatically from");
  },
};

export const NothingSaidBeforeTheReminderIsDue: Story = {
  args: { endState: { ...TARGET, api: fakeApi(stateOf({ state: "draft", kind: "draft", stale: { ...STALE, remind_at: "2099-01-01T00:00:00Z", reminder_due: false, idle_days: 2 } })) } },
  play: async ({ canvasElement }) => {
    await waitFor(() => within(canvasElement).getByRole("button", { name: "Decision actions" }));
    await expect(within(canvasElement).queryByTestId("record-stale")).not.toBeInTheDocument();
  },
};

/** A completed record offers Reopen, one row for each state the type allows next. */
export const CompletedOffersReopen: Story = {
  args: {
    badges: <Badge tone="muted">Completed</Badge>,
    endState: {
      ...TARGET, stateLabels: { assessed: "Assessed", identified: "Identified" },
      api: fakeApi(stateOf({ state: "completed", kind: "completed", reopen_to: ["assessed", "identified"] })),
    },
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(async () => expect(await recordActionNames(canvas, "Decision")).toEqual(
      expect.arrayContaining(["Reopen: Assessed", "Reopen: Identified"]),
    ));
  },
};

/** A withdrawn record says how it left force: the end kind with its reason, the note and the reinstate date. */
export const WithdrawnShowsItsOutcome: Story = {
  args: {
    badges: <Badge tone="muted">Withdrawn</Badge>,
    endState: {
      ...TARGET,
      api: fakeApi(stateOf({
        state: "withdrawn", kind: "withdrawn", can_reinstate: true,
        outcome: {
          end_kind: "withdrawn", reason_kind: "retired", reason_name: "Retired", note: "Replaced by the new gateway.",
          successor_type: null, successor_id: null, previous_state: "approved", acted_by: null,
          withdrawn_at: "2026-12-01T00:00:00Z", window_days: 30, window_source: "organisation",
          reinstate_until: "2099-12-31T00:00:00Z", can_reinstate: true,
        },
      })),
    },
  },
  play: async ({ canvasElement }) => {
    const note = await within(canvasElement).findByTestId("record-outcome");
    await expect(note).toHaveTextContent("Withdrawn (Retired)");
    await expect(note).toHaveTextContent("Replaced by the new gateway.");
    await expect(note).toHaveTextContent("Can be reinstated until");
  },
};

/** A named successor is a link to the record that replaced the withdrawn one. */
export const WithdrawnLinksItsSuccessor: Story = {
  args: {
    badges: <Badge tone="muted">Withdrawn</Badge>,
    endState: {
      ...TARGET,
      api: fakeApi(stateOf({
        state: "withdrawn", kind: "withdrawn",
        outcome: {
          end_kind: "withdrawn", reason_kind: "superseded", reason_name: "Superseded", note: null,
          successor_type: "decision", successor_id: "dec-2", successor_label: "DEC-002 Use the managed gateway",
          previous_state: "approved", acted_by: null, withdrawn_at: "2026-12-01T00:00:00Z", window_days: 30,
          window_source: "organisation", reinstate_until: null, can_reinstate: false,
        },
      })),
    },
  },
  play: async ({ canvasElement }) => {
    const note = await within(canvasElement).findByTestId("record-outcome");
    await expect(within(note).getByRole("link", { name: "DEC-002 Use the managed gateway" })).toHaveAttribute("href", expect.stringContaining("dec-2"));
  },
};

/** A withdrawn record whose window has closed says so and offers no Reinstate. */
export const WithdrawnWithClosedWindow: Story = {
  args: {
    badges: <Badge tone="muted">Withdrawn</Badge>,
    endState: {
      ...TARGET,
      api: fakeApi(stateOf({
        state: "withdrawn", kind: "withdrawn", can_restart: true,
        outcome: {
          end_kind: "withdrawn", reason_kind: "retired", reason_name: "Retired", note: null, successor_type: null,
          successor_id: null, previous_state: "approved", acted_by: null, withdrawn_at: "2020-01-01T00:00:00Z",
          window_days: 30, window_source: "organisation", reinstate_until: "2020-01-31T00:00:00Z", can_reinstate: false,
        },
      })),
    },
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByTestId("record-outcome")).toHaveTextContent("The reinstate window has closed");
  },
};

/** A refused withdrawal keeps the dialog open and says why beside its Withdraw button. */
export const RefusedWithdrawalShowsItsReason: Story = {
  args: {
    endState: {
      ...TARGET,
      api: { ...fakeApi(stateOf({ can_withdraw: true })), withdraw: fn(async () => { throw new ApiError(409, "A child is still in use."); }) },
    },
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Decision actions" }));
    await userEvent.click(canvas.getByRole("button", { name: "Decision actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Withdraw" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Withdraw this decision" }));
    await userEvent.selectOptions(dialog.getByLabelText(/^Reason/), "r-ret");
    await userEvent.click(dialog.getByRole("button", { name: "Withdraw" }));
    await expect(await dialog.findByText("A child is still in use.")).toBeInTheDocument();
    await expect(args.endState?.onChanged).not.toHaveBeenCalled();
  },
};
