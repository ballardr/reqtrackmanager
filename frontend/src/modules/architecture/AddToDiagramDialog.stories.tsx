import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { ApiError, api } from "../../api/client";
import { buildUser, withAuth, withRouter, withToast } from "../../testing/storybook-helpers";
import { AddToDiagramDialog } from "./AddToDiagramDialog";
import { buildDiagram, buildElement, buildRecordDiagram, mockArchitectureReads, PROJECT_ID } from "./architectureFixtures";

const ELEMENT = buildElement();
const PLACED = buildDiagram({ id: "dgm-1", unique_code: "DGM-001", name: "Platform overview" });
const OPEN = buildDiagram({ id: "dgm-2", unique_code: "DGM-002", name: "Network view", version: 7 });
const ENDED = buildDiagram({ id: "dgm-3", unique_code: "DGM-003", name: "Old view", status: "withdrawn", is_ended: true });

const meta: Meta<typeof AddToDiagramDialog> = {
  title: "Modules/Architecture/AddToDiagramDialog",
  component: AddToDiagramDialog,
  args: { projectId: PROJECT_ID, element: ELEMENT, onCancel: fn(), onAdded: fn() },
  decorators: [withAuth(buildUser({ id: "user-1" })), withRouter(`/projects/${PROJECT_ID}/modules/architecture/elements/el-1`), withToast()],
};
export default meta;

type Story = StoryObj<typeof AddToDiagramDialog>;

/** Only a diagram in use that does not show the element is offered; adding sends the diagram's version and a box of the editor's size. */
export const OffersTheOtherDiagramsAndPlacesTheElement: Story = {
  beforeEach: () => {
    mockArchitectureReads({ diagrams: [PLACED, OPEN, ENDED], recordDiagrams: [buildRecordDiagram({ id: "dgm-1", usage: "placed" })], diagramViews: { "dgm-2": mockView() } });
    spyOn(api, "post").mockResolvedValue(buildDiagram({ ...OPEN, version: 8, placement_count: 4 }));
  },
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog"));
    const select = dialog.getByRole("combobox", { name: "Diagram" });
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(2));
    await expect(within(select).queryByRole("option", { name: /Platform overview/ })).not.toBeInTheDocument();
    await expect(within(select).queryByRole("option", { name: /Old view/ })).not.toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Add" })).toBeDisabled();
    await userEvent.selectOptions(select, "dgm-2");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/architecture/diagrams/dgm-2/placements`,
      expect.objectContaining({ version: 7, element_id: "el-1", width: 160, height: 80, collapsed: false }),
    ));
    await waitFor(() => expect(args.onAdded).toHaveBeenCalled());
    await expect(await screen.findByText(/now shows this element/)).toBeInTheDocument();
  },
};

/** A refusal (here a stale version) stays in the dialog with the choice, and nothing is reported as added. */
export const KeepsARefusalInTheDialog: Story = {
  beforeEach: () => {
    mockArchitectureReads({ diagrams: [OPEN], recordDiagrams: [], diagramViews: { "dgm-2": mockView() } });
    spyOn(api, "post").mockRejectedValue(new ApiError(409, "This diagram was changed by someone else."));
  },
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog"));
    await waitFor(() => expect(within(dialog.getByRole("combobox", { name: "Diagram" })).getAllByRole("option")).toHaveLength(2));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Diagram" }), "dgm-2");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await expect(await dialog.findByText("This diagram was changed by someone else.")).toBeInTheDocument();
    await expect(args.onAdded).not.toHaveBeenCalled();
  },
};

/** An element that every diagram already shows has nowhere to go: the choice says so and Add is unavailable. */
export const SaysWhenThereIsNoDiagramToAddItTo: Story = {
  beforeEach: () => {
    mockArchitectureReads({ diagrams: [PLACED], recordDiagrams: [buildRecordDiagram({ id: "dgm-1", usage: "placed" })] });
  },
  play: async () => {
    const dialog = within(await screen.findByRole("dialog"));
    await waitFor(() => expect(dialog.getByRole("combobox", { name: "Diagram" })).toHaveDisplayValue("No diagram to add it to"));
    await expect(dialog.getByRole("button", { name: "Add" })).toBeDisabled();
  },
};

/** The diagram's saved view the dialog reads to find a free position and its version. */
function mockView() {
  return {
    diagram: OPEN,
    toggles: [], nodes: [], edges: [], notes: [], anchors: [], boundaries: [],
  };
}
