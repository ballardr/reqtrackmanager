import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildProject, withRouter, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import {
  buildProjectConfiguration, CONFIGURATION_ROWS, mockGets, ORG_ID, PROJECT_ID, projectConfigurationUrl,
} from "./policyFixtures";
import { ProjectConfigurationPanel } from "./ProjectConfigurationPanel";

const reads = (data = buildProjectConfiguration()) => ({
  [projectConfigurationUrl]: data,
  [`/api/v1/projects/${PROJECT_ID}`]: buildProject({ id: PROJECT_ID, organization_id: ORG_ID }),
});

const meta: Meta<typeof ProjectConfigurationPanel> = {
  title: "Modules/Governance/ProjectConfigurationPanel",
  component: ProjectConfigurationPanel,
  args: { projectId: PROJECT_ID },
  decorators: [withRouter("/"), withToast()],
  beforeEach: () => mockGets(reads()),
};
export default meta;

type Story = StoryObj<typeof ProjectConfigurationPanel>;

export const ShowsTheRequirementsInForceWithSources: Story = {
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Configuration requirements in force" }));
    const row = table.getByRole("cell", { name: "Compliance" }).closest("tr")!;
    await expect(within(row).getByText("Required")).toBeInTheDocument();
    await expect(within(row).getByText("This project")).toBeInTheDocument();
  },
};

export const ShowsHowEachRequirementStandsToAManager: Story = {
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Configuration requirement status" }));
    await expect(table.getByText("Met")).toBeInTheDocument();
    await expect(table.getByText("No compliance standard is assigned to the project.")).toBeInTheDocument();
    await expect(table.getByText("Module not enabled")).toBeInTheDocument();
    await expect(table.getByText("Workflow Capture is not enabled in this project.")).toBeInTheDocument();
  },
};

export const SavingSendsTheProjectsOwnRequirements: Story = {
  play: async ({ canvasElement }) => {
    spyOn(api, "put").mockResolvedValue(buildProjectConfiguration(true, [CONFIGURATION_ROWS[1]]));
    const canvas = within(canvasElement);
    const form = within(await canvas.findByRole("region", { name: "Project requirements" }));
    await userEvent.click(form.getByRole("button", { name: "Actions for Compliance" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Remove" }));
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(projectConfigurationUrl, { rows: [CONFIGURATION_ROWS[1]] }));
    await expect(await within(document.body).findByText("Configuration requirements saved.")).toBeInTheDocument();
  },
};

export const UseInheritedValueFollowsTheParentProject: Story = {
  play: async ({ canvasElement }) => {
    spyOn(api, "put").mockResolvedValue(buildProjectConfiguration(true, null));
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Use inherited value" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(projectConfigurationUrl, { rows: null }));
    await expect(await canvas.findByText("Inherited from Programme Atlas")).toBeInTheDocument();
  },
};

export const AReaderWhoCannotManageSeesOnlyWhatApplies: Story = {
  beforeEach: () => mockGets(reads(buildProjectConfiguration(false))),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Configuration requirements in force" });
    await expect(canvas.queryByRole("table", { name: "Configuration requirement status" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("region", { name: "Project requirements" })).not.toBeInTheDocument();
  },
};

export const NoRequirementInForce: Story = {
  beforeEach: () => mockGets(reads({ ...buildProjectConfiguration(false), effective: [] })),
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("No requirement is set for this project.")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  beforeEach: () => {
    let calls = 0;
    mockGets({
      ...reads(),
      [projectConfigurationUrl]: () => {
        const data = buildProjectConfiguration(true);
        if (calls++ % 2 === 1) {
          data.modules[0].name = STRESS_TEXT.name;
          data.results[0].name = STRESS_TEXT.name;
          data.results[1].failures[0].message = STRESS_TEXT.name;
          data.effective[0].source = STRESS_TEXT.name;
        }
        return data;
      },
    });
  },
  render: (args) => <TextStress render={() => <ProjectConfigurationPanel {...args} />} width={900} />,
  play: async ({ canvasElement }) => {
    await within(canvasElement).findAllByRole("table", { name: "Configuration requirements in force" });
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { ...ShowsTheRequirementsInForceWithSources, globals: { theme: "dark" } };
