import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { ActionTypeDefinition, OrgUser, RequirementAction } from "../api/types";
import { buildRecordColumns } from "../testing/recordTablesFixtures";
import { expectStressStable, STRESS_TEXT, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { buildActionType, buildRequirementAction, buildUser, withRouter, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { ProjectActionsPage } from "./ProjectActionsPage";
import { expectOneLine, expectTableOnPage } from "../testing/listTable";
import { expectTilesShowTheRows } from "../testing/tileView";
import { openListMenu, chooseExport } from "../testing/listActionsMenu";
import { asReader } from "../testing/recordAccessFixtures";
import { expectReaderList } from "../testing/readerView";

const PROJECT_ID = "project-1";

const actionTypes: ActionTypeDefinition[] = [
  buildActionType({ id: "at1", name: "Review" }),
  buildActionType({ id: "at2", name: "Test" }),
];
const orgUser: OrgUser = {
  user_id: "user-1", email: "alex@example.com", display_name: "Alex Morgan", is_active: true,
  is_archived: false, roles: ["member"], display_name_locked: false, last_login_at: null, is_2fa_enabled: false, module_roles: [], custom_roles: [],
};
const orgGroups = [
  { id: "group-2", name: "Test Group", member_user_ids: ["user-1"], member_org_group_ids: [], idp_synced_group_name: null, granted_org_role: null },
];
const actions: RequirementAction[] = [
  buildRequirementAction({ id: "act1", unique_code: "ACT-001", title: "Review password reset flow", action_type_id: "at1",
    assignee: { type: "org_group", id: "group-1", label: "QA Team", member_count: 3, exists: true },
  }),
  buildRequirementAction({ id: "act2", unique_code: "ACT-002", title: "Test 2FA enrolment", action_type_id: "at2", result_summary: { uses: 1, recorded: 1, passed: 1, failed: 0 }, assignee: null }),
];

function mockProjectActionsApis(rows: RequirementAction[] = actions) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/records/requirement_action/columns")) return buildRecordColumns({ label: "Actions" });
    if (path.includes("/action-types")) return actionTypes;
    if (path.includes("/actions")) return rows;
    if (path.endsWith(`/projects/${PROJECT_ID}`)) return { organization_id: "org-1" };
    if (path.endsWith("/orgs/org-1/groups")) return orgGroups as never;
    if (path.endsWith(`/projects/${PROJECT_ID}/groups`)) return [] as never;
    if (path.includes("/users")) return [orgUser];
    throw new Error(`unmocked path: ${path}`);
  });
}

const meta: Meta<typeof ProjectActionsPage> = {
  title: "Pages/ProjectActionsPage",
  component: ProjectActionsPage,
  decorators: [withStatefulAuth(buildUser()), withRouter(`/projects/${PROJECT_ID}/actions`, "/projects/:projectId/actions"), withToast()],
};
export default meta;

type Story = StoryObj<typeof ProjectActionsPage>;

export const ListWithFilters: Story = {
  beforeEach: () => mockProjectActionsApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Review password reset flow")).toBeInTheDocument());
    await expect(canvas.getByText("Test 2FA enrolment")).toBeInTheDocument();
    // The summary text is scoped to the results table.
    const table = within(canvas.getByRole("table"));
    await expect(table.getByText("0 of 1 recorded")).toBeInTheDocument();
    await expect(table.getByText("1 of 1 recorded")).toBeInTheDocument();
    // A group assignee shows its name, kind and member count rather than a person's name.
    await expect(table.getByText("QA Team")).toBeInTheDocument();
    await expect(table.getByText("Organisation group, 3 members")).toBeInTheDocument();
    await expectTableOnPage(canvasElement);
  },
};

/** In a narrow list with long titles, a type name and a due date each stay on one line. */
export const ATypeAndADateStayOnOneLine: Story = {
  beforeEach: () => {
    mockProjectActionsApis(actions.map((action) => ({ ...action, title: STRESS_TEXT.name })));
  },
  decorators: [(Story) => <div style={{ width: 760 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Actions" }));
    await expectOneLine(await table.findByText("Review", { exact: true }));
    for (const date of table.getAllByText("2026-04-01")) await expectOneLine(date);
  },
};

/** The rows as tiles, and back. */
export const RowsAsTiles: Story = {
  ...ListWithFilters,
  play: async ({ canvasElement }) => expectTilesShowTheRows(canvasElement, "Actions"),
};

/** The shared list actions: Export downloads the list with the page's filters, Import opens a file picker. */
export const ExportAndImportAreOnTheTitleRow: Story = {
  beforeEach: () => {
    mockProjectActionsApis();
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["code,title\n"], { type: "text/csv" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Review password reset flow")).toBeInTheDocument());
    await expect((await openListMenu(canvas)).getByRole("menuitem", { name: "Import from CSV" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await chooseExport(canvas, "CSV");
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith("/api/v1/projects/project-1/records/requirement_action/export?sort=unique_code&order=asc"));
  },
};

/** The results badge is a `FilterBadge` (style guide: a badge naming a filterable value); clicking it sets the Results filter. */
export const FilterByOutcomeBadge: Story = {
  beforeEach: () => mockProjectActionsApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Review password reset flow")).toBeInTheDocument());
    const table = within(canvas.getByRole("table"));
    await userEvent.click(table.getByText("0 of 1 recorded"));
    const outcomeSelect = canvas.getByLabelText("Results");
    await expect(outcomeSelect).toHaveValue("pending");
  },
};

/** A stale response must not overwrite a newer one: the initial load resolves after the "Include ended" reload and the archived row stays. */
export const StaleResponseIsIgnored: Story = {
  beforeEach: () => {
    const archived = buildRequirementAction({ id: "act3", unique_code: "ACT-003", title: "Withdrawn action", status: "withdrawn" });
    let releaseFirst: () => void = () => {};
    const firstLoad = new Promise<void>((resolve) => { releaseFirst = resolve; });
    let actionLoads = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.includes("/action-types")) return actionTypes;
      if (path.includes("/actions")) {
        actionLoads += 1;
        if (path.includes("include_archived=true")) {
          setTimeout(releaseFirst, 50); // the stale load lands afterwards
          return [...actions, archived];
        }
        if (actionLoads === 1) await firstLoad;
        return actions;
      }
      if (path.endsWith(`/projects/${PROJECT_ID}`)) return { organization_id: "org-1" };
      if (path.endsWith("/groups")) return [] as never;
      if (path.includes("/users")) return [orgUser];
      throw new Error(`unmocked path: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByLabelText("Include ended"));
    await waitFor(() => expect(canvas.getByText("Withdrawn action")).toBeInTheDocument());
    // Give the stale response time to land; the newer result must survive it.
    await new Promise((resolve) => setTimeout(resolve, 200));
    await expect(canvas.getByText("Withdrawn action")).toBeInTheDocument();
  },
};

/** A group can be the assignee of a new action; the form sends it as a typed principal. */
export const CreateAssignedToAGroup: Story = {
  beforeEach: () => {
    mockProjectActionsApis();
    spyOn(api, "post").mockResolvedValue({ id: "action-new", unique_code: "ACT-007" } as never);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Review password reset flow")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New action/ }));
    // The create form is a dialog, portalled to the document body.
    const dialog = within(await within(document.body).findByRole("dialog"));
    await userEvent.type(dialog.getByLabelText("Title"), "Verify audit log retention");
    await userEvent.type(dialog.getByRole("combobox", { name: "Assignee" }), "test");
    await userEvent.click(await dialog.findByText("Test Group"));
    await userEvent.click(dialog.getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/actions`,
        expect.objectContaining({ title: "Verify audit log retention", assignee: { type: "org_group", id: "group-2" } })
      )
    );
  },
};

export const CreateNewAction: Story = {
  beforeEach: () => {
    mockProjectActionsApis();
    spyOn(api, "post").mockResolvedValue({ id: "action-new", unique_code: "ACT-007" } as never);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Review password reset flow")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New action/ }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    await userEvent.type(dialog.getByLabelText("Title"), "Verify audit log retention");
    await userEvent.click(dialog.getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/actions`,
        expect.objectContaining({ title: "Verify audit log retention", action_type_id: "at1" })
      )
    );
    // Principle 7: every mutation ends with feedback.
    await expect(within(document.body).getByText("Action ACT-007 created.")).toBeInTheDocument();
    await expect(within(document.body).getByRole("button", { name: "Open ACT-007" })).toBeInTheDocument();
  },
};

/** The list is not paginated, so sorting is client-side over the loaded rows; one click on "Title" sorts ascending. */
export const SortedByTitleAscending: Story = {
  beforeEach: () => mockProjectActionsApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Review password reset flow")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Title" }));
    const rows = within(canvas.getByRole("table")).getAllByRole("row").slice(1);
    // "Review password reset flow" < "Test 2FA enrolment" alphabetically.
    await expect(within(rows[0]).getByText("Review password reset flow")).toBeInTheDocument();
    await expect(within(rows[1]).getByText("Test 2FA enrolment")).toBeInTheDocument();
    const th = canvas.getByRole("button", { name: "Title" }).closest("th");
    await expect(th).toHaveAttribute("aria-sort", "ascending");
  },
};

export const EmptyState: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.includes("/action-types")) return actionTypes;
      if (path.includes("/actions")) return [];
      if (path.endsWith(`/projects/${PROJECT_ID}`)) return { organization_id: "org-1" };
      if (path.endsWith("/groups")) return [] as never;
      if (path.includes("/users")) return [];
      throw new Error(`unmocked path: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No actions to show.")).toBeInTheDocument());
  },
};

export const LightTheme: Story = { ...ListWithFilters, globals: { theme: "light" } };
export const DarkTheme: Story = { ...ListWithFilters, globals: { theme: "dark" } };

/** Long titles, type names and assignees leave the table's shape unchanged. */
export const LongText: Story = {
  beforeEach: () => {
    let reads = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/records/requirement_action/columns")) return buildRecordColumns({ label: "Actions" });
      if (path.includes("/action-types")) return actionTypes.map((type) => ({ ...type }));
      if (path.split("?")[0].endsWith("/actions")) {
        const long = reads++ > 0;
        return actions.map((action) => ({
          ...action, title: stressText(long, action.title),
          assignee: action.assignee ? { ...action.assignee, label: stressText(long, action.assignee.label, "word") } : null,
        }));
      }
      if (path.endsWith(`/projects/${PROJECT_ID}`)) return { organization_id: "org-1" };
      if (path.endsWith("/users") || path.endsWith("/groups")) return [] as never;
      throw new Error(`unmocked path: ${path}`);
    });
  },
  render: () => <TextStress width={1100} render={() => <ProjectActionsPage />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table", { name: "Actions" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

/** A person who may not create records sees the list and is not offered a new one. */
export const AReaderIsNotOfferedANewRecord: Story = {
  beforeEach: () => {
    mockProjectActionsApis();
    asReader();
  },
  play: async ({ canvasElement }) => {
    await expectReaderList(canvasElement, actions[0].title, /^New/);
  },
};
