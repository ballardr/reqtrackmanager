import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildProjectDefinitions, buildRefusedStatus } from "../../testing/projectDefinitionFixtures";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { TextStress } from "../../testing/TextStress";
import { ProjectRulesPanel } from "./ProjectRulesPanel";
import { buildRule, buildRuleOptions, RULE_PROJECT_ID } from "./ruleFixtures";
import type { EffectiveRule } from "./ruleTypes";

const RULES: EffectiveRule[] = [
  buildRule(),
  buildRule({
    id: "rule-2", name: "Safety: verification", source: "profile", source_name: "Safety", can_edit: false, can_hide: true,
    level: "warning", enforced_at: [],
  }),
  buildRule({ id: "rule-3", name: "Hidden rule", source: "profile", source_name: "Safety", can_edit: false, can_hide: true, hidden: true }),
];

function mockApis(rules: () => EffectiveRule[] = () => RULES, canManage = true) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/rules/options") || path.endsWith("/matrices/options")) return buildRuleOptions();
    if (path.endsWith("/rules")) return { can_manage: canManage, rules: rules() };
    throw new Error(`Unmocked GET: ${path}`);
  });
  spyOn(api, "post").mockResolvedValue({});
}

const meta: Meta<typeof ProjectRulesPanel> = {
  title: "Modules/Traceability/ProjectRulesPanel",
  component: ProjectRulesPanel,
  args: { projectId: RULE_PROJECT_ID },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/"), withToast()],
};
export default meta;

type Story = StoryObj<typeof ProjectRulesPanel>;

/** Each rule shows where it comes from, where it is enforced and what the person may do; hidden ones can be restored. */
export const ListsRulesInEffect: Story = {
  beforeEach: () => { mockApis(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Traceability rules" });
    await expect(within(table).getAllByText("Stage baselines").length).toBeGreaterThan(0);
    await expect(within(table).getByText("Hidden")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Add organisation defaults (1)" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Actions for Safety: verification" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Hide in this project" }));
    await userEvent.click(await within(document.body).findByRole("button", { name: "Hide" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`/api/v1/projects/${RULE_PROJECT_ID}/modules/traceability/rules/rule-2/hide`));
  },
};

/** A manager starts a rule from a template; the editor opens with the project's own types. */
export const StartsARuleFromATemplate: Story = {
  beforeEach: () => { mockApis(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const page = within(document.body);
    await canvas.findByRole("table", { name: "Traceability rules" });
    await userEvent.click(canvas.getByRole("button", { name: "More ways to add a rule" }));
    await userEvent.click(await page.findByRole("menuitem", { name: "New rule from template" }));
    const chooser = within(await page.findByRole("dialog", { name: "New rule from template" }));
    await userEvent.selectOptions(chooser.getByRole("combobox", { name: "Template" }), "project_derives");
    await userEvent.click(chooser.getByRole("button", { name: "Continue" }));
    const editor = within(await page.findByRole("dialog", { name: "New rule" }));
    await expect(editor.getByRole("combobox", { name: "Sub-type" })).toHaveValue("Project Requirement");
  },
};

/** A person who may not manage rules sees them read only. */
export const ReadOnly: Story = {
  beforeEach: () => { mockApis(() => [buildRule({ can_edit: false })], false); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Traceability rules" });
    await expect(canvas.queryByRole("button", { name: "New rule" })).not.toBeInTheDocument();
    // The requirement is worded from the choices every member may read.
    await expect(await canvas.findByText(/at least 1 link from the record/)).toBeInTheDocument();
  },
};

export const Empty: Story = {
  beforeEach: () => { mockApis(() => []); },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/No traceability rule applies to this project/)).toBeInTheDocument();
  },
};

/** Long and unbroken names leave the table's shape unchanged. */
export const LongText: Story = {
  beforeEach: () => {
    let reads = 0;
    mockApis(() => {
      const long = reads++ > 0;
      return RULES.map((rule) => ({ ...rule, name: stressText(long, rule.name), source_name: rule.source_name ? stressText(long, rule.source_name, "word") : null }));
    });
  },
  render: () => <TextStress width={1100} render={() => <ProjectRulesPanel projectId={RULE_PROJECT_ID} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table", { name: "Traceability rules" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

/** A project that may not define rules is told so, offers no new rule and lets its own only be deleted. */
export const NotAllowedToDefineItsOwn: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/definition-control")) {
        return buildProjectDefinitions([buildRefusedStatus({ kind: "traceability_rule", label: "traceability rules" })]);
      }
      if (path.endsWith("/rules/options")) return buildRuleOptions();
      return { can_manage: true, rules: [buildRule({ can_edit: false, in_effect: false, enforced_at: [] })] };
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await within(await canvas.findByRole("table", { name: "Traceability rules" })).findByText("Not in effect")).toBeInTheDocument();
    await waitFor(() => expect(canvas.queryByRole("button", { name: "New rule" })).not.toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: `Actions for ${buildRule().name}` }));
    const menu = within(document.body);
    await expect(await menu.findByRole("menuitem", { name: "Delete rule" })).toBeInTheDocument();
    await expect(menu.queryByRole("menuitem", { name: "Edit rule" })).not.toBeInTheDocument();
  },
};

/** The Export row writes every rule row in effect for the project, whoever owns it. */
export const ExportsTheRulesInEffect: Story = {
  beforeEach: () => { mockApis(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Traceability rules" });
    const policyFile = { format: "reqtrack-governance-policies", version: 1, profiles: [] };
    const get = spyOn(api, "get").mockResolvedValue(policyFile);
    spyOn(URL, "createObjectURL").mockReturnValue("blob:story");
    spyOn(URL, "revokeObjectURL").mockReturnValue(undefined);
    await userEvent.click(canvas.getByRole("button", { name: "List actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Export rules" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith(
      `/api/v1/projects/${RULE_PROJECT_ID}/modules/traceability/policy-files/export?include_own_policies=true&kind=traceability%3Atraceability_rules&scope=in_effect`,
    ));
  },
};

/** A reader without the right to manage governance is offered no Export row. */
export const ReaderHasNoExportRow: Story = {
  beforeEach: () => { mockApis(() => RULES, false); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Traceability rules" });
    await expect(canvas.queryByRole("button", { name: "List actions" })).not.toBeInTheDocument();
  },
};
