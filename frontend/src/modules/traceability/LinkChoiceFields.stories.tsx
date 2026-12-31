import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { LinkProjectsField, LinkTypesField, TargetConditionFields, TargetsField } from "./LinkChoiceFields";
import { buildRuleOptions } from "./ruleFixtures";
import type { LinkProject, LinkTypesChoice, TypeTarget } from "./ruleTypes";

function Host({ initial = [] }: { initial?: TypeTarget[] }) {
  const [targets, setTargets] = useState<TypeTarget[]>(initial);
  const [linkTypes, setLinkTypes] = useState<LinkTypesChoice>({ mode: "any" });
  const [projects, setProjects] = useState<LinkProject[]>([]);
  return (
    <div className="stack">
      <TargetsField name="Record types" options={buildRuleOptions()} value={targets} onChange={setTargets} />
      <TargetConditionFields name="Requires 1" value={targets} onChange={setTargets} />
      <LinkTypesField name="Requires 1" options={buildRuleOptions()} value={linkTypes} onChange={setLinkTypes} />
      <LinkProjectsField name="Requires 1" value={projects} onChange={setProjects} />
      <output>{JSON.stringify({ targets, linkTypes, projects })}</output>
    </div>
  );
}

const meta: Meta<typeof Host> = { title: "Modules/Traceability/LinkChoiceFields", component: Host };
export default meta;

type Story = StoryObj<typeof Host>;

/** A sub-type can be chosen as a target, specific link types asked for and the other project limited. */
export const ChoosesTargetsLinkTypesAndProjects: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "Record types" }));
    await userEvent.click(await body.findByRole("checkbox", { name: "Requirement: Stakeholder Requirement" }));
    await userEvent.keyboard("{Escape}");
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Requires 1: links counted" }), "types");
    await userEvent.click(canvas.getByRole("button", { name: "Requires 1: linked record is in" }));
    await userEvent.click(await body.findByRole("checkbox", { name: "Parent project" }));
    await expect(canvas.getByRole("status")).toHaveTextContent(
      JSON.stringify({ targets: [{ artefact_type: "requirement", subtype: "Stakeholder Requirement" }], linkTypes: { mode: "types", ids: [] }, projects: ["parent_project"] }),
    );
  },
};

/** The owner and approval chosen once apply to every record type, including one added afterwards, and "Any" removes them. */
export const ConditionsApplyToEveryRecordType: Story = {
  args: { initial: [{ artefact_type: "requirement", subtype: "Stakeholder Requirement" }] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Requires 1: owner of linked record" }), "organisation");
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Requires 1: approval of linked record" }), "approved");
    await userEvent.click(canvas.getByRole("button", { name: "Record types" }));
    await userEvent.click(await body.findByRole("checkbox", { name: "Action" }));
    await userEvent.keyboard("{Escape}");
    await expect(canvas.getByRole("status")).toHaveTextContent(JSON.stringify([
      { artefact_type: "requirement", subtype: "Stakeholder Requirement", owner_scope: "organisation", approval: "approved" },
      { artefact_type: "requirement_action", owner_scope: "organisation", approval: "approved" },
    ]));
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Requires 1: owner of linked record" }), "any");
    await expect(canvas.getByRole("status")).not.toHaveTextContent("owner_scope");
    await expect(canvas.getByRole("combobox", { name: "Requires 1: approval of linked record" })).toHaveValue("approved");
  },
};

/** A stored rule with a different condition per record type says so and keeps them until one is chosen. */
export const ShowsConditionsThatDifferByRecordType: Story = {
  args: {
    initial: [{ artefact_type: "requirement", approval: "approved" }, { artefact_type: "requirement_action", approval: "not_approved" }],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const approval = canvas.getByRole("combobox", { name: "Requires 1: approval of linked record" });
    await expect(approval).toHaveValue("");
    await expect(within(approval).getByRole("option", { name: "Differs by record type" })).toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Requires 1: owner of linked record" })).toHaveValue("any");
    await userEvent.selectOptions(approval, "not_approved");
    await expect(canvas.getByRole("status")).toHaveTextContent(
      JSON.stringify([{ artefact_type: "requirement", approval: "not_approved" }, { artefact_type: "requirement_action", approval: "not_approved" }]),
    );
  },
};
