import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { fieldWidthViolations } from "../../testing/fieldWidths";
import { withToast } from "../../testing/storybook-helpers";
import type { WorkflowTypeSettingsApi } from "./api";
import { OrgWorkflowTypeRulePanel, ProjectWorkflowTypeRulePanel } from "./WorkflowTypeRulePanel";
import { withOpenSettingCards } from "./settingCardsStory";
import { ORG_ID, PROJECT_ID } from "./workflowFixtures";

const OPTIONS = ["Optional", "Required to submit or approve", "Required when created"];

function client(overrides: Partial<WorkflowTypeSettingsApi> = {}): WorkflowTypeSettingsApi {
  return {
    project: async () => ({ type_rule: "optional", source: "default", own_type_rule: null, organization_default: "optional", locked: false }),
    setProject: fn(async (_id: string, rule) => ({
      type_rule: rule ?? "optional", source: rule ? "project" : "default", own_type_rule: rule, organization_default: "optional", locked: false,
    })),
    organization: async () => ({ type_rule: "optional", locked: false }),
    setOrganization: fn(async (_id: string, settings) => settings),
    ...overrides,
  } as WorkflowTypeSettingsApi;
}

/** The "Workflow type" group of Workflow Settings: whether a workflow needs a type, and from when. */
const meta: Meta = {
  title: "Modules/WorkflowCapture/WorkflowTypeRulePanel",
  decorators: [withOpenSettingCards, withToast()],
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj;

/** A project's own choice is stored when it is made, and the Module default pill goes once the project's own value is set. */
export const ProjectChoosesARule: Story = {
  render: () => <ProjectWorkflowTypeRulePanel projectId={PROJECT_ID} client={client()} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const select = await canvas.findByRole("combobox", { name: "Type of a workflow" });
    await expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(OPTIONS);
    await expect(canvas.getByText("Module default")).toBeInTheDocument();
    await userEvent.selectOptions(select, "required_on_create");
    await waitFor(() => expect(canvas.queryByText("Module default")).not.toBeInTheDocument());
    await expect(await within(document.body).findByText("Type rule saved.")).toBeInTheDocument();
    await expect(fieldWidthViolations(canvasElement)).toEqual([]);
  },
};

/** An organisation that locks the rule shows a project its value as text with the reason. */
export const ProjectSeesALockedRule: Story = {
  render: () => (
    <ProjectWorkflowTypeRulePanel
      projectId={PROJECT_ID}
      client={client({
        project: async () => ({
          type_rule: "required_to_approve", source: "organization", own_type_rule: null, organization_default: "required_to_approve", locked: true,
        }),
      })}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByText("The organisation does not let projects change the type rule.");
    await expect(canvas.queryByRole("combobox", { name: "Type of a workflow" })).not.toBeInTheDocument();
    await expect(canvas.getByText("Required to submit or approve")).toBeInTheDocument();
  },
};

/** The organisation sets the default and may stop projects choosing. */
export const OrganisationSetsTheDefaultAndLocksIt: Story = {
  render: () => <OrgWorkflowTypeRulePanel orgId={ORG_ID} client={client()} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const select = await canvas.findByRole("combobox", { name: "Type of a workflow" });
    await userEvent.selectOptions(select, "required_to_approve");
    await waitFor(() => expect(select).toHaveValue("required_to_approve"));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Projects cannot change the type rule" }));
    await waitFor(() => expect(canvas.getByRole("checkbox", { name: "Projects cannot change the type rule" })).toBeChecked());
    await expect(fieldWidthViolations(canvasElement)).toEqual([]);
  },
};
