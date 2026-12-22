import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import type { LifecyclePartsApi } from "../api/lifecycleParts";
import { buildParts } from "../testing/lifecyclePartsFixtures";
import { withToast } from "../testing/storybook-helpers";
import { useApprovalWithParts } from "./useApprovalWithParts";

function Host({ approve, api }: { approve: (cascade: boolean) => Promise<string | null>; api: LifecyclePartsApi }) {
  const approval = useApprovalWithParts(
    { projectId: "p1", artefactType: "architecture_diagram", recordId: "d1", recordLabel: "Diagram" }, approve, api,
  );
  return (
    <>
      <button type="button" className="btn" onClick={() => void approval.request()}>Promote to Active</button>
      {approval.dialog}
    </>
  );
}

const meta: Meta<typeof Host> = {
  title: "Hooks/useApprovalWithParts",
  component: Host,
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj<typeof Host>;

/** A record with parts asks once, then approves with them. */
export const AsksOnceWhenThereAreParts: Story = {
  args: { approve: fn(async () => null), api: { get: fn(async () => buildParts()) } },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Promote to Active" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Approve this diagram" }));
    await userEvent.click(dialog.getByRole("button", { name: "Approve with 3 parts" }));
    await waitFor(() => expect(args.approve).toHaveBeenCalledWith(true));
  },
};

/** A record with no part left to approve is approved at once, with no dialog. */
export const ApprovesAtOnceWithNoParts: Story = {
  args: { approve: fn(async () => null), api: { get: fn(async () => []) } },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Promote to Active" }));
    await waitFor(() => expect(args.approve).toHaveBeenCalledWith(false));
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
  },
};

/** When the parts cannot be read nothing is approved, so the person is never told the parts were checked. */
export const StopsWhenThePartsCannotBeRead: Story = {
  args: { approve: fn(async () => null), api: { get: fn(async () => { throw new Error("offline"); }) } },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Promote to Active" }));
    await waitFor(() => expect(within(document.body).getByText(/offline|could not be read/i)).toBeInTheDocument());
    await expect(args.approve).not.toHaveBeenCalled();
  },
};
