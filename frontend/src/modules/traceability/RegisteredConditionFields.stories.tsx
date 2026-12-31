import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { FormGrid } from "../../components/FormGrid";
import { clickThatCloses } from "../../testing/clickThatCloses";
import { stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { RegisteredConditionFields } from "./RegisteredConditionFields";
import { buildEngagementRuleOptions } from "./ruleFixtures";
import type { RuleOptions, TypeTarget } from "./ruleTypes";

function Host({ initial, options = buildEngagementRuleOptions() }: { initial: TypeTarget[]; options?: RuleOptions }) {
  const [targets, setTargets] = useState<TypeTarget[]>(initial);
  return (
    <div className="stack">
      <RegisteredConditionFields name="Requires 1" options={options} value={targets} onChange={setTargets} />
      <output>{JSON.stringify(targets)}</output>
    </div>
  );
}

const meta: Meta<typeof Host> = {
  title: "Modules/Traceability/RegisteredConditionFields",
  component: Host,
  args: { initial: [{ artefact_type: "engagement" }] },
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/orgs/org-1/groups")) {
        return [{
          id: "g1", name: "Review board", manager_count: 0, member_user_ids: [], member_org_group_ids: [], idp_synced_group_name: null, granted_org_role: null,
        }] as never;
      }
      return [] as never;
    });
  },
};
export default meta;

type Story = StoryObj<typeof Host>;

/** Personas are ticked, a group is searched for and a date condition is a checkbox; clearing one removes it. */
export const SetsAndClearsEachCondition: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "Requires 1: Engagement: covers persona" }));
    await userEvent.click(await body.findByRole("checkbox", { name: "Clinician" }));
    await userEvent.keyboard("{Escape}");
    await userEvent.click(canvas.getByRole("checkbox", { name: "Requires 1: Engagement: has taken place" }));

    await userEvent.click(canvas.getByRole("button", { name: "Add to Facilitated by" }));
    const popover = within(await body.findByRole("dialog", { name: "Add to Facilitated by" }));
    await userEvent.type(popover.getByRole("combobox"), "review");
    clickThatCloses(await popover.findByText("Review board"));
    await waitFor(() => expect(canvas.getByRole("status")).toHaveTextContent(JSON.stringify([{
      artefact_type: "engagement", conditions: [
        { key: "engagement_covers_persona", references: [{ type: "persona", id: "pe-1", label: "Clinician" }] },
        { key: "engagement_has_taken_place" },
        { key: "engagement_facilitated_by", references: [{ type: "org_group", id: "g1", label: "Review board", exists: true }] },
      ],
    }])));

    await userEvent.click(canvas.getByRole("button", { name: "Remove Review board" }));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Requires 1: Engagement: has taken place" }));
    await userEvent.click(canvas.getByRole("button", { name: "Requires 1: Engagement: covers persona" }));
    await userEvent.click(await body.findByRole("checkbox", { name: "Clinician" }));
    await userEvent.keyboard("{Escape}");
    await expect(canvas.getByRole("status").textContent).toBe(JSON.stringify([{ artefact_type: "engagement" }]));
  },
};

/** A record type with no registered condition shows no field. */
export const ShowsNothingForOtherRecordTypes: Story = {
  args: { initial: [{ artefact_type: "requirement" }] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByText(/Covers persona|covers persona/)).toBeNull();
  },
};

/** A persona that was deleted or is no longer offered stays listed, so it can be removed knowingly. */
export const KeepsAStoredReferenceThatIsNotOffered: Story = {
  args: {
    initial: [{
      artefact_type: "engagement",
      conditions: [{ key: "engagement_covers_persona", references: [{ type: "persona", id: "gone", label: "Deleted record", exists: false }] }],
    }],
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Requires 1: Engagement: covers persona" }));
    await expect(await within(document.body).findByRole("checkbox", { name: "Deleted record" })).toBeChecked();
    await userEvent.keyboard("{Escape}");
  },
};

/** A rule stored with a different condition per sub-type says so and keeps both until one is chosen. */
export const ShowsConditionsThatDifferBySubType: Story = {
  args: {
    initial: [
      { artefact_type: "engagement", subtype: "Workshop", conditions: [{ key: "engagement_has_taken_place" }] },
      { artefact_type: "engagement", subtype: "Interview" },
    ],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Differs by sub-type")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Requires 1: Engagement: has taken place" }));
    await expect(canvas.queryByText("Differs by sub-type")).toBeNull();
    await expect(canvas.getByRole("status").textContent?.match(/engagement_has_taken_place/g)).toHaveLength(2);
  },
};

/** Long names of personas and groups stay inside the fields and leave the grid as it is. */
export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => (
        <FormGrid minColumn="12rem">
          <RegisteredConditionFields
            name="Requires 1" options={buildEngagementRuleOptions()} onChange={() => undefined}
            value={[{
              artefact_type: "engagement", conditions: [
                { key: "engagement_covers_persona", references: [{ type: "persona", id: "p", label: stressText(long, "Clinician", "word") }] },
                { key: "engagement_facilitated_by", references: [{ type: "org_group", id: "g", label: stressText(long, "Review board"), exists: true }] },
              ],
            }]}
          />
        </FormGrid>
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByText("Review board");
    const boxes = Array.from(canvasElement.querySelectorAll<HTMLElement>("[data-stress]"));
    for (const box of boxes) await expect(box.scrollWidth).toBeLessThanOrEqual(box.clientWidth + 1);
    const columns = boxes.map((box) => getComputedStyle(box.querySelector(".form-grid")!).gridTemplateColumns);
    await expect(columns[1]).toBe(columns[0]);
  },
};
