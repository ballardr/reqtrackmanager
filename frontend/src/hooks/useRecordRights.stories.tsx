import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";
import { useState } from "react";

import type { RecordRightsApi } from "../api/recordRights";
import { withToast } from "../testing/storybook-helpers";
import { useRecordRights } from "./useRecordRights";

const rights = fn<RecordRightsApi["rights"]>();
const calls: RecordRightsApi = { rights };

/** Shows what the hook answers for a right and for a move that needs it. */
function Harness({ blocked }: { blocked?: string }) {
  const [version, setVersion] = useState(1);
  const [record, setRecord] = useState("r-1");
  const held = useRecordRights("p-1", "decision", record, version, calls);
  const move = held.promote("approve", "Approved", blocked ? { to: "approved", blockedReason: blocked } : { to: "approved", onPromote: () => undefined });
  return (
    <div>
      <button onClick={() => setVersion((n) => n + 1)}>Change the record</button>
      <button onClick={() => setRecord("r-2")}>Open another record</button>
      <p data-testid="edit">{String(held.may("edit"))}</p>
      <p data-testid="move">{move === undefined ? "nothing" : move.blockedReason ?? "offered"}</p>
    </div>
  );
}

const meta: Meta<typeof Harness> = {
  title: "Hooks/useRecordRights",
  component: Harness,
  decorators: [withToast()],
  beforeEach: () => { rights.mockReset(); },
};
export default meta;

type Story = StoryObj<typeof Harness>;

/** A right that is held offers the move; an edit that takes it away turns the move into a padlock. */
export const FollowsTheRecord: Story = {
  beforeEach: () => { rights.mockResolvedValueOnce({ rights: ["edit", "approve"] }).mockResolvedValue({ rights: [] }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByTestId("move")).toHaveTextContent("offered"));
    await expect(canvas.getByTestId("edit")).toHaveTextContent("true");
    await userEvent.click(canvas.getByRole("button", { name: "Change the record" }));
    await waitFor(() => expect(canvas.getByTestId("move")).toHaveTextContent("You do not have permission to promote this record to Approved."));
    await expect(canvas.getByTestId("edit")).toHaveTextContent("false");
  },
};

/** A move blocked for a reason of its own keeps that reason. */
export const KeepsTheReasonOfABlockedMove: Story = {
  args: { blocked: "Another person must approve this record." },
  beforeEach: () => { rights.mockResolvedValue({ rights: [] }); },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByTestId("move")).toHaveTextContent("Another person must approve this record."));
  },
};

/** Rights read for one record never answer for the next one while its own are being read. */
export const AnotherRecordStartsWithNothing: Story = {
  beforeEach: () => { rights.mockResolvedValueOnce({ rights: ["edit", "approve"] }).mockReturnValue(new Promise(() => undefined)); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByTestId("edit")).toHaveTextContent("true"));
    await userEvent.click(canvas.getByRole("button", { name: "Open another record" }));
    await expect(canvas.getByTestId("edit")).toHaveTextContent("false");
    await expect(canvas.getByTestId("move")).toHaveTextContent("nothing");
  },
};

/** Rights that cannot be read offer nothing, without claiming that permission is missing, and say so. */
export const AFailureOffersNothing: Story = {
  beforeEach: () => { rights.mockRejectedValue(new Error("The server could not be reached.")); },
  play: async ({ canvasElement }) => {
    await expect(await within(document.body).findByText("The server could not be reached.")).toBeInTheDocument();
    await expect(within(canvasElement).getByTestId("move")).toHaveTextContent("nothing");
  },
};
