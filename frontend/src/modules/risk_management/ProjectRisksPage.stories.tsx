import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildRecordColumns } from "../../testing/recordTablesFixtures";
import { expectHeaderOrdersText } from "../../testing/sortHelpers";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { buildRisk, buildRiskScheme, ORG_USERS, PROJECT_ID, RISK_TYPES } from "./riskFixtures";
import { ProjectRisksPage } from "./ProjectRisksPage";
import type { Risk } from "./types";
import { expectTilesShowTheRows } from "../../testing/tileView";
import { openListMenu, chooseExport } from "../../testing/listActionsMenu";
import { DESKTOP_CONTENT_WIDTH, expectNameReadable } from "../../testing/listTitle";
import { asReader } from "../../testing/recordAccessFixtures";
import { expectReaderList } from "../../testing/readerView";

const RISKS: Risk[] = [
  buildRisk(),
  buildRisk({
    id: "risk-2", unique_code: "RSK-002", title: "Test rig unavailable", status: "mitigated", risk_type_id: "rt-1", risk_type_name: "Safety",
    inherent_likelihood_level_id: "lik-1", inherent_consequence_level_id: "con-5",
    inherent_rating: { scoring_model_key: "lxc", raw: 5, normalised: 0.2, label: "High", tone: "warning" },
    residual_likelihood_level_id: "lik-1", residual_consequence_level_id: "con-2",
    residual_rating: { scoring_model_key: "lxc", raw: 2, normalised: 0.08, label: "Low", tone: "muted" },
    is_effectively_treated: true, effective_treatment_count: 1, owner: { type: "org_group", id: "group-1", label: "Safety Board", member_count: 2, exists: true }, review_date: "2020-01-01", is_review_overdue: true,
  }),
];

function mockApis(risks: Risk[] = RISKS) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/records/risk/columns")) return buildRecordColumns({ label: "Risks" });
    if (path.includes("/scoring-schemes/risk")) return buildRiskScheme();
    if (path.includes("/risk-types")) return RISK_TYPES;
    if (path.split("?")[0].endsWith("/modules/risk_management/risks")) return risks;
    if (path.includes("/users")) return ORG_USERS;
    if (path.endsWith("/groups")) return [];
    if (path.endsWith(`/projects/${PROJECT_ID}`)) return { id: PROJECT_ID, organization_id: "org-1" };
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const meta: Meta<typeof ProjectRisksPage> = {
  title: "Modules/RiskManagement/ProjectRisksPage",
  component: ProjectRisksPage,
  decorators: [
    withStatefulAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    // `parameters.query` opens the page the way a link with a status or `open=0` does.
    (Story, context) =>
      withRouter(
        `/projects/${PROJECT_ID}/modules/risk_management/risks${context.parameters.query ?? ""}`,
        "/projects/:projectId/modules/risk_management/risks",
      )(Story, context),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ProjectRisksPage>;

/** Every register column is shown by default; the column chooser hides Owner and the reset shows it again. */
export const ColumnChooserHidesAnOptionalColumn: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Risks" });
    for (const name of ["Code", "Title", "Type", "Inherent", "Residual", "Status", "Owner", "Next review"]) {
      await expect(within(table).getByRole("columnheader", { name })).toBeInTheDocument();
    }
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Owner" }));
    await expect(within(table).queryByRole("columnheader", { name: "Owner" })).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(within(table).getByRole("columnheader", { name: "Owner" })).toBeInTheDocument();
  },
};

export const RegisterShowsRatingsStatusOwnerAndOverdue: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Risks" });
    const row = within(within(table).getByRole("link", { name: "RSK-002" }).closest("tr")!);
    await expect(row.getByText("Test rig unavailable")).toBeInTheDocument();
    await expect(row.getByText("High")).toHaveClass("badge--warning");
    await expect(row.getByText("Low")).toHaveClass("badge--muted");
    await expect(row.getByText("Mitigated")).toBeInTheDocument();
    await expect(row.getByText("Safety Board")).toBeInTheDocument();
    await expect(row.getByText("Organisation group, 2 members")).toBeInTheDocument();
    await expect(row.getByText("Overdue")).toBeInTheDocument();
    await expect(within(table).getByRole("link", { name: "RSK-001" })).toHaveAttribute(
      "href", `/projects/${PROJECT_ID}/modules/risk_management/risks/risk-1`,
    );
  },
};

/** The rows as tiles, and back. */
export const RowsAsTiles: Story = {
  ...RegisterShowsRatingsStatusOwnerAndOverdue,
  play: async ({ canvasElement }) => expectTilesShowTheRows(canvasElement, "Risks"),
};

const COMPLETED_RISK = buildRisk({ id: "risk-3", unique_code: "RSK-003", title: "Retired supplier risk", status: "completed", allowed_next_statuses: [] });

/** The register opens on open risks only; unticking the filter shows the completed ones. */
export const OpensOnOpenRisksByDefault: Story = {
  beforeEach: () => mockApis([...RISKS, COMPLETED_RISK]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Risks" });
    await expect(canvas.getByRole("checkbox", { name: "Open only" })).toBeChecked();
    await expect(canvas.getByRole("link", { name: "RSK-001" })).toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: "RSK-003" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Open only" }));
    await expect(await canvas.findByRole("link", { name: "RSK-003" })).toBeInTheDocument();
  },
};

/** Each status the register treats as open stays listed; every other status is hidden by the default. */
export const OpenStatusesAreTheOnesStillBeingManaged: Story = {
  beforeEach: () => mockApis([
    ...(["identified", "assessed", "treatment_planned", "treatment_in_progress", "mitigated", "accepted"] as const)
      .map((status, i) => buildRisk({ id: `open-${i}`, unique_code: `RSK-10${i}`, title: `Open ${status}`, status })),
    ...(["transferred", "avoided", "realised", "rejected", "completed"] as const)
      .map((status, i) => buildRisk({ id: `done-${i}`, unique_code: `RSK-20${i}`, title: `Done ${status}`, status })),
  ]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Risks" });
    await expect(canvas.getAllByRole("link", { name: /^RSK-10\d$/ })).toHaveLength(6);
    await expect(canvas.queryAllByRole("link", { name: /^RSK-20\d$/ })).toHaveLength(0);
  },
};

/** A link that names a status shows that slice, so the default never produces an empty register. */
export const AStatusLinkStartsWithOpenOnlyOff: Story = {
  parameters: { query: "?status=completed" },
  beforeEach: () => mockApis([...RISKS, COMPLETED_RISK]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("link", { name: "RSK-003" })).toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: "RSK-001" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Open only" })).not.toBeChecked();
  },
};

/** `open=0` turns the default off. */
export const OpenZeroShowsEverything: Story = {
  parameters: { query: "?open=0" },
  beforeEach: () => mockApis([...RISKS, COMPLETED_RISK]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("link", { name: "RSK-003" })).toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Open only" })).not.toBeChecked();
  },
};

/** When only the default hides everything, the empty state says why. */
export const EmptyBecauseOfOpenOnlySaysSo: Story = {
  beforeEach: () => mockApis([COMPLETED_RISK]),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByText(/^No open Risks\. Untick Open only/)).toBeInTheDocument());
  },
};

export const EmptyProjectSaysSo: Story = {
  beforeEach: () => mockApis([]),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByText("No Risks recorded for this project yet.")).toBeInTheDocument());
  },
};

export const StatusFilterUsesLabels: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Risks" });
    await userEvent.selectOptions(canvas.getByLabelText("Status"), "mitigated");
    await waitFor(() => expect(canvas.queryByRole("link", { name: "RSK-001" })).not.toBeInTheDocument());
    await expect(canvas.getByRole("link", { name: "RSK-002" })).toBeInTheDocument();
  },
};

export const OverdueFilterNarrowsTheRegister: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Risks" });
    await userEvent.click(canvas.getByLabelText("Review overdue"));
    await waitFor(() => expect(canvas.queryByRole("link", { name: "RSK-001" })).not.toBeInTheDocument());
    await expect(canvas.getByRole("link", { name: "RSK-002" })).toBeInTheDocument();
  },
};

export const NoEffectiveTreatmentFilter: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Risks" });
    await userEvent.click(canvas.getByLabelText("No effective treatment"));
    await waitFor(() => expect(canvas.queryByRole("link", { name: "RSK-002" })).not.toBeInTheDocument());
    await expect(canvas.getByRole("link", { name: "RSK-001" })).toBeInTheDocument();
  },
};

/** Clicking a matrix cell returns to the register narrowed to that cell, with a chip naming it. */
export const MatrixCellNarrowsTheRegister: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Risks" });
    await userEvent.click(canvas.getByRole("button", { name: "Matrix view" }));
    await userEvent.click(await canvas.findByRole("button", { name: /Likelihood Likely, Consequence Major: High, 1 item/ }));
    await expect(await canvas.findByText(/Inherent: Likely likelihood, Major consequence/)).toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: "RSK-002" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Clear matrix filter" }));
    await expect(await canvas.findByRole("link", { name: "RSK-002" })).toBeInTheDocument();
  },
};

/** An address opens the matrix; the filters stay, the column chooser does not, and there is no second row of tabs. */
export const AddressOpensTheMatrix: Story = {
  parameters: { query: "?view=matrix" },
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Matrix view" })).toHaveAttribute("aria-pressed", "true");
    await expect(await canvas.findByRole("button", { name: /Likelihood Likely, Consequence Major: High, 1 item/ })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Choose columns" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("tab")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await expect(await canvas.findByRole("table", { name: "Risks" })).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Choose columns" })).toBeInTheDocument();
  },
};

/** On a phone the matrix view and the three buttons fit the page. */
export const MatrixOnAPhone: Story = {
  ...AddressOpensTheMatrix,
  globals: { viewport: { value: "mobile1" } },
  render: () => <div style={{ width: 375 }}><ProjectRisksPage /></div>,
  play: async ({ canvasElement }) => {
    const matrix = await within(canvasElement).findByRole("button", { name: "Matrix view" });
    await expect(matrix.getBoundingClientRect().right).toBeLessThanOrEqual(375 + canvasElement.getBoundingClientRect().left + 16);
  },
};

/** Widened to a parent project, the matrix plots that project's risks too (levels are organisation-wide),
 * so a product's risk can be read across the sub-projects that make it up. */
export const MatrixPlotsRisksOfRelatedProjects: Story = {
  decorators: [withStatefulAuth(buildUser({ id: "user-1", ui_preferences: { default_project_scope: "parents" } }))],
  beforeEach: () => {
    const foreign = buildRisk({
      id: "risk-9", unique_code: "RSK-009", title: "Parent project risk",
      from_project_id: "project-parent", from_project_name: "Platform", from_project_code: "PLAT",
    });
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/scope-options")) return { has_parents: true, has_children: false, truncated: false };
      if (path.includes("/scoring-schemes/risk")) return buildRiskScheme();
      if (path.includes("/risk-types")) return RISK_TYPES;
      if (path.split("?")[0].endsWith("/modules/risk_management/risks")) return path.includes("project_scope=parents") ? [...RISKS, foreign] : RISKS;
      if (path.includes("/users")) return ORG_USERS;
      if (path.endsWith("/groups")) return [];
      if (path.endsWith(`/projects/${PROJECT_ID}`)) return { id: PROJECT_ID, organization_id: "org-1" };
      throw new Error(`Unmocked GET: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Risks" });
    await expect(within(table).getByText("From Platform")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Matrix view" }));
    await expect(await canvas.findByRole("button", { name: /Likelihood Likely, Consequence Major: High, 2 items/ })).toBeInTheDocument();
  },
};

export const NewRiskPostsTheForm: Story = {
  beforeEach: () => {
    mockApis();
    spyOn(api, "post").mockResolvedValue(buildRisk({ id: "risk-3" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "New risk" }));
    const dialog = within(within(document.body).getByRole("dialog", { name: "New risk" }));
    await userEvent.type(dialog.getByLabelText("Risk title"), "Vendor lock-in");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/modules/risk_management/risks`,
        expect.objectContaining({ title: "Vendor lock-in", owner: { type: "user", id: "user-1" } }),
      ),
    );
  },
};

/** Export and Import are on the title row; Export carries the register's filters (the server applies the same rules). */
export const ExportCarriesTheRegistersFilters: Story = {
  parameters: { query: "?overdue=1&status=mitigated" },
  beforeEach: () => {
    mockApis();
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["code\n"], { type: "text/csv" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Risks" });
    await expect((await openListMenu(canvas)).getByRole("menuitem", { name: "Import from CSV" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await chooseExport(canvas, "CSV");
    await waitFor(() =>
      expect(api.getForBlob).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/records/risk/export?status=mitigated&review_overdue=true&sort=code&order=asc`,
      ),
    );
  },
};

export const DarkTheme: Story = { ...RegisterShowsRatingsStatusOwnerAndOverdue, globals: { theme: "dark" } };

/** The Title header orders the risks, ascending then descending. */
export const TitleHeaderSortsTheRisks: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const table = await within(canvasElement).findByRole("table", { name: "Risks" });
    await expectHeaderOrdersText(table, "Title");
  },
};

/** On a desktop window the title column keeps its floor width, so a long one is read over a few lines. */
export const LongNameStaysReadable: Story = {
  decorators: [(Story) => <div style={{ width: DESKTOP_CONTENT_WIDTH }}><Story /></div>],
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    await expectNameReadable(await within(canvasElement).findByRole("table", { name: "Risks" }), "Title");
  },
};

/** The combined Rating column and Components are offered in the column chooser and start off. */
export const RatingAndComponentsAreOffered: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Risks" });
    await expect(within(table).queryByRole("columnheader", { name: "Rating" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await expect(within(dialog).getByRole("checkbox", { name: "Components" })).not.toBeChecked();
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Rating" }));
    await expect(within(table).getByRole("columnheader", { name: "Rating" })).toBeInTheDocument();
    const row = within(within(table).getByRole("link", { name: "RSK-002" }).closest("tr")!);
    const pair = row.getByRole("img", { name: "after treatment" }).parentElement!;
    await expect(pair).toHaveTextContent("HighLow");
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(within(table).queryByRole("columnheader", { name: "Rating" })).not.toBeInTheDocument();
  },
};

/** A person who may not create records sees the list and is not offered a new one. */
export const AReaderIsNotOfferedANewRecord: Story = {
  beforeEach: () => {
    mockApis();
    asReader();
  },
  play: async ({ canvasElement }) => {
    await expectReaderList(canvasElement, RISKS[0].title, "New risk");
  },
};
