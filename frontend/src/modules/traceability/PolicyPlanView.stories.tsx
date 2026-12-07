import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { POLICY_PLAN } from "./policyFileFixtures";
import { PolicyPlanView } from "./PolicyPlanView";

const meta: Meta<typeof PolicyPlanView> = {
  title: "Modules/Governance/PolicyPlanView",
  component: PolicyPlanView,
  args: { profiles: POLICY_PLAN.profiles, ownPolicies: null, warnings: [] },
};
export default meta;

type Story = StoryObj<typeof PolicyPlanView>;

/** Each profile shows its state, what it changes and every row with its state; a changed row shows the values before and after. */
export const ShowsEveryChange: Story = {
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    await expect(view.getByText("interval_days: 30 → 14")).toBeInTheDocument();
    await expect(view.getByText("Reaches Harbour crossing and its nested projects")).toBeInTheDocument();
    await expect(view.getByText(/No project with this code/)).toBeInTheDocument();
    await expect(view.getByText(/changed on screen, not by a file/)).toBeInTheDocument();
    await expect(view.getByText(/Required groups grant access/)).toBeInTheDocument();
  },
};

/** A profile and a row that a Replace import removes are named, with the values they lose. */
export const ShowsRemovals: Story = {
  args: {
    profiles: [{
      file_name: "", target_name: "Legacy review", owner: "organisation", state: "remove", reason: null, fields: [], reach: [], warnings: [],
      rows: [{
        policy_key: "traceability:review", policy_name: "Review policy", row_key: "risk", state: "remove",
        before: { kind: "review", artefact_type: "risk", interval_days: 60 }, after: null, reason: null,
      }],
    }],
  },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    await expect(view.getByText("Legacy review")).toBeInTheDocument();
    await expect(view.getAllByText("Removed").length).toBe(2);
    await expect(view.getByText("interval_days: 60")).toBeInTheDocument();
  },
};

/** The project's own policy and the notes about what could not be resolved follow the profiles. */
export const OwnPolicyAndNotes: Story = {
  args: {
    ownPolicies: {
      state: "update", reason: null, warnings: ["A role named in the approval policy is not available here and was left out."],
      rows: [{
        policy_key: "traceability:approval", policy_name: "Approval policy", row_key: "requirement", state: "create",
        before: null, after: { kind: "approval", artefact_type: "requirement", only_these_may_approve: true }, reason: null,
      }],
    },
    warnings: ["The policy kind 'nothing:here' is not available here and was not imported."],
  },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    await expect(view.getByText("The project's own policy")).toBeInTheDocument();
    await expect(view.getByText("only_these_may_approve: true")).toBeInTheDocument();
    await expect(view.getByText(/nothing:here/)).toBeInTheDocument();
  },
};

/** Long profile, project and row names wrap inside the dialog without changing its shape. */
export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => (
        <PolicyPlanView
          warnings={[]}
          ownPolicies={null}
          profiles={POLICY_PLAN.profiles.map((profile, index) => ({
            ...profile,
            // Profile names are unique, in a file and in an organisation.
            file_name: profile.file_name && `${stressText(long, profile.file_name, "name")} ${index}`,
            target_name: `${stressText(long, profile.target_name, "name")} ${index}`,
            reach: profile.reach.map((reach) => ({ ...reach, project_name: reach.project_name && stressText(long, reach.project_name, "word") })),
            rows: profile.rows.map((row) => ({ ...row, row_key: stressText(long, row.row_key + index, "word"), reason: row.reason && stressText(long, row.reason, "summary") })),
          }))}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { globals: { theme: "dark" } };
