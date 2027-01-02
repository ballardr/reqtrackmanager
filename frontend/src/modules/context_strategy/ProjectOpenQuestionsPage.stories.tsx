import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildRecordColumns } from "../../testing/recordTablesFixtures";
import { expectHeaderOrdersText } from "../../testing/sortHelpers";
import { buildProject, buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { ProjectOpenQuestionsPage } from "./ProjectOpenQuestionsPage";
import type { ModuleNavEntry } from "../../api/types";
import { groupedModules } from "../../testing/navGroupFixtures";
import type { OpenQuestion } from "./types";
import { expectTilesShowTheRows } from "../../testing/tileView";
import { openListMenu, chooseExport } from "../../testing/listActionsMenu";
import { asReader } from "../../testing/recordAccessFixtures";
import { expectReaderList } from "../../testing/readerView";

const PROJECT_ID = "project-1";
const daysFromNow = (days: number) => new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10);

function question(overrides: Partial<OpenQuestion> = {}): OpenQuestion {
  return {
    id: "oq-1", project_id: PROJECT_ID, unique_code: "OQ-001", creator_id: "user-1",
    question: "Which regions are in scope?", context: "", evidence: "", priority: "high", status: "open",
    owner: null, due_date: null, is_locked: false, created_at: "2026-01-05T09:00:00Z", updated_at: "2026-01-05T09:00:00Z",
    ...overrides,
  };
}

function mockPageApis(questions: OpenQuestion[], modules: ModuleNavEntry[] = []) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === `/api/v1/projects/${PROJECT_ID}/enabled-modules`) return modules;
    if (path.endsWith("/records/open_question/columns")) return buildRecordColumns({ label: "Open questions" });
    if (path === `/api/v1/projects/${PROJECT_ID}`) return buildProject({ id: PROJECT_ID, organization_id: "org-1" });
    if (path.startsWith(`/api/v1/projects/${PROJECT_ID}/modules/context_strategy/open-questions`)) return questions;
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const QUESTIONS = [
  question({ id: "overdue-unowned", question: "Overdue and unowned", due_date: daysFromNow(-12) }),
  question({ id: "overdue-owned", question: "Overdue but owned", due_date: daysFromNow(-3), owner: { type: "user", id: "user-2", label: "Jamie Lee", member_count: null, exists: true } }),
  question({ id: "future-unowned", question: "Due later, unowned", due_date: daysFromNow(20) }),
  question({ id: "resolved-overdue", question: "Resolved long ago", due_date: daysFromNow(-30), status: "completed" }),
];

const meta: Meta<typeof ProjectOpenQuestionsPage> = {
  title: "Modules/ContextStrategy/ProjectOpenQuestionsPage",
  component: ProjectOpenQuestionsPage,
  decorators: [
    // `parameters.query` opens the page the way a report figure's link does (`?open=1&overdue=1`).
    (Story, context) =>
      withRouter(
        `/projects/${PROJECT_ID}/modules/context_strategy/open-questions${context.parameters.query ?? ""}`,
        "/projects/:projectId/modules/context_strategy/open-questions",
      )(Story, context),
    withStatefulAuth(buildUser()),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ProjectOpenQuestionsPage>;

export const ListsOpenQuestions: Story = {
  parameters: { query: "?open=0" },
  beforeEach: () => mockPageApis(QUESTIONS),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Overdue and unowned")).toBeInTheDocument());
    await expect(canvas.getByText("Resolved long ago")).toBeInTheDocument();
    await expect(canvas.getByRole("columnheader", { name: "Code" })).toBeInTheDocument();
    await expect(canvas.getAllByText(/OQ-\d{3}/).length).toBeGreaterThan(0);
  },
};

/** The rows as tiles, and back. */
export const RowsAsTiles: Story = {
  ...ListsOpenQuestions,
  play: async ({ canvasElement }) => expectTilesShowTheRows(canvasElement, "Open questions"),
};

/** The question cell shows the words without marks and draws an equation, never the TeX or the marks. */
export const QuestionCellShowsPlainWordsWithEquationsDrawn: Story = {
  beforeEach: () => mockPageApis([question({ id: "oq-eq", question: "Is the **peak** load \\(\\sigma = F/A\\) within limits?" })]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvasElement.querySelector(".markdown-summary")).not.toBeNull());
    const cell = canvasElement.querySelector<HTMLElement>(".markdown-summary") as HTMLElement;
    await expect(cell.textContent).toContain("Is the peak load");
    await expect(cell.textContent).not.toMatch(/\*|\\\(/);
    await expect(cell.querySelector(".katex")).not.toBeNull();
    await expect(canvas.queryByText(/\*\*peak\*\*/)).not.toBeInTheDocument();
  },
};

/** The list opens on unresolved questions only, with the filter shown ticked. */
export const OpensOnOpenQuestionsByDefault: Story = {
  beforeEach: () => mockPageApis(QUESTIONS),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Overdue and unowned")).toBeInTheDocument());
    await expect(canvas.queryByText("Resolved long ago")).not.toBeInTheDocument();
    const openOnly = canvas.getByRole("checkbox", { name: "Open only" });
    await expect(openOnly).toBeChecked();
    await userEvent.click(openOnly);
    await expect(await canvas.findByText("Resolved long ago")).toBeInTheDocument();
  },
};

/** Open and investigating are open; completed and abandoned are not. */
export const OpenStatusesAreTheUnresolvedOnes: Story = {
  beforeEach: () => mockPageApis(
    (["open", "investigating", "completed", "abandoned"] as const)
      .map((status, i) => question({ id: `q-${i}`, unique_code: `OQ-00${i + 1}`, question: `Question ${status}`, status })),
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Question open")).toBeInTheDocument());
    await expect(canvas.getByText("Question investigating")).toBeInTheDocument();
    await expect(canvas.queryByText("Question completed")).not.toBeInTheDocument();
    await expect(canvas.queryByText("Question abandoned")).not.toBeInTheDocument();
  },
};

/** A link that names a status shows that slice, so the default never produces an empty list. */
export const AStatusLinkStartsWithOpenOnlyOff: Story = {
  parameters: { query: "?status=completed" },
  beforeEach: () => mockPageApis(QUESTIONS),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Resolved long ago")).toBeInTheDocument());
    await expect(canvas.queryByText("Overdue and unowned")).not.toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Open only" })).not.toBeChecked();
  },
};

/** When only the default hides everything, the empty state says why. */
export const EmptyBecauseOfOpenOnlySaysSo: Story = {
  beforeEach: () => mockPageApis([question({ status: "completed" })]),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByText(/^No open Open Questions\. Untick Open only/)).toBeInTheDocument());
  },
};

/** The report's "Overdue" figure: unresolved questions whose due date has passed. */
export const OpensOverdueFromAReportFigure: Story = {
  parameters: { query: "?open=1&overdue=1" },
  beforeEach: () => mockPageApis(QUESTIONS),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Overdue and unowned")).toBeInTheDocument());
    await expect(canvas.getByText("Overdue but owned")).toBeInTheDocument();
    await expect(canvas.queryByText("Due later, unowned")).not.toBeInTheDocument();
    await expect(canvas.queryByText("Resolved long ago")).not.toBeInTheDocument(); // resolved is not "open"
    await expect(canvas.getByRole("checkbox", { name: "Overdue only" })).toBeChecked();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Overdue only" }));
    await expect(canvas.getByText("Due later, unowned")).toBeInTheDocument();
  },
};

/** The report's "Unowned" figure. */
export const OpensUnownedFromAReportFigure: Story = {
  parameters: { query: "?open=1&unowned=1" },
  beforeEach: () => mockPageApis(QUESTIONS),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Due later, unowned")).toBeInTheDocument());
    await expect(canvas.getByText("Overdue and unowned")).toBeInTheDocument();
    await expect(canvas.queryByText("Overdue but owned")).not.toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Unowned only" })).toBeChecked();
  },
};

/** Export and Import are on the title row; Export carries the page's filters (the server applies the same rules). */
export const ExportCarriesThePageFilters: Story = {
  beforeEach: () => {
    mockPageApis(QUESTIONS);
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["code\n"], { type: "text/csv" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Overdue and unowned")).toBeInTheDocument());
    await expect((await openListMenu(canvas)).getByRole("menuitem", { name: "Import from CSV" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await chooseExport(canvas, "CSV");
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith("/api/v1/projects/project-1/records/open_question/export?open_only=true&sort=code&order=asc"));
  },
};

/** The Question header orders the open questions, ascending then descending. */
export const QuestionHeaderSortsTheOpenQuestions: Story = {
  beforeEach: () => mockPageApis(QUESTIONS),
  play: async ({ canvasElement }) => {
    const table = await within(canvasElement).findByRole("table");
    await expectHeaderOrdersText(table, "Question");
  },
};

/** Due is on by default; the column chooser hides it and the reset shows it again. */
export const DueColumnIsOptionalAndOnByDefault: Story = {
  parameters: { query: "?open=0" },
  beforeEach: () => mockPageApis(QUESTIONS),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Open questions" });
    for (const name of ["Question", "Code", "Priority", "Status", "Due"]) {
      await expect(within(table).getByRole("columnheader", { name })).toBeInTheDocument();
    }
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Due" }));
    await expect(within(table).queryByRole("columnheader", { name: "Due" })).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(within(table).getByRole("columnheader", { name: "Due" })).toBeInTheDocument();
  },
};

/** Open questions share a tab strip with Decisions (a page of another module), its own tab selected. */
export const ShowsTheDecisionsGroupTabs: Story = {
  parameters: { query: "?open=0" },
  beforeEach: () => mockPageApis(QUESTIONS, groupedModules(PROJECT_ID)),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const tabs = await canvas.findAllByRole("tab");
    await expect(tabs.map((tab) => tab.textContent)).toEqual(["Decisions", "Open questions"]);
    await expect(canvas.getByRole("tab", { name: "Open questions" })).toHaveAttribute("aria-selected", "true");
    await expect(canvas.getByRole("heading", { level: 1, name: "Open questions" })).toBeInTheDocument();
  },
};

/** A person who may not create records sees the list and is not offered a new one. */
export const AReaderIsNotOfferedANewRecord: Story = {
  beforeEach: () => {
    mockPageApis(QUESTIONS);
    asReader();
  },
  play: async ({ canvasElement }) => {
    await expectReaderList(canvasElement, QUESTIONS[0].question, "New Open Question");
  },
};
