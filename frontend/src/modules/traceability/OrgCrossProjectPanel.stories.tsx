import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { withToast } from "../../testing/storybook-helpers";
import { OrgCrossProjectPanel } from "./OrgCrossProjectPanel";

const ORG_ID = "org-1";
const URL = `/api/v1/orgs/${ORG_ID}/modules/traceability/cross-project-settings`;

const meta: Meta<typeof OrgCrossProjectPanel> = {
  title: "Modules/Traceability/OrgCrossProjectPanel",
  component: OrgCrossProjectPanel,
  args: { orgId: ORG_ID },
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj<typeof OrgCrossProjectPanel>;

const FIELD = "Links counted on status screens";

/** The saved choice is selected and there is nothing to save. */
export const ShowsTheChoice: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ counting: "viewer" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("combobox", { name: FIELD })).toHaveValue("viewer"));
    await expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled();
  },
};

/** Counting every linked project is saved and confirmed. */
export const SavesEveryProject: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ counting: "viewer" });
    spyOn(api, "put").mockResolvedValue({ counting: "everyone" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: FIELD }), "everyone");
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(URL, { counting: "everyone" }));
    await expect(await within(document.body).findByText("The cross-project setting is saved.")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled();
  },
};

/** A refused save shows the server's message beside Save. */
export const SaveFailureShowsAnError: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ counting: "viewer" });
    spyOn(api, "put").mockRejectedValue(new Error("The setting could not be changed."));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: FIELD }), "everyone");
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await expect(await canvas.findByText("The setting could not be changed.")).toBeInTheDocument();
  },
};

/** A failed read offers Retry. */
export const LoadFailure: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("down"));
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("The cross-project setting could not be loaded.")).toBeInTheDocument();
  },
};

export const DarkTheme: Story = { ...ShowsTheChoice, globals: { theme: "dark" } };
