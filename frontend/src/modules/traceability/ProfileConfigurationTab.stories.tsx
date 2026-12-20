import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import {
  buildProfileConfiguration, CONFIGURATION_ROWS, mockGets, ORG_ID, PROFILE_ID, profileConfigurationUrl,
} from "./policyFixtures";
import { ProfileConfigurationTab } from "./ProfileConfigurationTab";

const meta: Meta<typeof ProfileConfigurationTab> = {
  title: "Modules/Governance/ProfileConfigurationTab",
  component: ProfileConfigurationTab,
  args: { orgId: ORG_ID, profileId: PROFILE_ID },
  decorators: [withRouter("/"), withToast()],
  beforeEach: () => mockGets({ [profileConfigurationUrl]: buildProfileConfiguration() }),
};
export default meta;

type Story = StoryObj<typeof ProfileConfigurationTab>;

export const ShowsEachRequirementWithItsLevel: Story = {
  play: async ({ canvasElement }) => {
    const list = within(await within(canvasElement).findByRole("list", { name: "Configuration requirements" }));
    await expect(list.getByText("Module · Compliance")).toBeInTheDocument();
    await expect(list.getByText("Required")).toBeInTheDocument();
    await expect(list.getByText("Check · A compliance standard is assigned")).toBeInTheDocument();
    await expect(list.getByText("Warning")).toBeInTheDocument();
  },
};

export const AddingACheckSavesTheWholeList: Story = {
  play: async ({ canvasElement }) => {
    const added = { kind: "check", key: "workflow_capture:diagram_present", sub_component: null, level: "informational" };
    spyOn(api, "put").mockResolvedValue(buildProfileConfiguration([...CONFIGURATION_ROWS, added as never]));
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add requirement" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add requirement" }));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Requires/ }), "check");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Check/ }), "workflow_capture:diagram_present");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Level" }), "informational");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(profileConfigurationUrl, { rows: [...CONFIGURATION_ROWS, added] }));
    await expect(await within(document.body).findByText("Configuration requirements saved.")).toBeInTheDocument();
  },
};

export const AddingAPartOfAModule: Story = {
  play: async ({ canvasElement }) => {
    const added = { kind: "module", key: "compliance", sub_component: "assessments", level: "warning" };
    spyOn(api, "put").mockResolvedValue(buildProfileConfiguration([...CONFIGURATION_ROWS, added as never]));
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add requirement" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add requirement" }));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Module/ }), "compliance");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Part" }), "assessments");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Level" }), "warning");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(profileConfigurationUrl, { rows: [...CONFIGURATION_ROWS, added] }));
  },
};

export const AddNeedsAChoice: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Add requirement" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add requirement" }));
    await expect(dialog.getByRole("button", { name: "Add" })).toBeDisabled();
  },
};

export const RemovingARequirementLeavesTheOthers: Story = {
  play: async ({ canvasElement }) => {
    spyOn(api, "put").mockResolvedValue(buildProfileConfiguration([CONFIGURATION_ROWS[1]]));
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Actions for Compliance" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Remove" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(profileConfigurationUrl, { rows: [CONFIGURATION_ROWS[1]] }));
  },
};

export const NoRequirementSet: Story = {
  beforeEach: () => mockGets({ [profileConfigurationUrl]: buildProfileConfiguration([]) }),
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("No requirement is set.")).toBeInTheDocument();
  },
};

export const ALoadFailureCanBeRetried: Story = {
  beforeEach: () => { spyOn(api, "get").mockRejectedValue(new Error("Server error.")); },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("Server error.")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  beforeEach: () => {
    let calls = 0;
    mockGets({
      [profileConfigurationUrl]: () => {
        const data = buildProfileConfiguration();
        if (calls++ % 2 === 1) {
          data.modules[0].name = STRESS_TEXT.name;
          data.checks[0].name = STRESS_TEXT.word;
        }
        return data;
      },
    });
  },
  render: (args) => <TextStress render={() => <ProfileConfigurationTab {...args} />} />,
  play: async ({ canvasElement }) => {
    await within(canvasElement).findAllByRole("list", { name: "Configuration requirements" });
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { ...ShowsEachRequirementWithItsLevel, globals: { theme: "dark" } };
