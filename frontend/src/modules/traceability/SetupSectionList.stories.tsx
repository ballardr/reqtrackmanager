import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { sidewaysOverflow } from "../../testing/containerFits";
import { orphanedControlViolations } from "../../testing/orphanedControls";
import { stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { SETUP_SECTIONS } from "./setupFileFixtures";
import { SetupSectionList } from "./SetupSectionList";

const meta: Meta<typeof SetupSectionList> = {
  title: "Modules/Governance/SetupSectionList",
  component: SetupSectionList,
  args: { sections: SETUP_SECTIONS, checked: () => true, onChange: fn(), ariaLabel: "Sections" },
};
export default meta;

type Story = StoryObj<typeof SetupSectionList>;

/** An available section is chosen and can be cleared; an unavailable one is unchecked and cannot be chosen. */
export const ListsSections: Story = {
  play: async ({ canvasElement, args }) => {
    const view = within(canvasElement);
    await expect(view.getByRole("checkbox", { name: "Governance policy" })).toBeChecked();
    await expect(view.getByRole("checkbox", { name: "Control of what projects define" })).not.toBeChecked();
    await expect(view.getByRole("checkbox", { name: "Control of what projects define" })).toBeDisabled();
    await userEvent.click(view.getByRole("checkbox", { name: "Governance policy" }));
    await expect(args.onChange).toHaveBeenCalledWith("traceability:policy", false);
  },
};

/** Long section names wrap inside their row: no control leaves its line and nothing sticks out of the list, in both renders. */
export const LongText: Story = {
  render: (args) => (
    <TextStress
      render={(long) => (
        <SetupSectionList
          {...args}
          sections={SETUP_SECTIONS.map((section, index) => ({ ...section, name: stressText(long, section.name, index === 1 ? "word" : "name") }))}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    for (const side of ["short", "long"]) {
      const box = canvasElement.querySelector<HTMLElement>(`[data-stress="${side}"]`)!;
      await expect(orphanedControlViolations(box), side).toEqual([]);
      await expect(sidewaysOverflow(box, side), side).toEqual([]);
    }
  },
};

export const DarkTheme: Story = { globals: { theme: "dark" } };
