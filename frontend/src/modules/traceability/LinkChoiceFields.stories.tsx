import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { LinkProjectsField, LinkTypesField, TargetsField } from "./LinkChoiceFields";
import { buildRuleOptions } from "./ruleFixtures";
import type { LinkProject, LinkTypesChoice, TypeTarget } from "./ruleTypes";

function Host() {
  const [targets, setTargets] = useState<TypeTarget[]>([]);
  const [linkTypes, setLinkTypes] = useState<LinkTypesChoice>({ mode: "any" });
  const [projects, setProjects] = useState<LinkProject[]>([]);
  return (
    <div className="stack">
      <TargetsField name="Record types" options={buildRuleOptions()} value={targets} onChange={setTargets} />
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
