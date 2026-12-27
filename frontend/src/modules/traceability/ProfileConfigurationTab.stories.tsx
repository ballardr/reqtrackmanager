import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import {
  buildProfileConfiguration, CONFIGURATION_ROWS, CONFIGURATION_SETTING_ROWS, mockGets, ORG_ID, PROFILE_ID, profileConfigurationUrl, RULE_DEMANDS,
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
    await expect(list.getByText("Blocking")).toBeInTheDocument();
    await expect(list.getByText("Check · A compliance standard is assigned")).toBeInTheDocument();
    await expect(list.getByText("Warning")).toBeInTheDocument();
  },
};

export const AddingACheckSavesTheWholeList: Story = {
  play: async ({ canvasElement }) => {
    const added = { kind: "check", key: "workflow_capture:diagram_present", sub_component: null, level: "informational", enforcement: "check" };
    spyOn(api, "put").mockResolvedValue(buildProfileConfiguration([...CONFIGURATION_ROWS, added as never]));
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add requirement" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Require a check to pass" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Require a check to pass" }));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Check/ }), "workflow_capture:diagram_present");
    await userEvent.click(dialog.getByRole("radio", { name: "Note" }));
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(profileConfigurationUrl, { rows: [...CONFIGURATION_ROWS, added] }));
    await expect(await within(document.body).findByText("Configuration requirements saved.")).toBeInTheDocument();
  },
};

export const AddingAPartOfAModule: Story = {
  play: async ({ canvasElement }) => {
    const added = { kind: "module", key: "compliance", sub_component: "assessments", level: "warning", enforcement: "check" };
    spyOn(api, "put").mockResolvedValue(buildProfileConfiguration([...CONFIGURATION_ROWS, added as never]));
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add requirement" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Require a module" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Require a module" }));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Module/ }), "compliance");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Part" }), "assessments");
    await userEvent.click(dialog.getByRole("radio", { name: "Warning" }));
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(profileConfigurationUrl, { rows: [...CONFIGURATION_ROWS, added] }));
  },
};

export const AddingALockedSettingSavesItsValue: Story = {
  play: async ({ canvasElement }) => {
    const added = {
      kind: "setting", key: "workflow_capture:content_rule", sub_component: null, level: "required", enforcement: "lock", value: "steps_required",
    };
    spyOn(api, "put").mockResolvedValue(buildProfileConfiguration([...CONFIGURATION_ROWS, added as never]));
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add requirement" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Require a setting value" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Require a setting value" }));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /^Setting/ }), "workflow_capture:content_rule");
    await expect(dialog.getByRole("button", { name: "Add" })).toBeDisabled();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Required value/ }), "steps_required");
    await userEvent.click(dialog.getByRole("radio", { name: "Set and lock" }));
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(profileConfigurationUrl, { rows: [...CONFIGURATION_ROWS, added] }));
  },
};

export const ASettingThatCanOnlyBeCheckedOffersNoAction: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Add requirement" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Require a setting value" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Require a setting value" }));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /^Setting/ }), "core:allow_ai_approvals");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Required value/ }), dialog.getByRole<HTMLSelectElement>("combobox", { name: /Required value/ }).options[1].value);
    await expect(dialog.queryByRole("radiogroup", { name: "When a project does not hold the value" })).not.toBeInTheDocument();
    await expect(dialog.getByRole("status")).toBeInTheDocument();
  },
};

export const SettingRowsShowTheirActionAndValue: Story = {
  beforeEach: () => mockGets({ [profileConfigurationUrl]: buildProfileConfiguration(CONFIGURATION_SETTING_ROWS) }),
  play: async ({ canvasElement }) => {
    const list = within(await within(canvasElement).findByRole("list", { name: "Configuration requirements" }));
    await expect(list.getByText("Setting · Workflow flow check")).toBeInTheDocument();
    await expect(list.getByText("Blocking · Set and lock · Steps required")).toBeInTheDocument();
    await expect(list.getByText("Warning · Set once · Stage: Horizon")).toBeInTheDocument();
  },
};

export const ApplyNowAsksThenWritesToTheProjects: Story = {
  beforeEach: () => mockGets({ [profileConfigurationUrl]: buildProfileConfiguration(CONFIGURATION_SETTING_ROWS) }),
  play: async ({ canvasElement }) => {
    spyOn(api, "post").mockResolvedValue({ results: [{ project_id: "p1", key: "core:terminology", outcome: "applied", message: "" }] });
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "More configuration actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Apply now" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Apply configuration requirements" }));
    await userEvent.click(dialog.getByRole("button", { name: "Apply now" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${profileConfigurationUrl}/apply`));
    await expect(await within(document.body).findByText("Applied 1, unchanged 0, skipped 0, refused 0 across 1 project.")).toBeInTheDocument();
  },
};

export const ApplyNowIsAbsentWhenNothingWritesAValue: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("list", { name: "Configuration requirements" });
    await userEvent.click(await canvas.findByRole("button", { name: "More configuration actions" }));
    const menu = within(document.body);
    await expect(await menu.findByRole("menuitem", { name: "Export configuration requirements" })).toBeInTheDocument();
    await expect(menu.queryByRole("menuitem", { name: "Apply now" })).not.toBeInTheDocument();
  },
};

export const AddNeedsAChoice: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Add requirement" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Require a module" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Require a module" }));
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
    await expect(await within(canvasElement).findByText(/^No requirement is set\. A requirement states what a project this profile reaches must have/)).toBeInTheDocument();
  },
};

export const TheSummaryStatesWhatTheRequirementDoes: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Add requirement" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Require a module" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Require a module" }));
    await expect(dialog.queryByRole("status")).not.toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Module/ }), "compliance");
    await userEvent.click(dialog.getByRole("radio", { name: "Turn on and lock" }));
    await expect(dialog.getByRole("status")).toHaveTextContent(
      "Every project this profile reaches must have Compliance switched on. It is switched on and cannot be switched off. A gap also refuses a stage or manual baseline.",
    );
    await expect(requiredCaptions(document.body)).toEqual(["Module"]);
  },
};

/** What a Blocking rule needs is listed with its rules and offers no change; what the rules recommend opens as a new requirement. */
export const ShowsWhatTheTraceabilityRulesAskFor: Story = {
  beforeEach: () => mockGets({ [profileConfigurationUrl]: buildProfileConfiguration(CONFIGURATION_ROWS, RULE_DEMANDS) }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const held = within(await canvas.findByRole("list", { name: "Required by traceability rules" }));
    await expect(held.getByText("Type name · Requirement: Safety Requirement")).toBeInTheDocument();
    await expect(held.getByText("Required by the rules “Safety Requirement has an Action”, “Requirement is shown in a Workflow”")).toBeInTheDocument();
    await expect(held.queryByRole("button")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Add to required setup: Action: Inspection" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Require a type name" }));
    await expect(dialog.getByLabelText(/Type name/, { selector: "input" })).toHaveValue("Inspection");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await expect(canvas.queryByRole("list", { name: "Recommended by traceability rules" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Actions for Action: Inspection" })).toBeInTheDocument();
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
        const data = buildProfileConfiguration(CONFIGURATION_ROWS, RULE_DEMANDS.map((d) => ({ ...d })));
        if (calls++ % 2 === 1) {
          data.modules[0].name = STRESS_TEXT.name;
          data.checks[0].name = STRESS_TEXT.word;
          data.settings[0].name = STRESS_TEXT.name;
          data.rule_demands[1] = { ...data.rule_demands[1], name: STRESS_TEXT.name, rules: [STRESS_TEXT.word, STRESS_TEXT.name] };
          data.rule_demands[2] = { ...data.rule_demands[2], name: STRESS_TEXT.word, rules: [STRESS_TEXT.name] };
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
