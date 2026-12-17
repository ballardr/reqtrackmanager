import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { CommonStepTypesContext } from "./commonStepTypes";
import { StepTypeChooser } from "./StepTypeChooser";
import { DEFAULT_COMMON_STEP_TYPES } from "./stepTypes";
import type { StepType } from "./types";

interface HarnessArgs {
  initial: StepType;
  common?: readonly StepType[];
  disabled?: boolean;
  onChange: (type: StepType) => void;
}

/** The field with the state a form gives it, over the project's common list. */
function Harness({ initial, common = DEFAULT_COMMON_STEP_TYPES, disabled, onChange }: HarnessArgs) {
  const [type, setType] = useState<StepType>(initial);
  return (
    <CommonStepTypesContext.Provider value={common}>
      <div style={{ width: 360 }}>
        <StepTypeChooser value={type} disabled={disabled} onChange={(next) => { setType(next); onChange(next); }} />
      </div>
    </CommonStepTypesContext.Provider>
  );
}

/** The Type field of a step: the common types first, each with its symbol and meaning, and the rest under More types. */
const meta: Meta<typeof Harness> = {
  title: "Modules/WorkflowCapture/StepTypeChooser",
  component: Harness,
  args: { initial: "user_task", onChange: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Harness>;

const body = () => within(document.body);

/** The closed field names the current type; opening it lists only the common types, each with its meaning. */
export const OffersTheCommonTypesFirst: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Type: User task" }));
    const list = await body().findByRole("listbox", { name: "Step types" });
    const names = within(list).getAllByRole("option").map((o) => o.textContent ?? "");
    await expect(names).toHaveLength(DEFAULT_COMMON_STEP_TYPES.length);
    await expect(names[0]).toMatch(/^Task/);
    await expect(within(list).getByRole("option", { name: /^User task.*form or screen/ })).toHaveAttribute("aria-selected", "true");
    await expect(body().queryByRole("option", { name: /^Manual task/ })).not.toBeInTheDocument();
    await expect(body().getByRole("button", { name: "More types" })).toHaveAttribute("aria-expanded", "false");
  },
};

/** A type outside the common list is one level down, under its group, and choosing it closes the list. */
export const ARareTypeIsUnderMoreTypes: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Type: User task" }));
    await userEvent.click(await body().findByRole("button", { name: "More types" }));
    await expect(body().getByText("Gateways")).toBeInTheDocument();
    await userEvent.click(await body().findByRole("option", { name: /^Manual task/ }));
    await expect(args.onChange).toHaveBeenCalledWith("manual_task");
    await waitFor(() => expect(body().queryByRole("listbox", { name: "Step types" })).not.toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: "Type: Manual task" })).toBeInTheDocument();
  },
};

/** When the current type is in the second level it opens with the field, so the choice is visible. */
export const ACurrentRareTypeOpensTheSecondLevel: Story = {
  args: { initial: "inclusive_gateway" },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Type: Inclusive gateway" }));
    await expect(await body().findByRole("option", { name: /^Inclusive gateway/ })).toHaveAttribute("aria-selected", "true");
    await expect(body().getByRole("button", { name: "More types" })).toHaveAttribute("aria-expanded", "true");
  },
};

/** The project's own list replaces the default one: a type it names is first and the others are under More types. */
export const TheProjectsListSetsTheFirstLevel: Story = {
  args: { initial: "task", common: ["task", "manual_task"] },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Type: Task" }));
    const list = await body().findByRole("listbox", { name: "Step types" });
    await expect(within(list).getAllByRole("option").map((o) => o.textContent?.split(/(?=[A-Z][a-z])/)[0])).toHaveLength(2);
    await expect(within(list).getByRole("option", { name: /^Manual task/ })).toBeInTheDocument();
    await expect(body().queryByRole("option", { name: /^Event/ })).not.toBeInTheDocument();
  },
};

/** A list that holds every type has no More types row. */
export const NoMoreRowWhenEveryTypeIsCommon: Story = {
  args: {
    common: ["task", "user_task", "service_task", "manual_task", "send_task", "receive_task", "script_task", "business_rule_task", "event",
      "exclusive_gateway", "parallel_gateway", "inclusive_gateway", "event_based_gateway", "complex_gateway", "transaction",
      "adhoc_sub_process", "data_object", "annotation"],
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Type: User task" }));
    await body().findByRole("listbox", { name: "Step types" });
    await expect(body().queryByRole("button", { name: "More types" })).not.toBeInTheDocument();
  },
};

/** The field opens with Enter and its rows are reached with the arrow keys; Escape closes without choosing. */
export const WorksFromTheKeyboard: Story = {
  play: async ({ canvasElement, args }) => {
    const field = within(canvasElement).getByRole("button", { name: "Type: User task" });
    field.focus();
    await userEvent.keyboard("{Enter}");
    const list = await body().findByRole("listbox", { name: "Step types" });
    const chosen = within(list).getByRole("option", { name: /^User task/ });
    chosen.focus();
    await userEvent.keyboard("{ArrowDown}");
    await expect(within(list).getByRole("option", { name: /^Service task/ })).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(body().queryByRole("listbox", { name: "Step types" })).not.toBeInTheDocument());
    await expect(args.onChange).not.toHaveBeenCalled();
  },
};

/** An unavailable field does not open. */
export const Unavailable: Story = {
  args: { disabled: true },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("button", { name: "Type: User task" })).toBeDisabled();
  },
};
