import type { Meta, StoryObj } from "@storybook/react-vite";
import { addRecordType } from "../testing/addRecordType";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildApprovalSeparationApi } from "../testing/approvalSeparationFixtures";
import { freshArgs } from "../testing/freshArgs";
import { buildLifecyclesApi, buildOrgLifecycle, buildOrgSkip, buildProjectLifecycles } from "../testing/lifecycleFixtures";
import { buildStalePolicyApi } from "../testing/stalePolicyFixtures";
import { chooseRowMenuItem, openRowMenu } from "../testing/rowMenu";
import { withRouter } from "../testing/storybook-helpers";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { OrgLifecyclesPanel } from "./OrgLifecyclesPanel";

/**
 * Organisation Administration, Lifecycles: one table of rules, with a checkbox per optional state that makes it required
 * in every project, the ban on skipping steps, and per row the projects that are exempt from the rule.
 */
const PAIN_POINT_ACTIONS = "Actions for Pain Point (Context & Strategy)";
const ALL_TYPES_ACTIONS = "Actions for All record types";

const projects = [
  { id: "p-solo", name: "Solo project", code: "SOLO" },
  { id: "p-team", name: "Team project", code: "TEAM" },
];

const SOLO_EXEMPTION = { project_id: "p-solo", project_name: "Solo project", project_code: "SOLO", include_children: false };

const fakes = freshArgs({
  api: () => buildLifecyclesApi(buildProjectLifecycles([]), [buildOrgLifecycle()]),
  separationApi: () => buildApprovalSeparationApi(),
  staleApi: () => buildStalePolicyApi(),
});

const meta: Meta<typeof OrgLifecyclesPanel> = {
  title: "Components/OrgLifecyclesPanel",
  component: OrgLifecyclesPanel,
  decorators: [withRouter("/")],
  beforeEach: fakes.beforeEach,
  args: {
    organizationId: "org-1",
    ...fakes.args,
    loadProjects: async () => projects,
  },
};
export default meta;

type Story = StoryObj<typeof OrgLifecyclesPanel>;

/** The ban on skipping steps and each record type are rows of one table, each with its rule and its exempt projects. */
export const RulesAreOneTable: Story = {
  play: async ({ canvasElement }) => {
    await addRecordType(within(canvasElement), "Pain Point (Context & Strategy)");
    // The row menu of a type added and not yet given a rule offers one Remove entry.
    const menu = await openRowMenu(within(canvasElement), PAIN_POINT_ACTIONS);
    await expect(menu.getAllByRole("menuitem", { name: "Remove record type row" })).toHaveLength(1);
    await userEvent.keyboard("{Escape}");
    const table = within(await within(canvasElement).findByRole("table", { name: "Lifecycle rules by record type" }));
    const rows = table.getAllByRole("row").slice(1);
    await expect(rows).toHaveLength(2);
    await expect(within(rows[0]).getByRole("checkbox", { name: "Do not allow skipping steps" })).toBeInTheDocument();
    await expect(within(rows[1]).getByRole("checkbox", { name: "Require Triaged" })).toBeInTheDocument();
    await expect(table.getByRole("columnheader", { name: /Exempt projects/ })).toBeInTheDocument();
  },
};

export const RequiringAState: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await addRecordType(canvas, "Pain Point (Context & Strategy)");
    await userEvent.click(await canvas.findByRole("checkbox", { name: "Require Triaged" }));
    await expect(args.api!.setRequired).not.toHaveBeenCalled();
    await userEvent.click(canvas.getByRole("button", { name: "Save lifecycle rules" }));
    await waitFor(() => expect(args.api!.setRequired).toHaveBeenCalledWith("org-1", "pain_point", ["triaged"]));
    await expect(await canvas.findByRole("checkbox", { name: "Require Triaged" })).toBeChecked();
  },
};

/** Emptying a rule by unticking its last state keeps the row, marked Not saved, until the person removes it. */
export const EmptyingARuleKeepsItsRowInView: Story = {
  args: {
    api: (() => {
      let current = buildOrgLifecycle({ required: ["triaged"] });
      const base = buildLifecyclesApi(buildProjectLifecycles([]), [current]);
      return {
        ...base,
        organization: fn(async () => [current]),
        setRequired: fn(async (_org: string, _type: string, required: string[]) => { current = { ...current, required }; return [current]; }),
      };
    })(),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("checkbox", { name: "Require Triaged" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save lifecycle rules" }));
    await waitFor(() => expect(args.api!.setRequired).toHaveBeenCalledWith("org-1", "pain_point", []));
    await expect(await canvas.findByText("Not saved")).toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Require Triaged" })).not.toBeChecked();
    await chooseRowMenuItem(canvas, PAIN_POINT_ACTIONS, "Remove record type row");
    await waitFor(() => expect(canvas.queryByRole("checkbox", { name: "Require Triaged" })).not.toBeInTheDocument());
  },
};

export const ExemptingAProjectAndItsNestedProjects: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await addRecordType(canvas, "Pain Point (Context & Strategy)");
    await expect(await canvas.findByRole("table", { name: "Lifecycle rules by record type" })).toBeInTheDocument();
    await chooseRowMenuItem(canvas, PAIN_POINT_ACTIONS, "Exempt a project");
    const dialog = within(await within(document.body).findByRole("dialog"));
    await userEvent.selectOptions(await dialog.findByRole("combobox", { name: /Project/ }), "p-solo");
    await userEvent.click(dialog.getByRole("checkbox", { name: "Include nested projects" }));
    await userEvent.click(dialog.getByRole("button", { name: "Exempt a project" }));
    await waitFor(() => expect(args.api!.addExemption).toHaveBeenCalledWith("org-1", "pain_point", "p-solo", true));
    await expect(await canvas.findByText("SOLO Solo project")).toBeInTheDocument();
    await expect(canvas.getByText("Includes nested projects")).toBeInTheDocument();
  },
};

export const RemovingAnExemption: Story = {
  args: {
    api: buildLifecyclesApi(buildProjectLifecycles([]), [buildOrgLifecycle({
      required: ["triaged"],
      exemptions: [{ project_id: "p-solo", project_name: "Solo project", project_code: "SOLO", include_children: false }],
    })]),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("SOLO Solo project")).toBeInTheDocument();
    await chooseRowMenuItem(canvas, PAIN_POINT_ACTIONS, "Remove the exemption of Solo project", "Remove an exemption");
    await waitFor(() => expect(args.api!.removeExemption).toHaveBeenCalledWith("org-1", "pain_point", "p-solo"));
    await waitFor(() => expect(canvas.queryByText("SOLO Solo project")).not.toBeInTheDocument());
  },
};

/** Removing a type's rule clears its required states and every exemption, and the type follows the general row again. */
export const RemovingARuleRemovesItsRow: Story = {
  args: {
    api: (() => {
      let current = buildOrgLifecycle({ required: ["triaged"], exemptions: [SOLO_EXEMPTION] });
      const base = buildLifecyclesApi(buildProjectLifecycles([]), [current]);
      return {
        ...base,
        organization: fn(async () => [current]),
        setRequired: fn(async (_org: string, _type: string, required: string[]) => { current = { ...current, required }; return [current]; }),
        removeExemption: fn(async (_org: string, _type: string, projectId: string) => {
          current = { ...current, exemptions: current.exemptions.filter((e) => e.project_id !== projectId) };
          return [current];
        }),
      };
    })(),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("checkbox", { name: "Require Triaged" })).toBeChecked();
    await chooseRowMenuItem(canvas, PAIN_POINT_ACTIONS, "Remove record type row");
    await waitFor(() => expect(args.api!.setRequired).toHaveBeenCalledWith("org-1", "pain_point", []));
    await waitFor(() => expect(args.api!.removeExemption).toHaveBeenCalledWith("org-1", "pain_point", "p-solo"));
    await waitFor(() => expect(canvas.queryByRole("checkbox", { name: "Require Triaged" })).not.toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: "Add record type" })).toBeInTheDocument();
  },
};

export const AProjectAlreadyExemptIsNotOffered: Story = {
  args: {
    api: buildLifecyclesApi(buildProjectLifecycles([]), [buildOrgLifecycle({
      exemptions: [{ project_id: "p-solo", project_name: "Solo project", project_code: "SOLO", include_children: false }],
    })]),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("SOLO Solo project")).toBeInTheDocument();
    await chooseRowMenuItem(canvas, PAIN_POINT_ACTIONS, "Exempt a project");
    const dialog = within(await within(document.body).findByRole("dialog"));
    const select = await dialog.findByRole("combobox", { name: /Project/ });
    await waitFor(() => expect(within(select).getByRole("option", { name: "TEAM Team project" })).toBeInTheDocument());
    await expect(within(select).queryByRole("option", { name: "SOLO Solo project" })).not.toBeInTheDocument();
  },
};

export const ForbiddingSkippedSteps: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("checkbox", { name: "Do not allow skipping steps" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save lifecycle rules" }));
    await waitFor(() => expect(args.api!.setSkipForbidden).toHaveBeenCalledWith("org-1", true));
    await expect(await canvas.findByRole("checkbox", { name: "Do not allow skipping steps" })).toBeChecked();
  },
};

export const ExemptingAProjectFromTheBanOnSkippedSteps: Story = {
  args: { api: buildLifecyclesApi(buildProjectLifecycles([]), [buildOrgLifecycle()], buildOrgSkip({ forbidden: true })) },
  play: async ({ canvasElement, args }) => {
    const section = within(canvasElement);
    await chooseRowMenuItem(section, ALL_TYPES_ACTIONS, "Exempt a project");
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Exempt a project from the ban on skipping steps" }));
    await userEvent.selectOptions(await dialog.findByRole("combobox", { name: /Project/ }), "p-team");
    await userEvent.click(dialog.getByRole("checkbox", { name: "Include nested projects" }));
    await userEvent.click(dialog.getByRole("button", { name: "Exempt a project" }));
    await waitFor(() => expect(args.api!.addSkipExemption).toHaveBeenCalledWith("org-1", "p-team", true));
    await expect(await section.findByText("SOLO Solo project")).toBeInTheDocument();
  },
};

export const RemovingAnExemptionFromTheBanOnSkippedSteps: Story = {
  args: { api: buildLifecyclesApi(buildProjectLifecycles([]), [buildOrgLifecycle()], buildOrgSkip({ forbidden: true, exemptions: [SOLO_EXEMPTION] })) },
  play: async ({ canvasElement, args }) => {
    const section = within(canvasElement);
    await expect(await section.findByText("SOLO Solo project")).toBeInTheDocument();
    await chooseRowMenuItem(section, ALL_TYPES_ACTIONS, "Remove the exemption of Solo project", "Remove an exemption");
    await waitFor(() => expect(args.api!.removeSkipExemption).toHaveBeenCalledWith("org-1", "p-solo"));
    await waitFor(() => expect(section.queryByText("SOLO Solo project")).not.toBeInTheDocument());
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      render={(long) => (
        <OrgLifecyclesPanel
          {...args}
          api={buildLifecyclesApi(buildProjectLifecycles([]), [buildOrgLifecycle({
            exemptions: [1, 2, 3].map((n) => ({
              project_id: `p-${n}`, project_name: stressText(long, `Project ${n}`), project_code: stressText(long, `P${n}`, "code"),
              include_children: n === 2,
            })),
          })], buildOrgSkip({
            forbidden: true,
            exemptions: [4, 5].map((n) => ({
              project_id: `p-${n}`, project_name: stressText(long, `Project ${n}`), project_code: stressText(long, `P${n}`, "code"),
              include_children: n === 5,
            })),
          }))}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await within(canvasElement).findAllByText(/P1/);
    await expectStressStable(canvasElement);
  },
};
