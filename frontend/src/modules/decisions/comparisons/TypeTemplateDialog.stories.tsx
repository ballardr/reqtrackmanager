import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, userEvent, within } from "storybook/test";

import { STRESS_TEXT } from "../../../testing/stressFixtures";
import { usualSettings } from "./criterionSettings";
import { ENFORCING, TEMPLATE } from "./fixtures";
import { TypeTemplateDialog } from "./TypeTemplateDialog";

const meta: Meta<typeof TypeTemplateDialog> = {
  title: "Modules/Decisions/Comparisons/TypeTemplateDialog",
  component: TypeTemplateDialog,
  args: { typeName: "Solution selection", template: TEMPLATE, choice: "own", follows: true, onSave: fn(), onCancel: fn() },
};
export default meta;

type Story = StoryObj<typeof TypeTemplateDialog>;

/** Changing the type of a criterion or the weighting leaves out what they do not use, and the whole template is sent. */
export const EditsTheWholeTemplate: Story = {
  args: { choice: "own", follows: true },
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog", { name: "Template of Solution selection" }));
    const second = within(dialog.getByRole("region", { name: "Criterion 2" }));
    await expect(second.queryByRole("spinbutton", { name: "Weight" })).not.toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Weighting" }), "Order of importance");
    const first = within(dialog.getByRole("region", { name: "Criterion 1" }));
    await expect(first.queryByRole("spinbutton", { name: "Weight" })).not.toBeInTheDocument();
    await userEvent.type(first.getByRole("spinbutton", { name: "Order of importance" }), "1");
    await userEvent.click(dialog.getByRole("button", { name: "Add criterion" }));
    await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
    const third = within(dialog.getByRole("region", { name: "Criterion 3" }));
    await userEvent.type(third.getByRole("textbox", { name: "Name" }), "Total cost");
    await userEvent.selectOptions(third.getByRole("combobox", { name: "Type" }), "number");
    await userEvent.type(third.getByRole("textbox", { name: "Unit" }), "EUR");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith("own", {
      ...TEMPLATE, weighting_method: "ranked",
      criteria: [
        { ...TEMPLATE.criteria[0], weight: null, importance_rank: 1 },
        TEMPLATE.criteria[1],
        {
          ...usualSettings("number"), unit: "EUR", label: "Total cost", description: null, weight: null, importance_rank: null,
          lowest_meaning: null, highest_meaning: null, is_enforced: false, enforced_by_organization: false,
        },
      ],
    });
  },
};

/** A criterion of a template has its own scale and its way of scoring a number, which every new comparison starts with. */
export const ACriterionWithItsOwnScale: Story = {
  args: { follows: false },
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog"));
    const first = within(dialog.getByRole("region", { name: "Criterion 1" }));
    await userEvent.click(first.getByRole("checkbox", { name: "Has a scale of its own" }));
    const highest = first.getByRole("spinbutton", { name: "Highest score of the criterion" });
    await userEvent.clear(highest);
    await userEvent.type(highest, "10");
    const second = within(dialog.getByRole("region", { name: "Criterion 2" }));
    await userEvent.selectOptions(second.getByRole("combobox", { name: "Type" }), "number");
    await userEvent.click(second.getByRole("checkbox", { name: "Adds to the total" }));
    await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.click(second.getByRole("radio", { name: "By order among the options" }));
    await userEvent.selectOptions(second.getByRole("combobox", { name: "Best number" }), "The highest number");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith("own", expect.objectContaining({
      criteria: [
        { ...TEMPLATE.criteria[0], scale_min: 1, scale_max: 10 },
        {
          ...TEMPLATE.criteria[1], ...usualSettings("number"), is_weighted: true,
          number_scoring: { method: "order", best: "highest", top: "5", middle: "3", bottom: "1" },
        },
      ],
    }));
  },
};

/** A project can follow the organisation's template, have its own, or have none. */
export const AProjectHasThreeChoices: Story = {
  args: { choice: "follow", follows: true },
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog"));
    await expect(dialog.getAllByRole("radio").map((r) => (r as HTMLInputElement).value)).toEqual(["follow", "own", "none"]);
    await expect(dialog.queryByRole("region")).not.toBeInTheDocument();
    await userEvent.click(dialog.getByRole("radio", { name: "No template" }));
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith("none", expect.anything());
  },
};

/** A scale whose highest score is not above its lowest cannot be saved. */
export const AnImpossibleScaleIsNotSaved: Story = {
  args: { choice: "own", follows: false },
  play: async () => {
    const dialog = within(await screen.findByRole("dialog"));
    await expect(dialog.getAllByRole("radio")).toHaveLength(2);
    await userEvent.clear(dialog.getByRole("spinbutton", { name: "Highest score" }));
    await userEvent.type(dialog.getByRole("spinbutton", { name: "Highest score" }), "1");
    await expect(dialog.getByText(/^The highest score is a whole number/)).toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
  },
};

export const LongText: Story = {
  args: {
    choice: "own", follows: true, typeName: STRESS_TEXT.name,
    template: { ...TEMPLATE, criteria: TEMPLATE.criteria.map((c) => ({ ...c, label: STRESS_TEXT.name })) },
  },
  play: async () => {
    const dialog = await screen.findByRole("dialog");
    for (const card of within(dialog).getAllByRole("region")) await expect(card.scrollWidth).toBeLessThanOrEqual(card.clientWidth);
  },
};

/** A rule for every comparison of the type is set beside the criterion it applies to. */
export const EnforcesACriterion: Story = {
  args: { follows: false },
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog"));
    const [first] = dialog.getAllByRole("checkbox", { name: "Every comparison of this type has it" });
    await userEvent.click(first);
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith("own", { ...TEMPLATE, criteria: [{ ...TEMPLATE.criteria[0], is_enforced: true }, TEMPLATE.criteria[1]] });
  },
};

/** A project's own template keeps the organisation's rule: it is shown, cannot be changed or removed, and its minimum follows the scale. */
export const TheOrganisationsRuleStays: Story = {
  args: {
    choice: "follow",
    template: { ...ENFORCING, criteria: [ENFORCING.criteria[1], { ...TEMPLATE.criteria[0], is_mandatory: true, minimum_score: "3", is_enforced: true }, TEMPLATE.criteria[0]] },
  },
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog"));
    await expect(dialog.getByText("A new comparison of this type starts with the organisation's enforced criteria only.")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("radio", { name: "A template of this project" }));
    const second = within(dialog.getByRole("region", { name: "Criterion 2" }));
    for (const field of [
      second.getByRole("textbox", { name: "Name" }), second.getByRole("combobox", { name: "Type" }), second.getByRole("spinbutton", { name: /^Minimum score/ }),
      second.getByRole("checkbox", { name: "Every option has to meet it" }), second.getByRole("checkbox", { name: "Every comparison of this type has it" }),
      second.getByRole("button", { name: /^Remove/ }),
    ]) await expect(field).toBeDisabled();
    await expect(second.getByRole("spinbutton", { name: "Weight" })).toBeEnabled();
    await expect(within(dialog.getByRole("region", { name: "Criterion 3" })).getByRole("textbox", { name: "Name" })).toBeEnabled();
    const highest = dialog.getByRole("spinbutton", { name: "Highest score" });
    await userEvent.clear(highest);
    await userEvent.type(highest, "10");
    await expect(second.getByRole("spinbutton", { name: /^Minimum score/ })).toHaveValue(5.5);
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith("own", expect.objectContaining({
      scale_max: 10, criteria: [expect.objectContaining({ is_enforced: true }), expect.objectContaining({ minimum_score: "5.5" }), TEMPLATE.criteria[0]],
    }));
  },
};
