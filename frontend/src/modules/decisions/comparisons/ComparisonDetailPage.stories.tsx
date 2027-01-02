import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within, type Mock } from "storybook/test";

import { api } from "../../../api/client";
import { chooseRecordAction, recordActionNames } from "../../../testing/recordActions";
import { buildUser, withAuth, withProjectCode, withRouter, withToast } from "../../../testing/storybook-helpers";
import { ComparisonDetailPage } from "./ComparisonDetailPage";
import {
  buildComparison, buildComparisonLifecycle, buildConcluded, buildCriteria, buildCriterion, buildRanking, buildScores, buildVersionRow,
  buildOption, COMPARISON_TYPES, ENFORCED_GAPS, ENFORCING, mockComparisonReads, OPTIONS,
} from "./fixtures";

const meta: Meta<typeof ComparisonDetailPage> = {
  title: "Modules/Decisions/Comparisons/ComparisonDetailPage",
  component: ComparisonDetailPage,
  decorators: [
    withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    withRouter(
      "/projects/project-1/modules/decisions/comparisons/comparison-1", "/projects/:projectId/modules/decisions/comparisons/:comparisonId",
    ),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ComparisonDetailPage>;

const title = (canvas: ReturnType<typeof within>) => canvas.findByRole("heading", { level: 1 });

export const InProgress: Story = {
  beforeEach: () => mockComparisonReads(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await title(canvas)).toHaveTextContent("Choose a message broker");
    await expect(await canvas.findByRole("table", { name: "Options by rank" })).toBeInTheDocument();
    await expect(within(canvas.getAllByRole("tablist")[0]).getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["Result", "Matrix", "Weights", "Details"]);
    await userEvent.click(canvas.getByRole("tab", { name: "Details" }));
    await expect(canvas.getByText("order events").tagName).toBe("STRONG");
    await expect(canvas.queryByRole("region", { name: "Conclusion" })).not.toBeInTheDocument();
    await expect(await recordActionNames(canvas, "Comparison")).toEqual(["Promote to Concluded", "Copy", "Save as type template…"]);
  },
};

/** Concluding sends the choice with the version the person was looking at, and its warnings stay readable. */
export const Concludes: Story = {
  beforeEach: () => {
    mockComparisonReads();
    spyOn(api, "post").mockResolvedValue({
      ...buildConcluded(), version_number: 1, warnings: [{ kind: "no_evidence", count: 2, text: "2 scores have no evidence." }],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await title(canvas);
    await userEvent.click(await canvas.findByRole("button", { name: "Next step: Concluded" }));
    await userEvent.click(await screen.findByRole("button", { name: "Promote to Concluded" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Conclude CMP-001" }));
    await waitFor(() => expect(dialog.getByRole("button", { name: "Conclude" })).toBeEnabled());
    await userEvent.click(dialog.getByRole("button", { name: "Conclude" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      "/api/v1/projects/project-1/modules/decisions/comparisons/comparison-1/conclude", expect.objectContaining({ row_version: 3 }),
    ));
    await expect(await screen.findByText("2 scores have no evidence.")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("tab", { name: "Details" }));
    await expect(canvas.getByRole("region", { name: "Conclusion" })).toBeInTheDocument();
  },
};

/** A concluded comparison is locked; an approver approves or returns it, and its editor reopens it. */
export const ConcludedOffersItsMoves: Story = {
  beforeEach: () => {
    mockComparisonReads({ comparison: buildConcluded(), versions: [buildVersionRow()] });
    spyOn(api, "post").mockResolvedValue(buildComparison({ status_reason: "The cost is out of date.", row_version: 5 }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await title(canvas);
    await canvas.findByRole("table", { name: "Options by rank" });
    await userEvent.click(canvas.getByRole("tab", { name: "Details" }));
    await canvas.findByRole("table", { name: "Versions" });
    await expect(canvas.queryByRole("button", { name: /^Edit/ })).not.toBeInTheDocument();
    await expect(await recordActionNames(canvas, "Comparison")).toEqual([
      "Promote to Approved", "Copy", "Create Decision…", "Return to work…", "Reopen…", "Save as type template…",
    ]);
    await chooseRecordAction(canvas, "Comparison", "Return to work…");
    const dialog = within(await screen.findByRole("dialog", { name: "Return this comparison to work?" }));
    await expect(dialog.getByRole("button", { name: "Return to work" })).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox", { name: "Reason" }), "The cost is out of date.");
    await userEvent.click(dialog.getByRole("button", { name: "Return to work" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(expect.stringMatching(/\/return$/), { row_version: 4, reason: "The cost is out of date." }));
    await expect(await canvas.findByRole("status", { name: "Why the comparison is in progress again" })).toHaveTextContent("The cost is out of date.");
  },
};

/** A reader with no right to the comparison sees it with a padlock on the next step, and no control they may not use. */
export const ReaderSeesAPadlock: Story = {
  beforeEach: () => mockComparisonReads({ rights: [], criteria: buildCriteria({ items: [] }) }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await title(canvas);
    await expect(await canvas.findByRole("img", { name: /You do not have permission to promote this record to Concluded/ })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /^Next step/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /^Edit/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Apply template" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("tab", { name: "Details" }));
    await expect(canvas.queryByRole("button", { name: "Attach a file" })).not.toBeInTheDocument();
    await expect(await recordActionNames(canvas, "Comparison")).toEqual(["Copy"]);
  },
};

/** An approver who may not edit approves or returns a conclusion, and is not offered its editor's moves. */
export const ApproverApprovesAndReturns: Story = {
  beforeEach: () => mockComparisonReads({ comparison: buildConcluded(), rights: ["approve"] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await title(canvas);
    await expect(await canvas.findByRole("button", { name: "Next step: Approved" })).toBeInTheDocument();
    await canvas.findByRole("table", { name: "Options by rank" });
    await expect(await recordActionNames(canvas, "Comparison")).toEqual(["Promote to Approved", "Copy", "Create Decision…", "Return to work…"]);
  },
};

/** The editor of a concluded comparison may reopen it and not approve it. */
export const EditorMayNotApprove: Story = {
  beforeEach: () => mockComparisonReads({ comparison: buildConcluded(), rights: ["edit"] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await title(canvas);
    await expect(await canvas.findByRole("img", { name: /You do not have permission to promote this record to Approved/ })).toBeInTheDocument();
    await canvas.findByRole("table", { name: "Options by rank" });
    await expect(await recordActionNames(canvas, "Comparison")).toEqual(["Copy", "Create Decision…", "Reopen…"]);
  },
};

/** Where the project does not approve comparisons, Concluded is the last step and nobody returns it. */
export const ApprovalTurnedOff: Story = {
  beforeEach: () => mockComparisonReads({
    comparison: buildConcluded(), lifecycle: buildComparisonLifecycle({ disabled: ["approved"], own_disabled: ["approved"], source: "project" }),
  }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await title(canvas);
    await waitFor(() => expect(canvas.queryByText("Approved")).not.toBeInTheDocument());
    await canvas.findByRole("table", { name: "Options by rank" });
    await expect(await recordActionNames(canvas, "Comparison")).toEqual(["Copy", "Create Decision…", "Reopen…", "Save as type template…"]);
  },
};

/** A project that does not use Decisions is not offered one. */
export const DecisionsSwitchedOff: Story = {
  beforeEach: () => mockComparisonReads({ comparison: buildConcluded(), decisionsOn: false }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await title(canvas);
    await canvas.findByRole("table", { name: "Options by rank" });
    await expect(await recordActionNames(canvas, "Comparison")).toEqual(["Promote to Approved", "Copy", "Return to work…", "Reopen…", "Save as type template…"]);
  },
};

/** What was left out of the created Decision is shown with the way to it. */
export const CreatesADecision: Story = {
  beforeEach: () => {
    mockComparisonReads({ comparison: buildConcluded() });
    spyOn(api, "post").mockResolvedValue({ decision_id: "decision-9", unique_code: "DEC-009", is_linked: true, notices: ["One picture was not copied."] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await title(canvas);
    await chooseRecordAction(canvas, "Comparison", "Create Decision…");
    const dialog = within(await screen.findByRole("dialog"));
    await waitFor(() => expect(dialog.getByRole("button", { name: "Create Decision" })).toBeEnabled());
    await userEvent.click(dialog.getByRole("button", { name: "Create Decision" }));
    await expect(await screen.findByText("One picture was not copied.")).toBeInTheDocument();
    await expect(screen.getByRole("button", { name: "Open DEC-009" })).toBeInTheDocument();
  },
};

/** A comparison without criteria is offered those of its type. */
export const OffersTheTypesTemplate: Story = {
  beforeEach: () => {
    mockComparisonReads({ criteria: buildCriteria({ items: [] }) });
    spyOn(api, "post").mockResolvedValue({ criteria_added: 2, notices: [] });
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Apply template" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(expect.stringMatching(/\/apply-template$/), { row_version: 3 }));
  },
};

/** The criteria become the project's template of the type, after a confirmation. */
export const SavesItsCriteriaAsTheTemplate: Story = {
  beforeEach: () => {
    mockComparisonReads({ criteria: buildCriteria({ items: [buildCriterion(), buildCriterion({ id: "c-2", label: "Cost", basis: null })] }) });
    spyOn(api, "put").mockResolvedValue({});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Options by rank" });
    await chooseRecordAction(canvas, "Comparison", "Save as type template…");
    const dialog = within(await screen.findByRole("dialog", { name: "Save as the type's template?" }));
    await expect(dialog.getByText(/Existing comparisons do not change/)).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Save as template" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(expect.stringMatching(/comparison-types\/ct-1$/), {
      template: expect.objectContaining({
        scale_min: 1, scale_max: 5,
        criteria: [expect.objectContaining({ label: "Fit with the need", weight: "3" }), expect.objectContaining({ label: "Cost", weight: null })],
      }),
    }));
  },
};

/** Skipping from Draft concludes with what is recorded. */
export const SkipsToConcluded: Story = {
  beforeEach: () => {
    mockComparisonReads({
      comparison: buildComparison({ status: "draft" }), lifecycle: buildComparisonLifecycle({ skip_transitions: { draft: { concluded: ["in_progress"] } } }),
    });
    spyOn(api, "post").mockResolvedValue({ ...buildConcluded(), version_number: 1, warnings: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await title(canvas);
    await waitFor(async () => expect(await recordActionNames(canvas, "Comparison")).toContain("Skip steps…"));
    await chooseRecordAction(canvas, "Comparison", "Skip steps…");
    const dialog = within(await screen.findByRole("dialog"));
    await userEvent.type(dialog.getByRole("textbox"), "Decided in a workshop.");
    await userEvent.click(dialog.getByRole("button", { name: /^(Save|Skip|Move)/ }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(expect.stringMatching(/\/conclude$/), expect.objectContaining({ row_version: 3 })));
  },
};

/** Independent scoring adds the evaluators and moderation, each after the tabs that every comparison has. */
export const IndependentScoring: Story = {
  beforeEach: () => mockComparisonReads({ comparison: buildComparison({ scoring_mode: "independent" }) }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await title(canvas);
    await userEvent.click(await canvas.findByRole("tab", { name: "Evaluators" }));
    await expect(await canvas.findByRole("table", { name: "Evaluators" })).toBeInTheDocument();
    await expect(await canvas.findByRole("table", { name: "Scores of Alex Morgan" })).toBeInTheDocument();
    await expect(within(canvas.getAllByRole("tablist")[0]).getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["Result", "Matrix", "Weights", "Evaluators", "Moderation", "Details"]);
  },
};

/** A comparison without options opens where the first one is added, and stays there. */
export const WithoutOptionsOpensOnTheMatrix: Story = {
  beforeEach: () => mockComparisonReads({
    scores: buildScores({ option_ids: [], option_labels: [], values: [] }), ranking: buildRanking({ options: [], first_ranked: null }), options: [],
  }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("textbox", { name: "Name of the new option" })).toBeInTheDocument();
    await expect(canvas.getByRole("tab", { name: "Matrix" })).toHaveAttribute("aria-selected", "true");
    await expect(canvas.getByText("This comparison has no options yet.")).toBeInTheDocument();
  },
};

/** Options without criteria have nothing to rank either. */
export const WithoutCriteriaOpensOnTheMatrix: Story = {
  beforeEach: () => mockComparisonReads({
    scores: buildScores({ criteria: [], values: [[], [], []] }), criteria: buildCriteria({ items: [] }), options: OPTIONS.map((o) => ({ ...o, cells: [] })),
  }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("This comparison has no evaluation criteria yet.")).toBeInTheDocument();
    await expect(canvas.getByRole("tab", { name: "Matrix" })).toHaveAttribute("aria-selected", "true");
  },
};

export const NotFound: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Comparison not found."));
  },
  play: async ({ canvasElement }) => expect(await within(canvasElement).findByText("Comparison not found.")).toBeInTheDocument(),
};

/** A record of the project, a typed name of the same form, and a record of another project, as the server stores their names. */
const NAMES = ["REQ-004 Managed queue", "ISO-9001 certified broker", "BETA-REQ-004 Shared table"];

const namesFromRecords = () => {
  mockComparisonReads({
    comparison: buildComparison({ record_codes: ["REQ-004", "REQ-007"], recommended_options: [{ id: "option-1", label: NAMES[0] }] }),
    criteria: buildCriteria({ items: [buildCriterion({ label: "REQ-007 Order of events" })] }),
    ranking: buildRanking({ options: buildRanking().options.map((option, index) => ({ ...option, label: NAMES[index] })) }),
    scores: buildScores({ option_labels: NAMES }),
    options: OPTIONS.map((option, index) => buildOption({ ...option, label: NAMES[index] })),
  });
  spyOn(api, "put").mockResolvedValue({ row_version: 4, notices: [] });
};

/** Names taken from the project's own records carry the project code; a typed name and another project's record stay as they are. */
export const NamesFollowTheRecordCodeRule: Story = {
  decorators: [withProjectCode("ACME")],
  beforeEach: namesFromRecords,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const result = within(await canvas.findByRole("table", { name: "Options by rank" }));
    for (const name of ["ACME-REQ-004 Managed queue", "ISO-9001 certified broker", "BETA-REQ-004 Shared table"]) {
      await expect(result.getByText(name)).toBeInTheDocument();
    }
    await userEvent.click(canvas.getByRole("tab", { name: "Matrix" }));
    const matrix = within(await canvas.findByRole("table", { name: "Evaluation matrix" }));
    await expect(await matrix.findByRole("spinbutton", { name: "Score of ACME-REQ-004 Managed queue under ACME-REQ-007 Order of events" })).toBeInTheDocument();
    await userEvent.click(matrix.getByRole("button", { name: "ACME-REQ-004 Managed queue" }));
    const dialog = within(await screen.findByRole("dialog"));
    const name = dialog.getByRole("textbox", { name: "Name" });
    await expect(name).toHaveValue("ACME-REQ-004 Managed queue");
    await userEvent.type(name, " (hosted)");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(
      expect.stringMatching(/\/options\/option-1$/), expect.objectContaining({ label: "REQ-004 Managed queue (hosted)" }),
    ));
  },
};

/** With the project code turned off in the person's preferences, an own record's code is bare and another project's is not. */
export const NamesWithoutTheProjectCode: Story = {
  decorators: [withProjectCode("ACME"), withAuth(buildUser({ id: "user-1", ui_preferences: { show_project_code: false } }))],
  beforeEach: namesFromRecords,
  play: async ({ canvasElement }) => {
    const result = within(await within(canvasElement).findByRole("table", { name: "Options by rank" }));
    for (const name of NAMES) await expect(result.getByText(name)).toBeInTheDocument();
  },
};

let releaseRanking: () => void = () => undefined;

/** After scores are saved, options are recommended from the result that follows from them and not from the one shown before. */
export const RecommendsOnlyFromTheLatestResult: Story = {
  beforeEach: () => {
    mockComparisonReads();
    const read = (api.get as unknown as Mock<(path: string) => Promise<unknown>>).getMockImplementation()!;
    let saved = false;
    const held = new Promise<void>((resolve) => { releaseRanking = resolve; });
    spyOn(api, "put").mockImplementation(async () => { saved = true; return { row_version: 4, notices: [] }; });
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (saved && path.endsWith("/comparisons/comparison-1")) return buildComparison({ row_version: 4 });
      if (saved && path.endsWith("/criteria")) return buildCriteria({ row_version: 4 });
      if (saved && path.endsWith("/ranking")) { await held; return buildRanking(); }
      return read(path);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Options by rank" });
    await userEvent.click(canvas.getByRole("tab", { name: "Matrix" }));
    const score = await canvas.findByRole("spinbutton", { name: "Score of Managed queue under Fit with the need" });
    await userEvent.clear(score);
    await userEvent.type(score, "1");
    await userEvent.click(canvas.getByRole("button", { name: "Save 1 change" }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    await userEvent.click(canvas.getByRole("tab", { name: "Result" }));
    await expect(canvas.getByRole("button", { name: "Recommend options…" })).toBeDisabled();
    releaseRanking();
    await waitFor(() => expect(canvas.getByRole("button", { name: "Recommend options…" })).toBeEnabled());
  },
};

/** What the type enforces and the comparison lacks stands on the page until a person applies it. */
export const EnforcedCriteriaMissing: Story = {
  beforeEach: () => {
    mockComparisonReads({ criteria: buildCriteria({ enforced_gaps: ENFORCED_GAPS }) });
    spyOn(api, "post").mockResolvedValue({ row_version: 4, notices: [], criteria_added: 1, criteria_changed: 1 });
  },
  play: async ({ canvasElement }) => {
    const notice = within(await within(canvasElement).findByRole("status", { name: "Enforced criteria" }));
    await userEvent.click(notice.getByRole("button", { name: "Apply enforced criteria" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(expect.stringMatching(/\/apply-enforced-criteria$/), { row_version: 3, discard_scores: false }));
  },
};

/** The rest of the template can still be applied while only its enforced criteria are there. */
export const OnlyTheEnforcedCriteria: Story = {
  beforeEach: () => mockComparisonReads({
    types: [{ ...COMPARISON_TYPES[0], template: ENFORCING }], scores: buildScores({ values: [[null], [null], [null]], criteria: buildScores().criteria.slice(0, 1) }),
    criteria: buildCriteria({ items: [buildCriterion({ enforced_by_type: "Solution selection" })] }),
  }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Only the enforced criteria so far")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Apply template" })).toBeInTheDocument();
  },
};
