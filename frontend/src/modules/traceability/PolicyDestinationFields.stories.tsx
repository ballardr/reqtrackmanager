import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, within } from "storybook/test";

import { FormGrid } from "../../components/FormGrid";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { sidewaysOverflow } from "../../testing/containerFits";
import { orphanedControlViolations } from "../../testing/orphanedControls";
import { stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { PolicyDestinationFields } from "./PolicyDestinationFields";
import { usePolicyChoices } from "./usePolicyChoices";

/** The fields with their own choices, as a dialog holds them. */
function Harness({ names, offerOwnPolicies = false }: { names: string[]; offerOwnPolicies?: boolean }) {
  const state = usePolicyChoices(names);
  return (
    <FormGrid minColumn="18rem">
      <PolicyDestinationFields state={state} existingNames={["Legacy", "Safety critical"]} offerOwnPolicies={offerOwnPolicies} />
      <output aria-label="Request">{JSON.stringify(state.choices)}</output>
    </FormGrid>
  );
}

const meta: Meta<typeof Harness> = {
  title: "Modules/Governance/PolicyDestinationFields",
  component: Harness,
  args: { names: ["Safety critical", "Standard review"] },
};
export default meta;

type Story = StoryObj<typeof Harness>;

/** Each profile can be left out, sent to an existing profile or sent to a new one that needs a name; the request follows. */
export const ChoosesDestinations: Story = {
  args: { offerOwnPolicies: true },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    const request = () => JSON.parse(view.getByLabelText("Request").textContent ?? "{}");
    await expect(request()).toEqual({ include_own_policies: true, selections: [] });
    await userEvent.selectOptions(view.getAllByRole("combobox", { name: "Import into" })[0], "Legacy");
    await expect(request().selections).toEqual([{ file_name: "Safety critical", target_name: "Legacy", include: true }]);
    await userEvent.selectOptions(view.getAllByRole("combobox", { name: "Import into" })[1], "__new__");
    await expect(requiredCaptions(canvasElement)).toEqual(["New profile name"]);
    await userEvent.type(view.getByRole("textbox", { name: "New profile name" }), "Copy");
    await expect(request().selections[1]).toEqual({ file_name: "Standard review", target_name: "Copy", include: true });
    await userEvent.click(view.getByRole("checkbox", { name: "Standard review" }));
    await expect(view.getAllByRole("combobox", { name: "Import into" })).toHaveLength(1);
    await userEvent.click(view.getByRole("checkbox", { name: "Import the file's own policy into this project" }));
    await expect(request().include_own_policies).toBe(false);
  },
};

/** Long profile names wrap inside their cell: no control leaves its line and nothing sticks out, in both renders. */
export const LongText: Story = {
  render: () => (
    <TextStress render={(long) => <Harness names={[stressText(long, "Safety critical"), stressText(long, "Standard review", "word")]} />} />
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
