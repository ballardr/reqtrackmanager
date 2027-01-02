import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api, ApiError } from "../../../api/client";
import { withToast } from "../../../testing/storybook-helpers";
import { expectStressStable, stressText } from "../../../testing/stressFixtures";
import { TextStress } from "../../../testing/TextStress";
import { CriteriaTable } from "./CriteriaTable";
import { EnforcedCriteriaNotice } from "./EnforcedCriteria";
import { buildComparison, buildCriterion, COMPARISON_ID, ENFORCED_GAPS, PROJECT_ID } from "./fixtures";

const OWN = `/api/v1/projects/${PROJECT_ID}/modules/decisions/comparisons/${COMPARISON_ID}`;

const meta: Meta<typeof EnforcedCriteriaNotice> = {
  title: "Modules/Decisions/Comparisons/EnforcedCriteria",
  component: EnforcedCriteriaNotice,
  args: { projectId: PROJECT_ID, comparison: buildComparison(), gaps: ENFORCED_GAPS, onApplied: fn() },
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj<typeof EnforcedCriteriaNotice>;

const answer = { row_version: 4, notices: [], criteria_added: 1, criteria_changed: 1 };

/** Each criterion is named with what is required, and one press applies them. */
export const Applies: Story = {
  beforeEach: () => {
    spyOn(api, "post").mockResolvedValue(answer);
  },
  play: async ({ canvasElement, args }) => {
    const notice = within(within(canvasElement).getByRole("status", { name: "Enforced criteria" }));
    await expect(notice.getAllByRole("listitem").map((item) => item.textContent)).toEqual(ENFORCED_GAPS.map((gap) => gap.text));
    await userEvent.click(notice.getByRole("button", { name: "Apply enforced criteria" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${OWN}/apply-enforced-criteria`, { row_version: 3 }));
    await expect(await screen.findByText("1 criterion added, 1 criterion changed.")).toBeInTheDocument();
    await expect(args.onApplied).toHaveBeenCalled();
  },
};

/** The server's question is repeated before values are deleted. */
export const AsksBeforeValuesAreDeleted: Story = {
  beforeEach: () => {
    spyOn(api, "post")
      .mockRejectedValueOnce(new ApiError(409, 'The criterion "Security" has 2 values, which a Text cannot hold.', { confirm_with: "discard_scores" }))
      .mockResolvedValueOnce(answer);
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Apply enforced criteria" }));
    const question = within(await screen.findByRole("dialog", { name: "Delete the values of the changed criteria?" }));
    await expect(question.getByText(/has 2 values/)).toBeInTheDocument();
    await userEvent.click(question.getByRole("button", { name: "Delete values and apply" }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith(`${OWN}/apply-enforced-criteria`, { row_version: 3, discard_scores: true }));
  },
};

/** Where values are deleted and a scale changes, each is asked in turn and both answers are sent. */
export const AsksBothQuestions: Story = {
  beforeEach: () => {
    spyOn(api, "post")
      .mockRejectedValueOnce(new ApiError(409, "Values are deleted.", { confirm_with: "discard_scores" }))
      .mockRejectedValueOnce(new ApiError(409, "Scores were given on the present scale.", { confirm_with: "existing_scores" }))
      .mockResolvedValueOnce(answer);
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Apply enforced criteria" }));
    await userEvent.click(await screen.findByRole("button", { name: "Delete values and apply" }));
    const question = within(await screen.findByRole("dialog", { name: "Keep or convert the scores?" }));
    await userEvent.click(question.getByRole("radio", { name: "Convert the scores" }));
    await userEvent.click(question.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith(
      `${OWN}/apply-enforced-criteria`, { row_version: 3, discard_scores: true, existing_scores: "convert" },
    ));
  },
};

/** A refusal is read on the notice, which stays. */
export const Refused: Story = {
  beforeEach: () => {
    spyOn(api, "post").mockRejectedValue(new ApiError(409, "The comparison was changed meanwhile."));
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Apply enforced criteria" }));
    await expect(await within(canvasElement).findByRole("alert")).toHaveTextContent("The comparison was changed meanwhile.");
  },
};

/** A reader is told what is missing and is offered no control. */
export const ForAReader: Story = {
  args: { onApplied: undefined },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getAllByRole("listitem")).toHaveLength(2);
    await expect(within(canvasElement).queryByRole("button")).not.toBeInTheDocument();
  },
};

/** The padlock says which type enforces the criterion to a pointer, the keyboard and a touch, and does not open the row. */
export const TheMarkSaysWhy: StoryObj<typeof CriteriaTable> = {
  args: { onOpen: fn() },
  render: (args) => (
    <CriteriaTable {...args} criteria={[buildCriterion({ enforced_by_type: "Tender evaluation" }), buildCriterion({ id: "criterion-2", label: "Total cost" })]} />
  ),
  play: async ({ canvasElement, args }) => {
    const mark = within(canvasElement).getByRole("button", { name: "Enforced by Tender evaluation" });
    await userEvent.click(mark);
    await expect(mark).toHaveAccessibleDescription(/^Enforced by the comparison type Tender evaluation: the criterion cannot be deleted/);
    await expect(args.onOpen).not.toHaveBeenCalled();
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => (
        <div className="stack">
          <EnforcedCriteriaNotice
            projectId={PROJECT_ID} comparison={buildComparison({ comparison_type_name: stressText(long, "Tender evaluation") })}
            gaps={ENFORCED_GAPS.map((gap) => ({ ...gap, label: stressText(long, gap.label), text: stressText(long, gap.text) }))} onApplied={fn()}
          />
          <CriteriaTable criteria={[buildCriterion({ label: stressText(long, "Security"), enforced_by_type: stressText(long, "Tender evaluation") })]} />
        </div>
      )}
    />
  ),
  play: async ({ canvasElement }) => expectStressStable(canvasElement),
};
