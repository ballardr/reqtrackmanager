import type { Meta, StoryObj } from "@storybook/react-vite";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { expect, spyOn, waitFor, within } from "storybook/test";

import { api, ApiError } from "../../api/client";
import { withRouter } from "../../testing/storybook-helpers";
import { RecordTraceabilityCard } from "./RecordTraceabilityCard";
import { buildRecordStatus, RULE_PROJECT_ID } from "./ruleFixtures";

const meta: Meta<typeof RecordTraceabilityCard> = {
  title: "Modules/Traceability/RecordTraceabilityCard",
  component: RecordTraceabilityCard,
  args: { projectId: RULE_PROJECT_ID, artefactType: "requirement", artefactId: "req-1" },
  decorators: [withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof RecordTraceabilityCard>;

/** An excepted rule reads apart from a met one and names its exception; a Required rule says why it is not enforced. */
export const ShowsExceptedApartFromMet: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => (
      path.endsWith(`/projects/${RULE_PROJECT_ID}`) ? { id: RULE_PROJECT_ID, parent_project_id: "p-0", can_be_parent: false } : buildRecordStatus()
    ));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const excepted = within(await canvas.findByRole("region", { name: "Requirements are verified" }));
    await expect(excepted.getByText("Excepted", { selector: ".badge" })).toBeInTheDocument();
    await expect(excepted.getByRole("img", { name: "Not met" })).toBeInTheDocument();
    await expect(excepted.getByRole("link", { name: "TEX-001" })).toBeInTheDocument();
    await expect(excepted.getByText(/Not enforced at approvals or baselines: the baseline policy does not run the traceability check/)).toBeInTheDocument();
    await expect(within(canvas.getByRole("region", { name: "Requirements derive from a need" })).getByRole("img", { name: "Met" })).toBeInTheDocument();
    await expect(await canvas.findByText(/counted only for projects you can open/)).toBeInTheDocument();
  },
};

/** Where rules are off or the type is not judged, nothing is drawn. */
export const HiddenWhenNothingApplies: Story = {
  beforeEach: () => { spyOn(api, "get").mockRejectedValue(new ApiError(404, "Not found")); },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    await expect(within(canvasElement).queryByRole("region", { name: "Traceability" })).not.toBeInTheDocument();
  },
};

/** Long rule and requirement names stay inside the card. */
export const LongText: Story = {
  beforeEach: () => {
    let reads = 0;
    spyOn(api, "get").mockImplementation(async () => {
      const long = reads++ > 0;
      const found = buildRecordStatus();
      return {
        ...found,
        rules: found.rules.map((rule) => ({
          ...rule, name: stressText(long, rule.name), leaves: rule.leaves.map((leaf) => ({ ...leaf, label: stressText(long, leaf.label, "word") })),
        })),
      };
    });
  },
  render: (args) => <TextStress width={640} render={() => <RecordTraceabilityCard {...args} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("region", { name: "Traceability" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
