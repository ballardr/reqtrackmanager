import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { ArtefactLinkCandidate, ArtefactLinkTypeOption } from "../api/artefactLinks";
import type { Category, Component, ProjectStage } from "../api/types";
import { chooseMove, dragGripTo } from "../testing/rowDrag";
import {
  buildFileAsset, buildProjectListItem, buildRequirement, buildStageWorkflow, buildUser,
  withRouter, withStatefulAuth, withTerminology, withToast,
  buildRequirementTypes,
} from "../testing/storybook-helpers";
import { buildCandidate, buildOption } from "../testing/artefactLinksFixtures";
import { buildRecordColumns } from "../testing/recordTablesFixtures";
import { buildVocabulary } from "../testing/tagsFixtures";
import { RequirementsPage } from "./RequirementsPage";
import { openListMenu, chooseExport } from "../testing/listActionsMenu";
import { DESKTOP_CONTENT_WIDTH, expectNameReadable } from "../testing/listTitle";

const PROJECT_ID = "project-1";

const components: Component[] = [
  { id: "c1", project_id: PROJECT_ID, name: "Authentication", prefix: "AUTH", sort_order: 0 },
  { id: "c2", project_id: PROJECT_ID, name: "Reporting", prefix: "RPT", sort_order: 1 },
];
const categories: Category[] = [
  { id: "cat1", project_id: PROJECT_ID, component_id: "c1", name: "Login", prefix: "LOG", sort_order: 0 },
  { id: "cat2", project_id: PROJECT_ID, component_id: "c2", name: "Export", prefix: "EXP", sort_order: 0 },
];
const stages: ProjectStage[] = [
  { id: "s1", project_id: PROJECT_ID, name: "Build", workflow_id: "wf1", workflow_name: "Standard", phase_id: "ph-scoping", phase_name: "Scoping", phase_kind: "open", sort_order: 0, is_current: true, approved_at: null, completed_at: null, completed_by: null, owner: null, review_deadline: null },
  { id: "s2", project_id: PROJECT_ID, name: "Test", workflow_id: "wf1", workflow_name: "Standard", phase_id: "ph-scoping", phase_name: "Scoping", phase_kind: "open", sort_order: 1, is_current: false, approved_at: null, completed_at: null, completed_by: null, owner: null, review_deadline: null },
];

/** The quick-link field's finder reads: the link types usable from a new requirement and the records a search finds. */
function finderReply(path: string, options: ArtefactLinkTypeOption[], candidates: ArtefactLinkCandidate[]): unknown {
  if (path.includes("/link-candidates")) return { items: candidates, truncated: false };
  return options;
}

function mockRequirementsListApis(
  myRoles: "manager" | "member",
  opts: {
    components?: Component[]; categories?: Category[]; linkOptions?: ArtefactLinkTypeOption[]; candidates?: ArtefactLinkCandidate[];
    withTags?: boolean;
    /** The project has a parent the viewer can open; a widened list then adds the parent's requirement. */
    withParent?: boolean;
    /** Both requirements are in one component and category, so they have an order. */
    oneOrder?: boolean;
    stages?: ProjectStage[];
  } = {},
) {
  const comps = opts.components ?? components;
  const cats = opts.categories ?? categories;
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (opts.withTags && path.endsWith(`/projects/${PROJECT_ID}/tags`)) return buildVocabulary();
    if (path.endsWith("/records/requirement/columns")) return buildRecordColumns();
    if (path.endsWith("/scope-options")) return { has_parents: opts.withParent === true, has_children: false, truncated: false };
    if (path.endsWith("/my-roles")) return { roles: myRoles === "manager" ? ["project_manager"] : ["member"] };
    if (path.includes("/artefacts/")) return finderReply(path, opts.linkOptions ?? [], opts.candidates ?? []);
    if (path.includes("archived=false")) return [buildProjectListItem({ id: PROJECT_ID, my_roles: myRoles === "manager" ? ["project_manager"] : ["member"] })];
    if (path.includes("/suggest-prefix")) return { prefix: "" };
    if (path.includes("/components")) return comps;
    if (path.includes("/categories")) return cats;
    if (path.endsWith("/stage-workflows")) return [buildStageWorkflow()];
    if (path.endsWith("/requirement-types")) return buildRequirementTypes();
    if (path.includes("/stages")) return opts.stages ?? stages;
    if (path.includes("custom-fields")) return [];
    if (path.endsWith(`/projects/${PROJECT_ID}`)) return { organization_id: "org-1", name: "Atlas Platform" };
    // The unpaginated project requirements list is distinct from the paginated
    // main list, which goes through `api.getPage` below, not `api.get`.
    if (path.endsWith(`/projects/${PROJECT_ID}/requirements`)) {
      return [buildRequirement({ id: "r1", unique_code: "AUTH-LOG-001", name: "Reset password", component_id: "c1", category_id: "cat1", target_stage_id: "s1" })];
    }
    if (path.includes("/files") || path.includes("/links")) return [];
    if (path.includes("/users")) return [];
    throw new Error(`unmocked path: ${path}`);
  });
  spyOn(api, "getPage").mockImplementation(async (path: string) => {
    const items = [
      buildRequirement({ id: "r1", unique_code: "AUTH-LOG-001", name: "Reset password", component_id: "c1", category_id: "cat1", target_stage_id: "s1" }),
      buildRequirement({ id: "r2", unique_code: "RPT-EXP-002", name: "Nightly export", component_id: opts.oneOrder ? "c1" : "c2", category_id: opts.oneOrder ? "cat1" : "cat2", target_stage_id: "s1", status: "approved" }),
    ];
    if (path.includes("project_scope=parents")) {
      items.push(buildRequirement({
        id: "r3", unique_code: "PLAT-001", name: "Single sign-on", from_project_id: "project-parent",
        from_project_name: "Platform", from_project_code: "PLAT",
      }));
    }
    return { items, total: items.length };
  });
}

const meta: Meta<typeof RequirementsPage> = {
  title: "Pages/RequirementsPage",
  component: RequirementsPage,
  decorators: [
    withStatefulAuth(buildUser({ id: "user-1" })),
    withTerminology(),
    withRouter(`/projects/${PROJECT_ID}/requirements`, "/projects/:projectId/requirements"),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof RequirementsPage>;

export const TilesView: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await expect(canvas.getByText("Nightly export")).toBeInTheDocument();
  },
};

/** The tile shows the Description as its plain words with equations drawn, clamped to three lines, never its Markdown marks. */
export const TilesShowTheDescriptionAsPlainTextWithEquationsDrawn: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    const items = [
      buildRequirement({
        id: "r1", unique_code: "AUTH-LOG-001", name: "Reset password", component_id: "c1", category_id: "cat1", target_stage_id: "s1",
        description: "We as a company have signed up to ***Paris Agreement*** and we must aim to be *green*. Stress \\(\\sigma = F/A\\) holds.",
        reasoning: "Reasoning that the tile no longer shows.",
      }),
    ];
    spyOn(api, "getPage").mockImplementation(async () => ({ items, total: items.length }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    const summary = canvasElement.querySelector<HTMLElement>(".markdown-summary") as HTMLElement;
    await expect(summary.textContent).toContain("signed up to Paris Agreement and we must aim to be green.");
    await expect(summary.textContent).not.toMatch(/[*$]|\\\(/);
    await expect(summary.querySelector(".katex")).not.toBeNull();
    await expect(canvas.queryByText(/Reasoning that the tile/)).not.toBeInTheDocument();
  },
};

/** A plain click on "New requirement" opens the create form as a `Modal` layer (not an inline block that reflows
 * the list underneath), with no menu stop first. Import is not hidden behind it: the list's shared Export and
 * Import controls sit beside it (see `ListActions.stories.tsx` for what they do). */
export const NewRequirementOpensCreateFormDirectly: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: "More options" })).not.toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    // The create form is a `Modal` portalled to `document.body`, so the list underneath stays untouched.
    await expect(within(document.body).getByRole("dialog", { name: "New requirement" })).toBeInTheDocument();
    await expect(within(document.body).getByPlaceholderText("Name")).toBeInTheDocument();
  },
};

/** The shared list actions: Export downloads the list through the generic record table route, Import opens a file picker. */
export const ExportAndImportAreOnTheTitleRow: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["code,name\n"], { type: "text/csv" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await expect((await openListMenu(canvas)).getByRole("menuitem", { name: "Import from CSV" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await chooseExport(canvas, "CSV");
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith("/api/v1/projects/project-1/records/requirement/export"));
  },
};

export const ListView: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await expect(canvas.getByRole("columnheader", { name: "ID" })).toBeInTheDocument();
  },
};

/** The list view draws every column by default; the chooser hides Target and level, and the reset brings it back. */
export const ColumnChooserHidesAnOptionalColumn: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    for (const name of ["ID", "Name", "Target · level", "Component · category"]) {
      await expect(canvas.getByRole("columnheader", { name })).toBeInTheDocument();
    }
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Target and level" }));
    await expect(canvas.queryByRole("columnheader", { name: "Target · level" })).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(canvas.getByRole("columnheader", { name: "Target · level" })).toBeInTheDocument();
  },
};

/** Column-header sorting — this list is backend-
 * paginated (`PAGE_SIZE`/`LoadMoreButton`), so a header click refetches with
 * `sort`/`order` query params rather than reordering just the loaded page. */
export const SortByNameRefetchesWithSortParams: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await userEvent.click(canvas.getByRole("button", { name: "Name" }));
    await waitFor(() =>
      expect(api.getPage).toHaveBeenLastCalledWith(expect.stringContaining("sort=name&order=asc"))
    );
    // Re-queried after every click: `reload()` clears `requirements` and
    // remounts the table, so an earlier `th` reference goes stale.
    await waitFor(() =>
      expect(canvas.getByRole("button", { name: "Name" }).closest("th")).toHaveAttribute("aria-sort", "ascending")
    );

    await userEvent.click(canvas.getByRole("button", { name: "Name" }));
    await waitFor(() =>
      expect(api.getPage).toHaveBeenLastCalledWith(expect.stringContaining("sort=name&order=desc"))
    );
    await waitFor(() =>
      expect(canvas.getByRole("button", { name: "Name" }).closest("th")).toHaveAttribute("aria-sort", "descending")
    );

    // A header never resets the sort (the default is a choice in the Sort by and Order fields): a third click is ascending again.
    await userEvent.click(canvas.getByRole("button", { name: "Name" }));
    await waitFor(() =>
      expect(api.getPage).toHaveBeenLastCalledWith(expect.stringContaining("sort=name&order=asc"))
    );
    await waitFor(() =>
      expect(canvas.getByRole("button", { name: "Name" }).closest("th")).toHaveAttribute("aria-sort", "ascending")
    );
  },
};

/** Target and level and Component and category order the whole list on the server, like every other header. */
export const TargetAndComponentHeadersSortOnTheServer: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    for (const [header, key] of [["Target · level", "target"], ["Component · category", "placement"]] as const) {
      await userEvent.click(canvas.getByRole("button", { name: header }));
      await waitFor(() => expect(api.getPage).toHaveBeenLastCalledWith(expect.stringContaining(`sort=${key}&order=asc`)));
    }
  },
};

/**
 * Sort by and Order in the filter panel: the list opens in component and
 * category order (no direction, no `sort` sent); Created, Descending puts the
 * newest requirement first, sent to the server, and the column headers follow
 * the same state.
 */
export const SortFieldPutsTheNewestRequirementFirst: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    const sortBy = canvas.getByRole("combobox", { name: "Sort by" });
    const order = canvas.getByRole("combobox", { name: "Order" });
    await expect(sortBy).toHaveValue("component");
    await expect(order).toBeDisabled();
    await expect(api.getPage).toHaveBeenLastCalledWith(expect.not.stringContaining("sort="));
    await userEvent.selectOptions(sortBy, "created");
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Order" }), "desc");
    await waitFor(() => expect(api.getPage).toHaveBeenLastCalledWith(expect.stringContaining("sort=created&order=desc")));
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Sort by" }), "component");
    await waitFor(() => expect(api.getPage).toHaveBeenLastCalledWith(expect.not.stringContaining("sort=")));
    await expect(canvas.getByRole("combobox", { name: "Order" })).toBeDisabled();
  },
};

export const FilterByStatusBadge: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    const [draftBadge] = canvas.getAllByText("Draft");
    await userEvent.click(draftBadge);
    const statusSelect = canvas.getByLabelText("Status");
    await expect(statusSelect).toHaveValue("draft");
  },
};

/** The component filter and the target version range are what narrow the list (and so its Export and Download
 * report): choosing a component from the shared tree filter sends `component_id` and the two range ends are sent as
 * `target_stage_from_id` and `target_stage_to_id`; clearing an end drops its parameter. */
export const ComponentAndTargetVersionRangeFiltersAreSent: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    const lastPath = () => {
      const calls = (api.getPage as unknown as { mock: { calls: unknown[][] } }).mock.calls;
      return String(calls[calls.length - 1][0]);
    };
    await userEvent.click(await canvas.findByRole("button", { name: "Component and category" }));
    await userEvent.click(await within(document.body).findByRole("checkbox", { name: "Reporting" }));
    await waitFor(() => expect(lastPath()).toContain("component_id=c2"));
    await userEvent.keyboard("{Escape}");
    await userEvent.selectOptions(canvas.getByLabelText("Target version from"), "s2");
    await waitFor(() => expect(lastPath()).toContain("target_stage_from_id=s2"));
    await expect(lastPath()).not.toContain("target_stage_to_id");
    await userEvent.selectOptions(canvas.getByLabelText("Target version to"), "s2");
    await waitFor(() => expect(lastPath()).toContain("target_stage_to_id=s2"));
    await userEvent.selectOptions(canvas.getByLabelText("Target version from"), "");
    await waitFor(() => expect(lastPath()).not.toContain("target_stage_from_id"));
    await expect(lastPath()).toContain("target_stage_to_id=s2");
  },
};

/** A project with a parent offers the scope filter; widening it adds the parent's requirement, labelled with its
 * project, qualified by its code and read-only here (no bulk checkbox, no drag handle), and sends `project_scope`. */
export const WideningTheScopeAddsTheParentsRequirements: Story = {
  beforeEach: () => mockRequirementsListApis("manager", { withParent: true }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await expect(canvas.queryByText("Single sign-on")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: "Show records from" }), "parents");
    const row = (await canvas.findByRole("link", { name: "Single sign-on" })).closest("tr")!;
    await expect(within(row).getByText("From Platform")).toBeInTheDocument();
    await expect(within(row).getByText("PLAT-PLAT-001")).toBeInTheDocument();
    await expect(within(row).queryByRole("checkbox")).not.toBeInTheDocument();
    await expect(within(row).queryByRole("button", { name: /^Move / })).not.toBeInTheDocument();
    await waitFor(() => {
      const paths = (api.getPage as unknown as { mock: { calls: unknown[][] } }).mock.calls.map((c) => String(c[0]));
      expect(paths.some((p) => p.includes("project_scope=parents"))).toBe(true);
    });
  },
};

/** The tag filter lists the project's tags and sends the chosen ones, with the match mode, in the list read. */
export const FilterByTagSendsTheTagParameters: Story = {
  beforeEach: () => mockRequirementsListApis("manager", { withTags: true }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(await canvas.findByRole("button", { name: "Tags" }));
    await userEvent.click(await within(document.body).findByRole("checkbox", { name: "Safety" }));
    await waitFor(() => {
      const paths = (api.getPage as unknown as { mock: { calls: unknown[][] } }).mock.calls.map((c) => String(c[0]));
      expect(paths.some((p) => p.includes("tag=Safety") && p.includes("tag_mode=any"))).toBe(true);
    });
  },
};

/** "Tag selected" in the bulk toolbar opens the dialog that adds and removes tags on the selected rows. */
export const BulkTagSelectedOpensTheTagDialog: Story = {
  beforeEach: () => mockRequirementsListApis("manager", { withTags: true }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await userEvent.click(canvas.getByLabelText("Select AUTH-LOG-001 Reset password"));
    await userEvent.click(canvas.getByRole("button", { name: "Tag selected" }));
    await expect(await within(document.body).findByRole("dialog", { name: "Tag 1 selected requirement" })).toBeInTheDocument();
  },
};

/** Filter select options render the existing `REQUIREMENT_STATUS_LABEL` map
 *, not the raw
 * backend enum string — "Under review", not "under_review". */
export const StatusFilterOptionsUseLabelMap: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    const statusSelect = canvas.getByLabelText("Status") as HTMLSelectElement;
    const optionLabels = Array.from(statusSelect.options).map((o) => o.textContent);
    await expect(optionLabels).toContain("Under review");
    await expect(optionLabels).not.toContain("under_review");
  },
};

/** The "Include ended" checkbox makes a withdrawn requirement reachable;
 * the default list excludes them. */
export const IncludeEndedFilterShowsWithdrawnRequirement: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "getPage").mockImplementation(async (path: string) => {
      if (path.includes("include_archived=true")) {
        return {
          items: [
            buildRequirement({ id: "r1", unique_code: "AUTH-LOG-001", name: "Reset password", component_id: "c1", category_id: "cat1", target_stage_id: "s1" }),
            buildRequirement({ id: "r3", unique_code: "AUTH-LOG-003", name: "Retired requirement", component_id: "c1", category_id: "cat1", target_stage_id: "s1", status: "withdrawn" }),
          ],
          total: 2,
        };
      }
      return {
        items: [buildRequirement({ id: "r1", unique_code: "AUTH-LOG-001", name: "Reset password", component_id: "c1", category_id: "cat1", target_stage_id: "s1" })],
        total: 1,
      };
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await expect(canvas.queryByText("Retired requirement")).not.toBeInTheDocument();

    await userEvent.click(canvas.getByLabelText("Include ended"));
    await waitFor(() => expect(canvas.getByText("Retired requirement")).toBeInTheDocument());
    await expect(canvas.getAllByText("Withdrawn", { selector: ".badge" }).length).toBeGreaterThan(0);
  },
};

/**
 * C-G-11: completion is an overlay marker, not a status value. A completed
 * requirement shows a "Completed" badge beside its "Approved" status badge,
 * and the "Completed" checkbox (the Status `<select>` has no such option)
 * narrows the list via `is_completed=true`.
 */
export const CompletedBadgeAndFilterCheckbox: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "getPage").mockImplementation(async (path: string) => {
      if (path.includes("is_completed=true")) {
        return {
          items: [
            buildRequirement({
              id: "r1", unique_code: "AUTH-LOG-001", name: "Reset password", component_id: "c1", category_id: "cat1",
              target_stage_id: "s1", status: "approved", is_completed: true,
              completed_at: "2026-02-01T09:00:00Z", completed_by: "user-1",
            }),
          ],
          total: 1,
        };
      }
      return {
        items: [
          buildRequirement({
            id: "r1", unique_code: "AUTH-LOG-001", name: "Reset password", component_id: "c1", category_id: "cat1",
            target_stage_id: "s1", status: "approved", is_completed: true,
            completed_at: "2026-02-01T09:00:00Z", completed_by: "user-1",
          }),
          buildRequirement({ id: "r2", unique_code: "RPT-EXP-002", name: "Nightly export", component_id: "c2", category_id: "cat2", target_stage_id: "s1", status: "approved" }),
        ],
        total: 2,
      };
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await expect(canvas.getByText("Completed", { selector: "span.badge" })).toBeInTheDocument();
    // The status filter select has no "Completed" option.
    const statusSelect = canvas.getByLabelText("Status") as HTMLSelectElement;
    const optionLabels = Array.from(statusSelect.options).map((o) => o.textContent);
    await expect(optionLabels).not.toContain("Completed");

    await userEvent.click(canvas.getByLabelText("Completed"));
    await waitFor(() => expect(canvas.queryByText("Nightly export")).not.toBeInTheDocument());
    await expect(canvas.getByText("Reset password")).toBeInTheDocument();
  },
};

export const EmptyState: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "getPage").mockResolvedValue({ items: [], total: 0 });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No requirements to show.")).toBeInTheDocument());
  },
};

/** No components/categories yet: a manager sees a quick-create form for
 * them inside the same `Modal` layer the "New requirement" form itself
 * uses — not an inline block on the page. */
export const NoComponentsManagerCanCreateInline: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager", { components: [], categories: [] });
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    const panel = within(document.body).getByRole("dialog", { name: "New requirement" });
    await waitFor(() => expect(within(panel).getByText("This project has no components or categories yet.")).toBeInTheDocument());
    await expect(within(panel).getByLabelText("Prefix")).toBeInTheDocument();
  },
};

/** The same empty state for a plain member instead links to Project Admin
 * rather than offering an inline create form — `canManageProject` gates it. */
export const NoComponentsMemberSeesLinkToAdmin: Story = {
  beforeEach: () => {
    mockRequirementsListApis("member", { components: [], categories: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    const panel = within(document.body).getByRole("dialog", { name: "New requirement" });
    await waitFor(() => expect(within(panel).getByRole("link", { name: "Add one in Project Admin before creating requirements." })).toBeInTheDocument());
    await expect(within(panel).queryByLabelText("Prefix")).not.toBeInTheDocument();
  },
};

/** The create form chooses the component and category as one pair from the tree: it starts on the first category, and
 * choosing a category of another component chooses that component with it. */
export const CreateFormChoosesTheComponentAndCategoryAsOnePair: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    const panel = within(document.body).getByRole("dialog", { name: "New requirement" });
    await waitFor(() => expect(within(panel).getByPlaceholderText("Name")).toBeInTheDocument());
    const place = within(panel).getByRole("button", { name: "Component and category" });
    await expect(place).toHaveTextContent("Authentication / Login");
    await userEvent.click(place);
    await userEvent.click(await within(document.body).findByRole("radio", { name: "Reporting / Export" }));
    await expect(place).toHaveTextContent("Reporting / Export");
  },
};

/** Creating shows a success toast rather than silently re-rendering the list. */
export const CreateRequirementShowsToast: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "post").mockResolvedValue(buildRequirement({ id: "r-new", unique_code: "AUTH-LOG-099", name: "Reset password via SMS" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    const panel = within(document.body).getByRole("dialog", { name: "New requirement" });
    await waitFor(() => expect(within(panel).getByPlaceholderText("Name")).toBeInTheDocument());
    await userEvent.type(within(panel).getByPlaceholderText("Name"), "Reset password via SMS");
    await userEvent.click(within(panel).getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/requirements`,
        expect.objectContaining({ name: "Reset password via SMS" })
      )
    );
    // The confirmation names the new record by its code and offers Open (hooks/useCreatedToast.ts).
    await expect(within(document.body).getByText("Requirement AUTH-LOG-099 created.")).toBeInTheDocument();
    await expect(within(document.body).getByRole("button", { name: "Open AUTH-LOG-099" })).toBeInTheDocument();
  },
};

/** The create form takes every field the edit form does: clarification, review date, reminder lead
 * time and (empty here) owner and reviewer all reach the create call. */
export const CreateRequirementSendsClarificationAndReviewFields: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "post").mockResolvedValue(buildRequirement({ id: "r-new", unique_code: "AUTH-LOG-099", name: "Reset password via SMS" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    const panel = within(document.body).getByRole("dialog", { name: "New requirement" });
    await waitFor(() => expect(within(panel).getByPlaceholderText("Name")).toBeInTheDocument());
    await userEvent.type(within(panel).getByPlaceholderText("Name"), "Reset password via SMS");
    await userEvent.type(within(panel).getByLabelText("Clarification"), "Applies to field staff");
    await userEvent.type(within(panel).getByLabelText(/Reminder lead time/), "14");
    await expect(within(panel).getByText("Owner")).toBeInTheDocument();
    await expect(within(panel).getByText("Assigned reviewer")).toBeInTheDocument();
    await userEvent.click(within(panel).getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/requirements`,
        expect.objectContaining({
          clarification: "Applies to field staff", review_lead_days: 14, review_date: null, owner: null, reviewer: null,
        })
      )
    );
  },
};

/** UX review: "Create & attach files" advances the same modal to a second step
 * (attach files) instead of closing — only possible afterwards, from the detail page, before. */
export const CreateRequirementAdvancesToAttachFilesStep: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "post").mockResolvedValue(buildRequirement({ id: "r-new", unique_code: "AUTH-LOG-099", name: "Reset password via SMS" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    const panel = within(document.body).getByRole("dialog", { name: "New requirement" });
    await userEvent.type(within(panel).getByPlaceholderText("Name"), "Reset password via SMS");
    await userEvent.click(within(panel).getByRole("button", { name: "Create & attach files" }));

    const step2 = within(document.body).getByRole("dialog", { name: "AUTH-LOG-099 — Attach files" });
    await waitFor(() => expect(within(step2).getByText("Attachments")).toBeInTheDocument());
    await expect(within(step2).queryByText("Traceability links")).not.toBeInTheDocument();
    await expect(within(step2).getByRole("button", { name: "Finish" })).toBeInTheDocument();
  },
};

/** Uploading a file works directly against the newly-created requirement's real id, reusing the
 * same endpoints `RequirementDetailPage` uses — and "Finish" closes the modal. */
export const CreateStepAttachFileThenFinish: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "post").mockResolvedValue(buildRequirement({ id: "r-new", unique_code: "AUTH-LOG-099", name: "Reset password via SMS" }));
    spyOn(api, "postFile").mockResolvedValue(buildFileAsset({ id: "f1", filename: "design-notes.pdf" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    const panel = within(document.body).getByRole("dialog", { name: "New requirement" });
    await userEvent.type(within(panel).getByPlaceholderText("Name"), "Reset password via SMS");
    await userEvent.click(within(panel).getByRole("button", { name: "Create & attach files" }));

    const step2 = within(within(document.body).getByRole("dialog", { name: "AUTH-LOG-099 — Attach files" }));
    await step2.findByRole("button", { name: "Finish" });
    await userEvent.click(step2.getByRole("button", { name: "Finish" }));
    await expect(within(document.body).queryByRole("dialog", { name: "AUTH-LOG-099 — Attach files" })).not.toBeInTheDocument();
  },
};

/** Records chosen in the form's "Link to" field are linked to the new requirement, in one call, right after it is created. */
export const CreateRequirementLinksTheChosenRecords: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager", {
      linkOptions: [buildOption({ other_types: [{ type: "requirement", label: "Requirement", can_create: false }] })],
      candidates: [buildCandidate({ type: "requirement", id: "r1", type_label: "Requirement", label: "AUTH-LOG-001 Reset password" })],
    });
    spyOn(api, "post").mockImplementation(async (path: string) => {
      if (path.endsWith("/links/bulk")) return { items: [] };
      return buildRequirement({ id: "r-new", unique_code: "AUTH-LOG-099", name: "Reset password via SMS" });
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    const panel = within(document.body).getByRole("dialog", { name: "New requirement" });
    await userEvent.type(within(panel).getByPlaceholderText("Name"), "Reset password via SMS");
    await userEvent.type(await within(panel).findByRole("combobox", { name: "Link to" }), "reset");
    await userEvent.click(await within(panel).findByRole("option", { name: /AUTH-LOG-001 Reset password/ }));
    await userEvent.click(within(panel).getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/artefacts/requirement/r-new/links/bulk`,
        { links: [{ link_type_id: "lt-related", direction: "outgoing", other_type: "requirement", other_id: "r1" }] },
      )
    );
  },
};

/** Name, Reasoning and Description have visible labels, not only placeholder
 * text; every field on the form is labelled. */
export const CreateFormFieldsAllHaveVisibleLabels: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    const panel = within(within(document.body).getByRole("dialog", { name: "New requirement" }));
    await waitFor(() => expect(panel.getByPlaceholderText("Name")).toBeInTheDocument());
    await expect(panel.getByLabelText("Name")).toBeInTheDocument();
    await expect(panel.getByLabelText("Reasoning")).toBeInTheDocument();
    await expect(panel.getByLabelText("Description")).toBeInTheDocument();
    // Asserted too so a regression in one direction does not read as a pass.
    await expect(panel.getByRole("button", { name: "Component and category" })).toBeInTheDocument();
    await expect(panel.getByLabelText("Target version")).toBeInTheDocument();
    await expect(panel.getByLabelText("Level")).toBeInTheDocument();
  },
};

/** Reasoning and Description are `AutoGrowTextarea`s: content past two lines
 * grows the field instead of scrolling inside it (the height cap is covered in
 * `AutoGrowTextarea.stories.tsx`). */
export const ReasoningFieldGrowsWithContent: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    const panel = within(within(document.body).getByRole("dialog", { name: "New requirement" }));
    const reasoning = (await panel.findByPlaceholderText("Reasoning")) as HTMLTextAreaElement;
    const initialHeight = reasoning.clientHeight;
    await userEvent.type(reasoning, "Line one{enter}Line two{enter}Line three{enter}Line four");
    await expect(reasoning.clientHeight).toBeGreaterThan(initialHeight);
  },
};

const handleOf = (canvasElement: HTMLElement, name: string) => within(canvasElement).findByRole("button", { name: `Move ${name}` });

/** In the list a requirement is dragged to its place among those of its component and category; the tiles offer the same
 * moves from the handle's menu. */
export const ARequirementMovesFromItsHandle: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager", { oneOrder: true });
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await chooseMove(canvasElement, "Reset password", "Move down");
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith(`/api/v1/projects/${PROJECT_ID}/requirements/r1/move`, { position: 2 }));
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    const first = (await handleOf(canvasElement, "Reset password")).closest("tr")!.getBoundingClientRect();
    await dragGripTo(await handleOf(canvasElement, "Nightly export"), first.left + 20, first.top + 2);
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith(`/api/v1/projects/${PROJECT_ID}/requirements/r2/move`, { position: 1 }));
  },
};

/** Requirements of different components have no order between them, so neither draws a handle. */
export const ARequirementAloneInItsCategoryHasNoHandle: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByText("Reset password");
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await canvas.findByRole("link", { name: "Reset password" });
    await expect(canvas.queryByRole("button", { name: /^Move / })).not.toBeInTheDocument();
  },
};

/** A sorted list is not in the order a move changes, so the handles say how to return to it. */
export const TheHandlesAreUnavailableWhileSorted: Story = {
  beforeEach: () => mockRequirementsListApis("manager", { oneOrder: true }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "List view" }));
    await handleOf(canvasElement, "Reset password");
    await userEvent.click(canvas.getByRole("button", { name: "Name" }));
    const handle = await handleOf(canvasElement, "Reset password: Sort by component and category to change the order.");
    await expect(handle).toHaveAttribute("aria-disabled", "true");
  },
};

/** A narrowed list hides some of the places a requirement could take. */
export const TheHandlesAreUnavailableWhileFiltered: Story = {
  beforeEach: () => mockRequirementsListApis("manager", { oneOrder: true }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await handleOf(canvasElement, "Reset password");
    await userEvent.type(canvas.getByRole("textbox", { name: /^Search/ }), "e");
    await expect(await handleOf(canvasElement, "Reset password: Clear the search and filters to change the order.")).toHaveAttribute("aria-disabled", "true");
  },
};

/** The order is fixed once the current stage leaves an open status. */
export const TheHandlesAreUnavailableOutsideAnOpenStage: Story = {
  beforeEach: () => mockRequirementsListApis("manager", { oneOrder: true, stages: stages.map((s) => ({ ...s, phase_kind: "review" })) }),
  play: async ({ canvasElement }) => {
    const handle = await within(canvasElement).findByRole("button", { name: /^Move Reset password: The order can be changed only while the current .* is in an open status\.$/ });
    await expect(handle).toHaveAttribute("aria-disabled", "true");
  },
};

/** A failed reorder shows an error toast rather than an unhandled rejection
 * with no visible feedback. */
export const MoveFailureShowsToast: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager", { oneOrder: true });
    spyOn(api, "post").mockRejectedValue(new Error("Something went wrong."));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await chooseMove(canvasElement, "Reset password", "Move down");
    await waitFor(() => expect(within(document.body).getByText("Something went wrong.")).toBeInTheDocument());
  },
};

/** Style guide "Pattern: bulk operations on a list". Checking a row checkbox
 * in list view shows the toolbar ("N selected", "Clear selection" and the two
 * bulk actions) above the table; unchecking every row hides it. */
export const BulkSelectShowsToolbar: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));

    await expect(canvas.queryByText("2 selected")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByLabelText("Select AUTH-LOG-001 Reset password"));
    await expect(canvas.getByText("1 selected")).toBeInTheDocument();
    await userEvent.click(canvas.getByLabelText("Select RPT-EXP-002 Nightly export"));
    await expect(canvas.getByText("2 selected")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "End selected" })).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Move to stage" })).toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: "Clear selection" }));
    await expect(canvas.queryByText("2 selected")).not.toBeInTheDocument();
  },
};

/** The header checkbox selects/deselects every currently-loaded row. */
export const SelectAllHeaderCheckbox: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));

    await userEvent.click(canvas.getByLabelText("Select all"));
    await expect(canvas.getByText("2 selected")).toBeInTheDocument();
    await userEvent.click(canvas.getByLabelText("Select all"));
    await expect(canvas.queryByText(/selected/)).not.toBeInTheDocument();
  },
};

/** A plain member (no manager/admin role) sees no checkbox column or
 * toolbar at all — bulk archive/move both require the same role the
 * single-row Archive button already requires on `RequirementDetailPage`. */
export const MemberSeesNoBulkControls: Story = {
  beforeEach: () => mockRequirementsListApis("member"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await expect(canvas.queryByLabelText("Select all")).not.toBeInTheDocument();
    await expect(canvas.queryByLabelText(/^Select AUTH-LOG-001/)).not.toBeInTheDocument();
  },
};

/** Archiving selected rows uses the same Tier-1 `ConfirmDialog` as the
 * single-row archive (pluralised, with the count), then a `Toast` reports
 * "N updated", the selection clears and the list refreshes. */
export const BulkArchiveConfirmAndToast: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await userEvent.click(canvas.getByLabelText("Select all"));
    await userEvent.click(canvas.getByRole("button", { name: "End selected" }));

    const dialog = within(within(document.body).getByRole("dialog", { name: "End 2 requirements?" }));
    await expect(dialog.getByText(/They leave the default list, and their history and links are kept\./)).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "End selected" }));

    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(`/api/v1/projects/${PROJECT_ID}/requirements/r1`));
    await expect(api.delete).toHaveBeenCalledWith(`/api/v1/projects/${PROJECT_ID}/requirements/r2`);
    await expect(within(document.body).getByText("2 updated")).toBeInTheDocument();
  },
};

/** Moving selected rows to a stage: "Move to stage" opens a `Popover` with
 * the create form's stage source, then a `ConfirmDialog` names the count and
 * destination before anything happens. */
export const BulkMoveToStageConfirmAndToast: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "put").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await userEvent.click(canvas.getByLabelText("Select all"));
    await userEvent.click(canvas.getByRole("button", { name: "Move to stage" }));

    const popover = within(within(document.body).getByRole("dialog", { name: "Move to stage" }));
    await userEvent.selectOptions(popover.getByLabelText("Target version"), "s2");
    await userEvent.click(popover.getByRole("button", { name: "Move" }));

    const dialog = within(within(document.body).getByRole("dialog", { name: 'Move 2 requirements to "Test"?' }));
    await expect(dialog.getByText("Their target stage changes immediately.")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Move" }));

    await waitFor(() =>
      expect(api.put).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/requirements/r1`,
        expect.objectContaining({ target_stage_id: "s2" })
      )
    );
    await expect(api.put).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/requirements/r2`,
      expect.objectContaining({ target_stage_id: "s2" })
    );
    await expect(within(document.body).getByText("2 updated")).toBeInTheDocument();
  },
};

/** One failure among several selected rows doesn't silently drop it — the
 * summary toast switches to the "N updated, M failed" shape, modelled on
 * `CsvImportWizard`'s own "N created, M error(s)" wording. */
export const BulkArchivePartialFailureShowsToast: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "delete").mockImplementation(async (path: string) => {
      if (path.endsWith("/r2")) throw new Error("Cannot archive a locked requirement.");
      return undefined;
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await userEvent.click(canvas.getByLabelText("Select all"));
    await userEvent.click(canvas.getByRole("button", { name: "End selected" }));

    const dialog = within(within(document.body).getByRole("dialog", { name: "End 2 requirements?" }));
    await userEvent.click(dialog.getByRole("button", { name: "End selected" }));

    await waitFor(() => expect(within(document.body).getByText("1 updated, 1 failed")).toBeInTheDocument());
  },
};

export const LightTheme: Story = { ...TilesView, globals: { theme: "light" } };
export const DarkTheme: Story = { ...TilesView, globals: { theme: "dark" } };

/** A requirement shows the phase that governs it beside its target version, and the Phase filter sends the phase name. */
export const ShowsAndFiltersByGoverningPhase: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const select = await canvas.findByRole("combobox", { name: "Stage status" });
    await expect(within(select).getByRole("option", { name: "Review" })).toBeInTheDocument();
    await userEvent.selectOptions(select, "Review");
    await waitFor(() => expect(api.getPage).toHaveBeenCalledWith(expect.stringContaining("phase=Review")));
  },
};

/** The Type filter lists the project's types by name and sends the chosen name; the column shows each row's type. */
export const FiltersAndShowsTheRequirementType: Story = {
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const select = await canvas.findByRole("combobox", { name: "Type" });
    await expect(within(select).getByRole("option", { name: "Business Requirement" })).toBeInTheDocument();
    await expect(within(select).getByRole("option", { name: "All types" })).toBeInTheDocument();
    await userEvent.selectOptions(select, "Business Requirement");
    await waitFor(() => expect(api.getPage).toHaveBeenCalledWith(expect.stringContaining("type=Business+Requirement")));
  },
};

/** A new requirement can be given a type; the create request carries the chosen entry's id. */
export const CreateRequirementSendsTheChosenType: Story = {
  beforeEach: () => {
    mockRequirementsListApis("manager");
    spyOn(api, "post").mockResolvedValue(buildRequirement({ id: "r-new", unique_code: "AUTH-LOG-099", name: "Typed" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "New requirement" }));
    const panel = within(document.body).getByRole("dialog", { name: "New requirement" });
    await waitFor(() => expect(within(panel).getByPlaceholderText("Name")).toBeInTheDocument());
    await userEvent.type(within(panel).getByPlaceholderText("Name"), "Typed");
    await userEvent.selectOptions(within(panel).getByRole("combobox", { name: "Type" }), "Stakeholder Requirement");
    await userEvent.click(within(panel).getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/requirements`, expect.objectContaining({ type_id: "requirement-type-2" }),
      )
    );
  },
};

/** On a desktop window the Name column keeps its floor width, so a long name is read over a few lines. */
export const LongNameStaysReadable: Story = {
  decorators: [(Story) => <div style={{ width: DESKTOP_CONTENT_WIDTH }}><Story /></div>],
  beforeEach: () => mockRequirementsListApis("manager"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Reset password")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await expectNameReadable(await within(canvasElement).findByRole("table"), "Name");
  },
};
