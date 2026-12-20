import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { ReinstateWindow } from "../api/withdrawalReasons";
import { withToast } from "../testing/storybook-helpers";
import { OrgWithdrawalReasonsPanel, ReinstateWindowPanel } from "./WithdrawalSettingsPanels";

const INHERITED: ReinstateWindow = { has_setting: false, days: null, effective_days: 30, effective_source: "server default" };

const meta: Meta<typeof ReinstateWindowPanel> = {
  title: "Components/WithdrawalSettingsPanels",
  component: ReinstateWindowPanel,
  decorators: [withToast(), (Story) => <div style={{ maxWidth: 640 }}><Story /></div>],
  args: { projectId: "project-1" },
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(INHERITED);
  },
};
export default meta;

type Story = StoryObj<typeof ReinstateWindowPanel>;

/** A tier with no setting of its own shows the window in force and where it comes from. */
export const Inherited: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("In force: 30 days (server default).")).toBeInTheDocument();
    await expect(canvas.queryByLabelText("Days")).not.toBeInTheDocument();
  },
};

/** A number of days is saved as that count. */
export const SettingDays: Story = {
  play: async ({ canvasElement }) => {
    const put = spyOn(api, "put").mockResolvedValue({ has_setting: true, days: 14, effective_days: 14, effective_source: "this project" });
    const canvas = within(canvasElement);
    await userEvent.selectOptions(await canvas.findByLabelText(/^Window/), "days");
    const days = await canvas.findByLabelText("Days");
    await userEvent.clear(days);
    await userEvent.type(days, "14");
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(put).toHaveBeenCalledWith("/api/v1/projects/project-1/reinstate-window", { days: 14 }));
    await expect(await canvas.findByText("In force: 14 days (this project).")).toBeInTheDocument();
  },
};

/** Never is saved as zero days and No limit as no day count. */
export const NeverAndNoLimit: Story = {
  play: async ({ canvasElement }) => {
    const put = spyOn(api, "put").mockResolvedValue({ has_setting: true, days: 0, effective_days: 0, effective_source: "this project" });
    const canvas = within(canvasElement);
    const mode = await canvas.findByLabelText(/^Window/);
    await userEvent.selectOptions(mode, "never");
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(put).toHaveBeenLastCalledWith("/api/v1/projects/project-1/reinstate-window", { days: 0 }));
    await userEvent.selectOptions(mode, "unlimited");
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(put).toHaveBeenLastCalledWith("/api/v1/projects/project-1/reinstate-window", { days: null }));
  },
};

/** Returning to Inherited removes the tier's own setting. */
export const BackToInherited: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ has_setting: true, days: 7, effective_days: 7, effective_source: "this project" });
  },
  play: async ({ canvasElement }) => {
    const remove = spyOn(api, "delete").mockResolvedValue(INHERITED);
    const canvas = within(canvasElement);
    const mode = await canvas.findByLabelText(/^Window/);
    await waitFor(() => expect(mode).toHaveValue("days"));
    await userEvent.selectOptions(mode, "inherit");
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("/api/v1/projects/project-1/reinstate-window"));
  },
};

/** The organisation's reasons list each reason with its kind. */
export const OrganisationReasons: StoryObj<typeof OrgWithdrawalReasonsPanel> = {
  render: () => <OrgWithdrawalReasonsPanel orgId="org-1" />,
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([
      { id: "t1", name: "Superseded", kind: "superseded", is_active: true, display_order: 1 },
      { id: "t2", name: "Revoked", kind: "revoked", is_active: true, display_order: 2 },
    ]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByDisplayValue("Superseded")).toBeInTheDocument();
    await expect(await canvas.findByDisplayValue("Revoked")).toBeInTheDocument();
  },
};
