import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { buildRuleOptions } from "./ruleFixtures";
import { newGroup } from "./ruleTree";
import { RuleTreeEditor, type TreeEditorProps } from "./RuleTreeEditor";

function Harness(props: Pick<TreeEditorProps, "kind" | "maxParts">) {
  const [value, setValue] = useState(() => newGroup("all"));
  return (
    <RuleTreeEditor
      name={props.kind === "scope" ? "Applies when" : "Requires"} kind={props.kind} maxParts={props.maxParts}
      value={value} onChange={setValue} options={buildRuleOptions()} sourceType="requirement"
    />
  );
}

const meta: Meta<typeof Harness> = { title: "Modules/Traceability/RuleTreeEditor", component: Harness };
export default meta;

type Story = StoryObj<typeof Harness>;

/** A condition is added, its property and value chosen from the registered choices, and it can be negated. */
export const ConditionsCanBeNegated: Story = {
  args: { kind: "scope" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Applies when: add condition" }));
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Applies when 1: property" }), "component");
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Applies when 1: value" }), "Software");
    await userEvent.click(canvas.getByRole("checkbox", { name: "Applies when 1: negate" }));
    await expect(canvas.getByRole("checkbox", { name: "Applies when 1: negate" })).toBeChecked();
    await expect(canvas.getByRole("combobox", { name: "Applies when 1: value" })).toHaveValue("Software");
  },
};

/** Groups nest, and adding stops at the limit with the reason. */
export const StopsAtThePartLimit: Story = {
  args: { kind: "requires", maxParts: 3 },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Requires: add group" }));
    await userEvent.click(canvas.getByRole("button", { name: "Requires 1: add link requirement" }));
    await expect(canvas.getByRole("button", { name: "Requires: add link requirement" })).toBeDisabled();
    await expect(canvas.getAllByText("A rule holds at most 3 parts.").length).toBeGreaterThan(0);
  },
};
