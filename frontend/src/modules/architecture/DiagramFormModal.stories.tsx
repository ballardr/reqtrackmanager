import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, within } from "storybook/test";

import { api } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildDiagram, buildElement, PROJECT_ID } from "./architectureFixtures";
import { DiagramFormModal } from "./DiagramFormModal";

const meta: Meta<typeof DiagramFormModal> = {
  title: "Modules/Architecture/DiagramFormModal",
  component: DiagramFormModal,
  args: {
    elements: [buildElement(), buildElement({ id: "el-2", unique_code: "ELM-002", name: "Orders", parent_id: "el-1" })],
    projectId: PROJECT_ID, onCancel: fn(), onSave: fn(),
  },
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async () => ({ members: [], external: null, items: [] }) as never);
  },
};
export default meta;

type Story = StoryObj<typeof DiagramFormModal>;

const dialog = () => within(within(document.body).getByRole("dialog"));

/** A block diagram is named and saved, or saved already active; the name is its one required field. */
export const CreateABlockDiagram: Story = {
  play: async ({ args }) => {
    const d = dialog();
    await expect(requiredCaptions(within(document.body).getByRole("dialog"))).toEqual(["Name"]);
    await expect(d.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(d.getByLabelText("Name"), "Landscape");
    await userEvent.click(d.getByRole("button", { name: "Save and activate" }));
    await expect(args.onSave).toHaveBeenCalledWith(
      expect.objectContaining({ name: "Landscape" }),
      expect.objectContaining({ kind: "block", activate: true, quickLinks: [], tags: [] }),
    );
  },
};

/** A state machine diagram describes one element, so its form requires that choice and offers no Save and activate. */
export const CreateAStateMachineDiagramOffersNoActivate: Story = {
  args: { defaultKind: "state_machine" },
  play: async () => {
    const d = dialog();
    await expect(requiredCaptions(within(document.body).getByRole("dialog"))).toEqual(["Name", "Element"]);
    await expect(d.queryByRole("button", { name: "Save and activate" })).not.toBeInTheDocument();
  },
};

/** Editing carries the same fields as creating, without the type choice, quick links or tags. */
export const EditShowsTheSameFieldsWithoutCreateOnlyControls: Story = {
  args: { initial: buildDiagram() },
  play: async () => {
    const d = dialog();
    await expect(d.getByLabelText("Name")).toHaveValue("Platform overview");
    await expect(d.queryByRole("button", { name: "Save and activate" })).not.toBeInTheDocument();
    await expect(d.queryByLabelText("Type")).not.toBeInTheDocument();
  },
};
