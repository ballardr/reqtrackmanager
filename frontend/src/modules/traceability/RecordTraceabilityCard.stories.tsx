import type { Meta, StoryObj } from "@storybook/react-vite";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { expect, spyOn, waitFor, within } from "storybook/test";

import { api, ApiError } from "../../api/client";
import { withRouter } from "../../testing/storybook-helpers";
import { RecordTraceabilityCard } from "./RecordTraceabilityCard";
import { buildBlocker } from "../../testing/refusalFixtures";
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
      path.endsWith(`/projects/${RULE_PROJECT_ID}`) ? { id: RULE_PROJECT_ID, parent_project_id: "p-0", can_be_parent: false } : buildRecordStatus({ links_left_out: true })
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
    await expect(await canvas.findByText(/are not counted, because you cannot open those records/)).toBeInTheDocument();
  },
};

/** A rule that refuses a change of status says which change it holds back. */
export const SaysWhichStatusChangeIsRefused: Story = {
  beforeEach: () => {
    const found = buildRecordStatus();
    spyOn(api, "get").mockImplementation(async (path: string) => (
      path.endsWith(`/projects/${RULE_PROJECT_ID}`)
        ? { id: RULE_PROJECT_ID, parent_project_id: null, can_be_parent: false }
        : { ...found, rules: found.rules.map((rule) => ({ ...rule, level: "required", state: "unmet", excepted_by: null, refuses_moves: true, refuse_move_states: ["Approved"] })) }
    ));
  },
  play: async ({ canvasElement }) => {
    await expect((await within(canvasElement).findAllByText(/A change to Approved is refused until it is met\./)).length).toBeGreaterThan(0);
  },
};

const withBlockers = (hidden: number) => {
  const found = buildRecordStatus();
  return {
    ...found,
    rules: found.rules.map((rule) => ({
      ...rule,
      leaves: rule.leaves.map((leaf) => (leaf.state === "unmet" ? { ...leaf, blocking: [buildBlocker()], hidden_blocking: hidden } : leaf)),
    })),
  };
};

/** Under a requirement that is not met the linked records in the way are listed, each a link with its state and why. */
export const NamesTheRecordsInTheWay: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async () => withBlockers(0));
  },
  play: async ({ canvasElement }) => {
    const rule = within(await within(canvasElement).findByRole("region", { name: "Requirements are verified" }));
    await expect(rule.getByText("Records in the way")).toBeInTheDocument();
    await expect(rule.getByRole("link", { name: "Open REQ-002 System timing" })).toBeInTheDocument();
    await expect(rule.getByText(/Requirement · Draft · is not approved/)).toBeInTheDocument();
  },
};

/** A record in the way that the person may not open is counted and never named. */
export const CountsRecordsInTheWayThePersonCannotOpen: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async () => withBlockers(3));
  },
  play: async ({ canvasElement }) => {
    const rule = within(await within(canvasElement).findByRole("region", { name: "Requirements are verified" }));
    await expect(rule.getByText("3 more records you cannot open.")).toBeInTheDocument();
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
