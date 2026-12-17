import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, within } from "storybook/test";

import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { BaselineSettingsFields } from "./BaselineSettingsFields";
import { BASELINE_CHECKS, BASELINE_TYPES, EMPTY_BASELINE, FIELD_OPTIONS, FILLED_BASELINE, SUBTYPE_OPTIONS } from "./policyFixtures";
import type { BaselineSettings } from "./types";

/** Holds the policy the fields edit, and reports each change to `onChange`. */
function Harness({
  initial, onChange, checks = BASELINE_CHECKS, types = BASELINE_TYPES, long = false,
}: {
  initial: BaselineSettings; onChange: (settings: BaselineSettings) => void; checks?: typeof BASELINE_CHECKS; types?: typeof BASELINE_TYPES; long?: boolean;
}) {
  const [settings, setSettings] = useState(initial);
  const options = long
    ? { requirement: [{ key: "reasoning", label: STRESS_TEXT.name }], risk: [{ key: "statement", label: STRESS_TEXT.word }] }
    : FIELD_OPTIONS;
  return (
    <BaselineSettingsFields
      settings={settings} checkOptions={checks} types={types} fieldOptions={options} subtypeOptions={SUBTYPE_OPTIONS}
      onChange={(next) => { setSettings(next); onChange(next); }}
    />
  );
}

const meta: Meta<typeof Harness> = {
  title: "Modules/Governance/BaselineSettingsFields",
  component: Harness,
  args: { initial: FILLED_BASELINE, onChange: fn() },
};
export default meta;

type Story = StoryObj<typeof Harness>;

/** The settings are three headed groups, so a reader sees which fields belong together. */
export const FieldsAreInHeadedGroups: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (const name of ["When the checks run", "Checks", "Required fields"]) {
      await expect(canvas.getByRole("region", { name })).toBeVisible();
    }
  },
};

export const ShowsTheCurrentPolicy: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("checkbox", { name: "Stage baseline" })).toBeChecked();
    await expect(canvas.getByRole("checkbox", { name: "Manual baseline" })).toBeChecked();
    await expect(canvas.getByRole("checkbox", { name: "Required fields" })).toBeChecked();
    await expect(canvas.getByRole("checkbox", { name: "Required approvals" })).not.toBeChecked();
    await expect(canvas.getByRole("button", { name: "Help: Required approvals" })).toBeVisible();
    await expect(canvas.getByText("Requirement · Reasoning")).toBeInTheDocument();
  },
};

export const TheFieldListAppearsOnlyWithTheRequiredFieldsCheck: Story = {
  args: { initial: EMPTY_BASELINE },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByText("Required fields", { selector: "span" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Required fields" }));
    await expect(args.onChange).toHaveBeenLastCalledWith(expect.objectContaining({ checks: ["traceability:required_fields"] }));
    await expect(await canvas.findByRole("button", { name: "Add required field" })).toBeInTheDocument();
  },
};

export const NeitherKindOfBaselineShowsTheRule: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("checkbox", { name: "Stage baseline" }));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Manual baseline" }));
    await expect(canvas.getByRole("alert")).toHaveTextContent("Select at least one kind of baseline, approval or record move");
  },
};

export const CheckingApprovalsAloneIsEnough: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("checkbox", { name: "Stage baseline" }));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Manual baseline" }));
    const select = canvas.getByRole("combobox", { name: "Check record approvals" });
    await expect(select).toHaveValue("off");
    await expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Off", "Manual approvals only", "Automated approvals only", "Manual and automated approvals",
    ]);
    await userEvent.selectOptions(select, "manual");
    await expect(args.onChange).toHaveBeenLastCalledWith(expect.objectContaining({ approval_checks: "manual" }));
    await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
  },
};

export const AddingARequiredFieldUsesADialog: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Add required field" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add required field" }));
    await expect(dialog.getByRole("combobox", { name: "Field" })).toBeDisabled();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Record type" }), "risk");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Field" }), "statement");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await expect(args.onChange).toHaveBeenLastCalledWith(expect.objectContaining({
      required_fields: [
        { artefact_type: "requirement", field_key: "reasoning", subtype: null },
        { artefact_type: "risk", field_key: "statement", subtype: null },
      ],
    }));
    await expect(await canvas.findByText("Risk · Risk statement")).toBeInTheDocument();
  },
};

/** Checking forward status changes alone is enough, and the saved value is the new flag. */
export const CheckingStatusChangesAloneIsEnough: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("checkbox", { name: "Stage baseline" }));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Manual baseline" }));
    await expect(canvas.getByRole("alert")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Check forward status changes" }));
    await expect(args.onChange).toHaveBeenLastCalledWith(expect.objectContaining({ applies_to_moves: true }));
    await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
  },
};

/** A field is limited to one kind of record, which the list names and which is offered again for the whole type. */
export const AFieldCanBeLimitedToOneKindOfRecord: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Add required field" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add required field" }));
    await expect(dialog.queryByRole("combobox", { name: "Limited to" })).not.toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Record type" }), "requirement");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Limited to" }), "Safety");
    await expect(dialog.getByRole("option", { name: "Reasoning" })).toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Field" }), "reasoning");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await expect(args.onChange).toHaveBeenLastCalledWith(expect.objectContaining({
      required_fields: [
        { artefact_type: "requirement", field_key: "reasoning", subtype: null },
        { artefact_type: "requirement", field_key: "reasoning", subtype: "Safety" },
      ],
    }));
    await expect(await canvas.findByText("Requirement (Safety) · Reasoning")).toBeInTheDocument();
  },
};

export const AFieldAlreadyRequiredIsNotOfferedAgain: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Add required field" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add required field" }));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Record type" }), "requirement");
    await expect(dialog.queryByRole("option", { name: "Reasoning" })).not.toBeInTheDocument();
    await expect(dialog.getByRole("option", { name: "Owner" })).toBeInTheDocument();
  },
};

export const RemovingARequiredField: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Actions for Requirement · Reasoning" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Remove" }));
    await expect(args.onChange).toHaveBeenLastCalledWith(expect.objectContaining({ required_fields: [] }));
    await expect(await canvas.findByText("No fields are required.")).toBeInTheDocument();
  },
};

export const AFieldTheOptionsNoLongerHoldShowsItsKey: Story = {
  args: { initial: { ...FILLED_BASELINE, required_fields: [{ artefact_type: "risk", field_key: "custom_gone", subtype: null }] } },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("Risk · custom_gone")).toBeInTheDocument();
  },
};

export const NoChecksAreAvailable: Story = {
  args: { initial: EMPTY_BASELINE, checks: [] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("No baseline checks are available.")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: (args) => <TextStress render={(long) => <Harness {...args} long={long} />} width={640} />,
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { ...ShowsTheCurrentPolicy, globals: { theme: "dark" } };
