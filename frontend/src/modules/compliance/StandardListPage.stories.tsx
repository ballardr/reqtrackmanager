import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import type { Organization } from "../../api/types";
import { expectHeaderSorts } from "../../testing/sortHelpers";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { StandardListPage } from "./StandardListPage";
import type { ComplianceStandard } from "./types";

function org(overrides: Partial<Organization> = {}): Organization {
  return {
    id: "org-1", name: "Acme Corp", created_at: "2026-01-01T00:00:00Z", logo_file_id: null,
    default_template_project_id: null, login_background_file_id: null, slug: "acme", is_active: true,
    disabled_at: null, accent_color_hex: null, logo_band_color_hex: null, logo_band_text_color_hex: null, footer_position: null, report_accent_color_hex: null, report_include_logo: true, header_title: null,
    email_footer_company_name: null, email_footer_website: null, email_footer_address: null,
  code: "ACME", project_code_policy: { kind: "alphanumeric", min_length: 2, max_length: 6, assignment: "auto", locked: false }, enforce_code_everywhere: false,
  force_require_change_request_for_approved_links: false,
  allow_ai_approvals: false,
    ...overrides,
  };
}

function standard(overrides: Partial<ComplianceStandard> = {}): ComplianceStandard {
  return {
    id: "std-1", organization_id: "org-1", reference: "ISO-27001", name: "ISO 27001",
    description: "", issuing_organisation: "ISO", owner: { type: "user", id: "user-1", label: "Demo User", member_count: null, exists: true }, creator_id: "user-1",
    is_withdrawn: false, withdrawn_at: null, withdrawn_by: null, applicability_default: "opt_in",
    created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", ...overrides,
  };
}

/**
 * `StandardListPage` is the cross-organisation `/standards` tab, modelled on `ProjectListPage.tsx`. No cross-organisation listing
 * endpoint exists, so the page fans out `listStandards` per organisation (`GET /orgs?mine=true`), mocked per organisation id.
 */
function mockStandardListApis(
  orgs: Organization[], standardsByOrg: Record<string, ComplianceStandard[]>, statusOrganizationIds: string[] = [],
) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === "/api/v1/compliance/nav-visibility") return { visible: true, status_organization_ids: statusOrganizationIds };
    if (path === "/api/v1/orgs?mine=true") return orgs;
    const match = /\/api\/v1\/orgs\/([^/]+)\/modules\/compliance\/standards/.exec(path);
    if (match) return standardsByOrg[match[1]] ?? [];
    throw new Error(`unmocked GET: ${path}`);
  });
  spyOn(api, "post").mockImplementation(async (path: string, body?: unknown) => {
    const match = /\/api\/v1\/orgs\/([^/]+)\/modules\/compliance\/standards$/.exec(path);
    if (match) {
      const payload = body as { reference: string; name: string };
      return standard({ id: "std-new", organization_id: match[1], reference: payload.reference, name: payload.name });
    }
    throw new Error(`unmocked POST: ${path}`);
  });
  spyOn(api, "postFile").mockImplementation(async (path: string) => {
    const match = /\/api\/v1\/orgs\/([^/]+)\/modules\/compliance\/standards\/import$/.exec(path);
    if (match) {
      return {
        standard: standard({ id: "std-imported", organization_id: match[1], reference: "SOC2", name: "SOC 2 Type II" }),
        skipped: false, warnings: [],
      };
    }
    throw new Error(`unmocked postFile: ${path}`);
  });
}

const meta: Meta<typeof StandardListPage> = {
  title: "Modules/Compliance/StandardListPage",
  component: StandardListPage,
  // `withStatefulAuth`, not the plain no-op `withAuth`: the
  // `ViewToggle` reads/writes `useUiPreference`, so switching tiles/list
  // needs a real `setUiPreference` for the UI to actually change.
  decorators: [withToast(), withStatefulAuth(buildUser({ is_server_admin: false })), withRouter("/standards")],
};
export default meta;

type Story = StoryObj<typeof StandardListPage>;

export const SingleOrgList: Story = {
  beforeEach: () => mockStandardListApis([org()], { "org-1": [standard()] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("ISO 27001")).toBeInTheDocument());
    // Only one organisation: no organisation on the card and no Organisation filter, but a "Compliance settings" row
    // of the actions menu for it is still offered.
    await expect(canvas.queryByText("Acme Corp")).not.toBeInTheDocument();
    await expect(canvas.queryByLabelText("Organisation")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "List actions" }));
    await expect(within(document.body).getByRole("menuitem", { name: "Compliance settings" })).toBeInTheDocument();
  },
};

/** Every organisation shows until the Organisation filter narrows them; each standard states its organisation. */
export const MultiOrgShowsEveryOrganisationAndFiltersByOne: Story = {
  beforeEach: () =>
    mockStandardListApis(
      [org(), org({ id: "org-2", name: "Beta Industries" }), org({ id: "org-3", name: "No Compliance Org" })],
      {
        "org-1": [standard()],
        "org-2": [standard({ id: "std-2", organization_id: "org-2", reference: "SOC2", name: "SOC 2 Type II" })],
        // org-3 has no entry at all — `listStandards` 404s there (module
        // disabled), and it's dropped from the results silently.
      }
    ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("ISO 27001")).toBeInTheDocument());
    await expect(canvas.getByText("SOC 2 Type II")).toBeInTheDocument();
    const cards = Array.from(canvasElement.querySelectorAll<HTMLElement>(".tile-card"));
    await expect(cards.find((c) => c.textContent?.includes("ISO 27001"))).toHaveTextContent("Acme Corp");
    await expect(cards.find((c) => c.textContent?.includes("SOC 2 Type II"))).toHaveTextContent("Beta Industries");

    const filter = canvas.getByLabelText("Organisation");
    await expect(filter).toHaveValue("");
    await expect(within(filter).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "All organisations", "Acme Corp", "Beta Industries", "No Compliance Org",
    ]);
    await userEvent.selectOptions(filter, "org-2");
    await waitFor(() => expect(canvas.queryByText("ISO 27001")).not.toBeInTheDocument());
    await expect(canvas.getByText("SOC 2 Type II")).toBeInTheDocument();

    // Compliance settings: one row per organisation, grouped.
    await userEvent.click(canvas.getByRole("button", { name: "List actions" }));
    // The first group of a menu starts open.
    await expect(within(document.body).getByRole("menuitem", { name: "Compliance settings" })).toHaveAttribute("aria-expanded", "true");
    await expect(within(document.body).getByRole("menuitem", { name: "Beta Industries" })).toBeInTheDocument();
    await expect(within(document.body).getByRole("menuitem", { name: "Acme Corp" })).toBeInTheDocument();
  },
};

export const CreateStandardWithOrgPicker: Story = {
  beforeEach: () => mockStandardListApis([org(), org({ id: "org-2", name: "Beta Industries" })], { "org-1": [], "org-2": [] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No compliance standards yet.")).toBeInTheDocument());

    await userEvent.click(canvas.getByRole("button", { name: "New standard" }));
    // The dialog's own picker, not the page's Organisation filter.
    const body = within(document.body.querySelector<HTMLElement>('[role="dialog"]') ?? document.body);
    await userEvent.selectOptions(body.getByLabelText("Organisation"), "org-2");
    await userEvent.type(body.getByLabelText("Standard reference"), "NIST-CSF");
    await userEvent.type(body.getByLabelText("Standard name"), "NIST Cybersecurity Framework");
    await userEvent.type(body.getByLabelText("Initial version label"), "1.0");
    await userEvent.click(body.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      "/api/v1/orgs/org-2/modules/compliance/standards",
      expect.objectContaining({ reference: "NIST-CSF", name: "NIST Cybersecurity Framework" })
    ));
  },
};

/** `ViewToggle` ("Pattern: view toggle" in `docs/ux-style-guide.md`) splits tiles and list as `ProjectListPage.tsx` does. It
 * defaults to tiles; switching to list shows the `DirectoryTable`. */
export const TogglesBetweenTilesAndListView: Story = {
  beforeEach: () =>
    mockStandardListApis(
      [org(), org({ id: "org-2", name: "Beta Industries" })],
      {
        "org-1": [standard()],
        "org-2": [standard({ id: "std-2", organization_id: "org-2", reference: "SOC2", name: "SOC 2 Type II" })],
      }
    ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("ISO 27001")).toBeInTheDocument());

    // Defaults to tiles: no table role, and the card's title is the link to the standard.
    await expect(canvas.queryByRole("table")).not.toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /ISO 27001/ })).toHaveAttribute("href", "/standards/std-1");

    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await expect(canvas.getByRole("table")).toBeInTheDocument();
    await expect(canvas.getByText("SOC 2 Type II")).toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: "Tile view" }));
    await expect(canvas.queryByRole("table")).not.toBeInTheDocument();
  },
};

/** The list view shows Organisation and Issuing organisation by default; the column chooser hides Issuing organisation and the reset shows it again. */
export const ColumnChooserHidesAnOptionalColumn: Story = {
  beforeEach: () => mockStandardListApis(
      [org(), org({ id: "org-2", name: "Beta Industries" })],
      { "org-1": [standard()], "org-2": [standard({ id: "std-2", organization_id: "org-2", reference: "SOC2", name: "SOC 2 Type II" })] },
    ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByText("ISO 27001");
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    const table = await canvas.findByRole("table", { name: "Compliance standards" });
    for (const name of ["Reference", "Name", "Organisation", "Issuing organisation", "Status"]) {
      await expect(within(table).getByRole("columnheader", { name })).toBeInTheDocument();
    }
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Issuing organisation" }));
    await expect(within(table).queryByRole("columnheader", { name: "Issuing organisation" })).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(within(table).getByRole("columnheader", { name: "Issuing organisation" })).toBeInTheDocument();
  },
};

/** Every column header orders the list: Reference (the default), Name, Organisation, Issuing organisation (none last) and Status. */
export const EveryColumnHeaderSortsTheList: Story = {
  beforeEach: () =>
    mockStandardListApis(
      [org(), org({ id: "org-2", name: "Beta Industries" }), org({ id: "org-3", name: "Cyan Labs" })],
      {
        "org-1": [standard({ id: "std-1", organization_id: "org-1", reference: "B-2", name: "Zebra", issuing_organisation: "ISO" })],
        "org-2": [standard({ id: "std-2", organization_id: "org-2", reference: "C-3", name: "Alpha", issuing_organisation: "IEC", is_withdrawn: true })],
        "org-3": [standard({ id: "std-3", organization_id: "org-3", reference: "A-1", name: "Mango", issuing_organisation: null })],
      },
    ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByText("Zebra");
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    const table = await canvas.findByRole("table", { name: "Compliance standards" });
    await expect(within(table).getByRole("columnheader", { name: "Reference" })).toHaveAttribute("aria-sort", "ascending");
    await expectHeaderSorts(table, "Name", ["Alpha", "Mango", "Zebra"]);
    await expectHeaderSorts(table, "Organisation", ["Acme Corp", "Beta Industries", "Cyan Labs"]);
    await expectHeaderSorts(table, "Issuing organisation", ["IEC", "ISO", "—"]);
    await expectHeaderSorts(table, "Status", ["Active", "Active", "Withdrawn"]);
    await expectHeaderSorts(table, "Reference", ["A-1", "B-2", "C-3"]);
  },
};

export const ImportStandardViaSplitButtonMenu: Story = {
  beforeEach: () => mockStandardListApis([org()], { "org-1": [] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No compliance standards yet.")).toBeInTheDocument());

    // The rarer "Import standard" path lives behind the split button's
    // chevron, not as a second, permanently-visible button next to
    // "New standard" (docs/ux-style-guide.md's "one door" pattern).
    await expect(canvas.queryByRole("button", { name: "Import standard" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "More options" }));
    const body = within(document.body);
    await userEvent.click(body.getByRole("menuitem", { name: "Import standard" }));

    const dialog = within(document.body);
    const file = new File([JSON.stringify({ format: "reqtrackmanager.compliance_standard.v1" })], "SOC2-export.json", {
      type: "application/json",
    });
    await userEvent.upload(dialog.getByLabelText("Standard export file") as HTMLInputElement, file);
    await userEvent.click(dialog.getByRole("button", { name: "Import" }));

    await waitFor(() => expect(api.postFile).toHaveBeenCalledWith(
      "/api/v1/orgs/org-1/modules/compliance/standards/import", file, undefined
    ));
  },
};

// The nav-visibility answer is cached per user id, so each of these stories signs in its own user.

/** A person who may read compliance status gets By standard and Outstanding beside the list. */
export const StatusTabsOfferedToACompliancePersonWhoReadsStatus: Story = {
  decorators: [withStatefulAuth(buildUser({ is_server_admin: false }))],
  beforeEach: () => mockStandardListApis([org()], { "org-1": [standard()] }, ["org-1"]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("tab", { name: "By standard" })).toBeInTheDocument());
    await expect(canvas.getByRole("tab", { name: "Standards" })).toHaveAttribute("aria-selected", "true");
    await expect(canvas.getByRole("tab", { name: "Outstanding" })).toBeInTheDocument();
  },
};

/** A person who can only read standards sees the list alone, with no tab strip. */
export const NoTabsForAPersonWhoOnlyReadsStandards: Story = {
  decorators: [withStatefulAuth(buildUser({ is_server_admin: false }))],
  beforeEach: () => mockStandardListApis([org()], { "org-1": [standard()] }, []),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("ISO 27001")).toBeInTheDocument());
    await expect(canvas.queryByRole("tab")).not.toBeInTheDocument();
  },
};
