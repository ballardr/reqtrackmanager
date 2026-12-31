import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import type { OrgTypeRow } from "../../components/TypeVocabularyPanels";
import { openAddDialog, withToast } from "../../testing/storybook-helpers";
import { OrgDecisionTypesPanel } from "./OrgDecisionTypesPanel";

const ORG_ID = "org-1";
const URL = `/api/v1/orgs/${ORG_ID}/modules/decisions/decision-types`;

const DEFAULTS: OrgTypeRow[] = [
  { id: "t1", name: "Architecture", is_active: true },
  { id: "t2", name: "Strategy", is_active: true },
];

const meta: Meta<typeof OrgDecisionTypesPanel> = {
  title: "Modules/Decisions/OrgDecisionTypesPanel",
  component: OrgDecisionTypesPanel,
  args: { orgId: ORG_ID },
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj<typeof OrgDecisionTypesPanel>;

export const ListsTypes: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(DEFAULTS);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByDisplayValue("Architecture")).toBeInTheDocument());
    await expect(canvas.getByDisplayValue("Strategy")).toBeInTheDocument();
  },
};

export const AddTypeUsesTheDecisionEndpoint: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(DEFAULTS);
    spyOn(api, "post").mockResolvedValue({ id: "t3", name: "Regulatory", is_active: true });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await openAddDialog(canvas, "Add Decision type");
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Regulatory");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(URL, { name: "Regulatory" }));
  },
};

export const DarkTheme: Story = { ...ListsTypes, globals: { theme: "dark" } };
