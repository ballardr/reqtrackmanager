import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { ReinstateWindow } from "../api/endReasons";
import { withToast } from "../testing/storybook-helpers";
import { OrgEndReasonsPanel, ReinstateWindowPanel } from "./EndSettingsPanels";

const INHERITED: ReinstateWindow = { has_setting: false, days: null, effective_days: 30, effective_source: "server default" };

const meta: Meta<typeof ReinstateWindowPanel> = {
  title: "Components/EndSettingsPanels",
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
    await userEvent.click(canvas.getByRole("button", { name: "Save reinstate window" }));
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
    await userEvent.click(canvas.getByRole("button", { name: "Save reinstate window" }));
    await waitFor(() => expect(put).toHaveBeenLastCalledWith("/api/v1/projects/project-1/reinstate-window", { days: 0 }));
    await userEvent.selectOptions(mode, "unlimited");
    await userEvent.click(canvas.getByRole("button", { name: "Save reinstate window" }));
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
    await userEvent.click(canvas.getByRole("button", { name: "Save reinstate window" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("/api/v1/projects/project-1/reinstate-window"));
  },
};

/** The organisation's reasons list each reason with its kind, chosen from the closed list and never typed. */
export const OrganisationReasons: StoryObj<typeof OrgEndReasonsPanel> = {
  render: () => <OrgEndReasonsPanel orgId="org-1" />,
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([
      { id: "t1", name: "Superseded", kind: "superseded", is_active: true, display_order: 1 },
      { id: "t2", name: "Revoked", kind: "revoked", is_active: true, display_order: 2 },
    ]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const kinds = await canvas.findAllByRole("combobox", { name: "Kind" });
    await expect(kinds.map((kind) => (kind as HTMLSelectElement).selectedOptions[0].textContent)).toEqual(["Superseded", "Revoked"]);
    await expect(canvas.queryByRole("textbox", { name: "Kind" })).not.toBeInTheDocument();
  },
};

/** A new reason names its kind from the closed list. */
export const AddsAReasonWithAKind: StoryObj<typeof OrgEndReasonsPanel> = {
  render: () => <OrgEndReasonsPanel orgId="org-1" />,
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([]);
  },
  play: async ({ canvasElement }) => {
    const create = spyOn(api, "post").mockResolvedValue({ id: "t9", name: "Did not follow policy X", kind: "other", is_active: true, display_order: 1 });
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /^Add / }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Did not follow policy X");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Kind" }), "other");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(create).toHaveBeenCalledWith(expect.stringContaining("/org-1/"), expect.objectContaining({ name: "Did not follow policy X", kind: "other" })));
  },
};
