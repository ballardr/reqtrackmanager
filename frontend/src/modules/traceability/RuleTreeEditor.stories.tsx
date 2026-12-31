import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { buildRuleOptions } from "./ruleFixtures";
import { newGroup } from "./ruleTree";
import { RuleTreeEditor, type TreeEditorProps } from "./RuleTreeEditor";
import type { RuleNode } from "./ruleTypes";

function Harness(props: Pick<TreeEditorProps, "kind" | "maxParts"> & { start?: RuleNode }) {
  const [value, setValue] = useState(() => props.start ?? newGroup("all"));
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

/** A status is chosen by its label; the rule stores the state key. */
export const StatusIsChosenByLabel: Story = {
  args: { kind: "scope" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Applies when: add condition" }));
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Applies when 1: property" }), "status");
    const value = canvas.getByRole("combobox", { name: "Applies when 1: value" });
    await expect(within(value).getAllByRole("option").map((o) => o.textContent)).toEqual(["Select…", "Draft", "Under review", "Approved", "Withdrawn"]);
    await userEvent.selectOptions(value, "Under review");
    await expect(value).toHaveValue("under_review");
  },
};

/** "Is one of" offers the same choices as a list to tick, never typed text. */
export const StatusInIsChosenFromTheSet: Story = {
  args: {
    kind: "scope",
    start: newGroup("all", [{ op: "condition", field: "status", operator: "in", value: ["draft"] }]),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("textbox", { name: "Applies when 1: values" })).toBeNull();
    await userEvent.click(canvas.getByRole("button", { name: /Applies when 1: values/ }));
    const list = within(within(canvasElement.ownerDocument.body).getByRole("dialog"));
    await userEvent.click(list.getByRole("checkbox", { name: "Approved" }));
    await expect(list.getByRole("checkbox", { name: "Approved" })).toBeChecked();
    await expect(list.getByRole("checkbox", { name: "Draft" })).toBeChecked();
  },
};

/** A value typed before the set was offered stays chosen and listed, so editing never blanks it. */
export const AStoredValueOutsideTheSetIsKept: Story = {
  args: {
    kind: "scope",
    start: newGroup("all", [{ op: "condition", field: "status", operator: "equals", value: "Old text" }]),
  },
  play: async ({ canvasElement }) => {
    const value = within(canvasElement).getByRole("combobox", { name: "Applies when 1: value" });
    await expect(value).toHaveValue("Old text");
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
