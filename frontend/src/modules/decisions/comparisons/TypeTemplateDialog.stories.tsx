import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, userEvent, within } from "storybook/test";

import { STRESS_TEXT } from "../../../testing/stressFixtures";
import { usualSettings } from "./criterionSettings";
import { TEMPLATE } from "./fixtures";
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
          lowest_meaning: null, highest_meaning: null,
        },
      ],
    });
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
