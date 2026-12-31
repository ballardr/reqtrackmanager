import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { openAddDialog, withToast } from "../../testing/storybook-helpers";
import { DECISION_TYPES } from "./decisionTypeFixtures";
import { ProjectDecisionTypesPanel } from "./ProjectDecisionTypesPanel";

const PROJECT_ID = "project-1";
const URL = `/api/v1/projects/${PROJECT_ID}/modules/decisions/decision-types`;

const meta: Meta<typeof ProjectDecisionTypesPanel> = {
  title: "Modules/Decisions/ProjectDecisionTypesPanel",
  component: ProjectDecisionTypesPanel,
  args: { projectId: PROJECT_ID },
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj<typeof ProjectDecisionTypesPanel>;

export const ListsEffectiveTypes: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/hidden") ? [] : DECISION_TYPES));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByDisplayValue("Architecture")).toBeInTheDocument());
    await expect(canvas.getByDisplayValue("Strategy")).toBeInTheDocument();
  },
};

export const AddLocalTypeUsesTheDecisionEndpoint: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/hidden") ? [] : DECISION_TYPES));
    spyOn(api, "post").mockResolvedValue({});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await openAddDialog(canvas, "Add project-only Decision type");
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Regulatory");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(URL, { name: "Regulatory", display_order: 2 }));
  },
};

export const DarkTheme: Story = { ...ListsEffectiveTypes, globals: { theme: "dark" } };
