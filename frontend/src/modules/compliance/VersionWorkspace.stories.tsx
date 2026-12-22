import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildRecordColumns } from "../../testing/recordTablesFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { VersionWorkspace } from "./VersionWorkspace";
import type { ComplianceActionType, ComplianceStandard, ComplianceStandardVersion, StandardVersionDiff } from "./types";
import { openListMenu, chooseExport } from "../../testing/listActionsMenu";

const ORG_ID = "org-1";
const ACTION_TYPES: ComplianceActionType[] = [{ id: "at-1", organization_id: ORG_ID, name: "Review", sort_order: 0 }];

const STANDARD: ComplianceStandard = {
  id: "std-1", organization_id: ORG_ID, reference: "ISO-27001", name: "ISO 27001",
  description: "Information security management.", issuing_organisation: "ISO", owner: { type: "user", id: "user-1", label: "Demo User", member_count: null, exists: true },
  creator_id: "user-1", is_withdrawn: false, withdrawn_at: null, withdrawn_by: null, applicability_default: "opt_in",
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};

function version(overrides: Partial<ComplianceStandardVersion> = {}): ComplianceStandardVersion {
  return {
    id: "ver-1", standard_id: "std-1", version_number: 1, version_label: "v1.0", status: "draft",
    effective_date: null, change_note: "", summary: "", created_by: "user-1", published_at: null, published_by: null,
    retired_at: null, retired_by: null, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

const EMPTY_DIFF: StandardVersionDiff = {
  old_version_id: "ver-1", new_version_id: "ver-2",
  added: [], removed: [], modified: [], replaced: [], re_mapped: [],
};

/**
 * `VersionWorkspace` renders `RequirementTree` under its status, publish and retire header and opens `VersionDiffModal` on
 * "Compare versions"; those components are covered by `RequirementTree.stories.tsx` and `VersionDiffModal.stories.tsx`, so their
 * `requirements` and `diff` fetches resolve empty here. These stories exercise the status-driven publish, retire and
 * immutability-note logic and the "Compare versions" entry point.
 */
function mockWorkspaceApis() {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/records/compliance_requirement/columns")) {
      return buildRecordColumns({ label: "Standard requirements", importable: false, can_import: false, not_importable_reason: "Import the standard instead." });
    }
    if (path.includes("/requirements") && !path.includes("required-actions")) return [];
    if (path.includes("/required-actions")) return [];
    if (path.includes("/diff/")) return EMPTY_DIFF;
    throw new Error(`unmocked GET: ${path}`);
  });
  spyOn(api, "post").mockImplementation(async (path: string) => {
    if (path.endsWith("/publish")) return version({ status: "active" });
    if (path.endsWith("/retire")) return version({ status: "withdrawn" });
    throw new Error(`unmocked POST: ${path}`);
  });
  spyOn(api, "patch").mockImplementation(async (path: string, body?: unknown) => {
    if (/\/versions\/[^/]+$/.test(path)) {
      const payload = body as { summary: string };
      return version({ summary: payload.summary });
    }
    throw new Error(`unmocked PATCH: ${path}`);
  });
}

const meta: Meta<typeof VersionWorkspace> = {
  title: "Modules/Compliance/VersionWorkspace",
  component: VersionWorkspace,
  args: { orgId: ORG_ID, standard: STANDARD, actionTypes: ACTION_TYPES, onBack: fn(), onVersionChanged: fn() },
  decorators: [withToast(), withStatefulAuth(buildUser({ id: "user-1" }))],
};
export default meta;

type Story = StoryObj<typeof VersionWorkspace>;

export const DraftVersionOffersPublishAndWithdraw: Story = {
  args: { version: version(), versions: [version()] },
  beforeEach: () => mockWorkspaceApis(),
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("ISO-27001 — v1.0")).toBeInTheDocument();
    await expect(canvas.getByText("Draft")).toBeInTheDocument();
    await expect(canvas.queryByText(/its requirements and required actions are immutable/)).not.toBeInTheDocument();

    // The title row holds one primary button and one actions menu; Withdraw is a row of the menu, not a button.
    const titleRow = canvasElement.querySelector<HTMLElement>(".page-title")!;
    await expect(within(titleRow).getAllByRole("button").map((b) => b.getAttribute("aria-label") ?? b.textContent)).toEqual(["Publish", "List actions"]);
    await expect(canvas.queryByRole("button", { name: "Withdraw" })).not.toBeInTheDocument();
    await expect((await openListMenu(canvas)).getByRole("menuitem", { name: "Withdraw" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(canvas.getByRole("button", { name: "Publish" }));

    const body = within(document.body);
    await expect(body.getByRole("dialog", { name: "Publish this version?" })).toBeInTheDocument();
    await userEvent.click(within(body.getByRole("dialog")).getByRole("button", { name: "Publish" }));

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/orgs/${ORG_ID}/modules/compliance/standards/std-1/versions/ver-1/publish`
    ));
    await waitFor(() => expect(args.onVersionChanged).toHaveBeenCalledOnce());
  },
};

export const PublishedVersionShowsImmutableNoteAndWithdrawOnly: Story = {
  args: { version: version({ status: "active" }), versions: [version({ status: "active" })] },
  beforeEach: () => mockWorkspaceApis(),
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: "Publish" })).not.toBeInTheDocument();
    await expect(canvas.getByText(/This version is active — its requirements and required actions are immutable/)).toBeInTheDocument();

    await userEvent.click((await openListMenu(canvas)).getByRole("menuitem", { name: "Withdraw" }));
    const body = within(document.body);
    await userEvent.click(within(body.getByRole("dialog")).getByRole("button", { name: "Withdraw" }));

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/orgs/${ORG_ID}/modules/compliance/standards/std-1/versions/ver-1/retire`
    ));
    await waitFor(() => expect(args.onVersionChanged).toHaveBeenCalledOnce());
  },
};

export const WithdrawnVersionOffersNeitherAction: Story = {
  args: { version: version({ status: "withdrawn" }), versions: [version({ status: "withdrawn" })] },
  beforeEach: () => mockWorkspaceApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: "Publish" })).not.toBeInTheDocument();
    await expect((await openListMenu(canvas)).queryByRole("menuitem", { name: "Withdraw" })).not.toBeInTheDocument();
    await expect(canvas.getByText(/This version is withdrawn/)).toBeInTheDocument();
  },
};

/** With no second version there is nothing to compare, so the menu has no such row (never a disabled one). */
export const CompareVersionsAbsentWithOnlyOneVersion: Story = {
  args: { version: version(), versions: [version()] },
  beforeEach: () => mockWorkspaceApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect((await openListMenu(canvas)).queryByRole("menuitem", { name: "Compare versions" })).not.toBeInTheDocument();
  },
};

export const CompareVersionsOpensDiffModal: Story = {
  args: {
    version: version(),
    versions: [version(), version({ id: "ver-2", version_label: "v1.1", version_number: 2 })],
  },
  beforeEach: () => mockWorkspaceApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click((await openListMenu(canvas)).getByRole("menuitem", { name: "Compare versions" }));

    // Proves the transition only — `VersionDiffModal`'s own diff-rendering
    // behaviour is `VersionDiffModal.stories.tsx`'s job.
    await expect(within(document.body).getByRole("dialog", { name: "Compare versions" })).toBeInTheDocument();
  },
};

// --- version quick-switch -----------------------------------------

/** With a sibling version to switch to, a chevron beside the version heading (`EntitySwitcher`) opens a popover linking to its
 * workspace URL; the sibling list is the component's `versions` prop, with no extra fetch. */
export const EntitySwitcherOffersSiblingVersion: Story = {
  decorators: [withRouter(`/standards/std-1/versions/ver-1`, "/standards/:standardId/versions/:versionId")],
  args: {
    version: version(),
    versions: [version(), version({ id: "ver-2", version_label: "v1.1", version_number: 2, status: "active" })],
  },
  beforeEach: () => mockWorkspaceApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const trigger = await canvas.findByRole("button", { name: "Switch version" });
    await userEvent.click(trigger);
    const dialog = within(document.body).getByRole("dialog", { name: "Switch version" });
    await expect(within(dialog).getByRole("link", { name: "v1.1" })).toHaveAttribute("href", "/standards/std-1/versions/ver-2");
    await expect(within(dialog).queryByRole("link", { name: "v1.0" })).not.toBeInTheDocument();
  },
};

/** A version with no siblings renders no chevron at all — `EntitySwitcher`'s
 * own "nothing to switch to" behaviour. */
export const NoSiblingVersionHidesSwitcher: Story = {
  args: { version: version(), versions: [version()] },
  beforeEach: () => mockWorkspaceApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("ISO-27001 — v1.0")).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Switch version" })).not.toBeInTheDocument();
  },
};

// --- always-editable version summary ------------------------------

export const EditSummaryOnWithdrawnVersion: Story = {
  args: { version: version({ status: "withdrawn" }), versions: [version({ status: "withdrawn" })] },
  beforeEach: () => mockWorkspaceApis(),
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const saveButton = canvas.getByRole("button", { name: "Save summary" });
    // Editable — and its own Save control — regardless of the version being
    // retired, unlike everything else in this view.
    await expect(saveButton).toBeDisabled();

    const summaryField = canvas.getByPlaceholderText(/This version's current standing/);
    await userEvent.type(summaryField, "Deprecated — superseded by v2.0.");
    await expect(saveButton).toBeEnabled();
    await userEvent.click(saveButton);

    await waitFor(() => expect(api.patch).toHaveBeenCalledWith(
      `/api/v1/orgs/${ORG_ID}/modules/compliance/standards/std-1/versions/ver-1`,
      { summary: "Deprecated — superseded by v2.0." }
    ));
    await waitFor(() => expect(args.onVersionChanged).toHaveBeenCalledOnce());
  },
};

/** The version's requirements export from the organisation tier, narrowed to this standard and version; no import is offered. */
export const RequirementsExportForThisVersion: Story = {
  args: { version: version({ status: "active" }), versions: [version({ status: "active" })] },
  beforeEach: () => {
    mockWorkspaceApis();
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["code\n"], { type: "text/csv" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await chooseExport(canvas, "CSV", "Requirements");
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith(
      `/api/v1/orgs/${ORG_ID}/records/compliance_requirement/export?standard=std-1&version=ver-1`
    ));
    const menu = await openListMenu(canvas);
    await expect(menu.queryByRole("menuitem", { name: "Import from CSV" })).not.toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...DraftVersionOffersPublishAndWithdraw };
export const DarkTheme: Story = { ...DraftVersionOffersPublishAndWithdraw, globals: { theme: "dark" } };
