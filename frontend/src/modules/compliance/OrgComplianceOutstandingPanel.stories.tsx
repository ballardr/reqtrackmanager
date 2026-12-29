import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import type { Organization } from "../../api/types";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { OrgComplianceOutstandingPanel } from "./OrgComplianceOutstandingPanel";
import type {
  ComplianceRequirement,
  ComplianceStandardVersion,
  OrgExpiringEvidence,
  OrgNonCompliantRequirement,
  OrgPendingApproval,
  OrgReviewDue,
  OutstandingRequiredAction,
} from "./types";

const ORG_ID = "org-1";
const ORG = { id: ORG_ID, name: "Acme" } as Organization;
const OTHER_ORG = { id: "org-2", name: "Globex" } as Organization;

function mockApis(overrides: {
  nonCompliant?: OrgNonCompliantRequirement[];
  pending?: OrgPendingApproval[];
  outstandingActions?: OutstandingRequiredAction[];
  expiringEvidence?: OrgExpiringEvidence[];
  reviewsDue?: OrgReviewDue[];
  versions?: ComplianceStandardVersion[];
  requirementsByVersion?: Record<string, ComplianceRequirement[]>;
} = {}) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/non-compliant-requirements")) return overrides.nonCompliant ?? [];
    if (path.endsWith("/pending-approvals")) return overrides.pending ?? [];
    if (path.endsWith("/outstanding-required-actions")) return overrides.outstandingActions ?? [];
    if (path.endsWith("/expiring-evidence")) return overrides.expiringEvidence ?? [];
    if (path.includes("/reviews-due")) return overrides.reviewsDue ?? [];
    if (path.endsWith("/versions")) return overrides.versions ?? [];
    const requirementsMatch = /\/versions\/([^/]+)\/requirements$/.exec(path);
    if (requirementsMatch) return overrides.requirementsByVersion?.[requirementsMatch[1]] ?? [];
    throw new Error(`unmocked GET: ${path}`);
  });
}

const DEFAULT_PATH = "/standards/outstanding?org=org-1";

const meta: Meta<typeof OrgComplianceOutstandingPanel> = {
  title: "Modules/Compliance/OrgComplianceOutstandingPanel",
  component: OrgComplianceOutstandingPanel,
  decorators: [withToast()],
  args: { frame: { tabs: undefined, contentProps: undefined, orgFilter: undefined, orgs: [ORG], showOrg: false } },
};
export default meta;

type Story = StoryObj<typeof OrgComplianceOutstandingPanel>;

const NON_COMPLIANT: OrgNonCompliantRequirement[] = [
  {
    project_id: "proj-1", project_name: "Alpha Bridge", project_compliance_id: "pc-1",
    standard_id: "std-1", standard_version_id: "ver-1",
    standard_reference: "ISO-27001", standard_name: "ISO 27001", version_label: "v1.0",
    project_compliance_requirement_id: "pcr-1", requirement_id: "req-1", requirement_reference: "A.5.15",
    requirement_name: "Access control", justification: "Missing MFA on admin accounts.", notes: "",
    assessed_at: "2026-01-01T00:00:00Z", assessed_by: "user-1",
  },
];

const PENDING: OrgPendingApproval[] = [
  {
    project_id: "proj-2", project_name: "Beta Tunnel", project_compliance_id: "pc-2",
    standard_id: "std-1", standard_version_id: "ver-1",
    standard_reference: "ISO-27001", standard_name: "ISO 27001", version_label: "v1.0",
    project_compliance_requirement_id: "pcr-2", requirement_id: "req-2", requirement_reference: "A.5.16",
    requirement_name: "Identity management", compliance_status: "compliant",
    assessed_at: "2026-01-01T00:00:00Z", assessed_by: "user-1",
  },
];

const OUTSTANDING_ACTIONS: OutstandingRequiredAction[] = [
  {
    project_id: "proj-1", project_name: "Alpha Bridge", project_compliance_id: "pc-1",
    standard_id: "std-1", standard_version_id: "ver-1",
    standard_reference: "ISO-27001", standard_name: "ISO 27001", version_label: "v1.0",
    project_compliance_requirement_id: "pcr-1", requirement_id: "req-1", requirement_reference: "A.5.15",
    requirement_name: "Access control", required_action_assessment_id: "raa-1", required_action_id: "ra-1",
    required_action_name: "Enable MFA for admin accounts", is_mandatory: true,
    assignee: { type: "user", id: "user-1", label: "Demo User", member_count: null, exists: true }, due_date: "2026-10-01", notes: "",
  },
];

const EXPIRING_EVIDENCE: OrgExpiringEvidence[] = [
  {
    id: "ev-1", project_id: "proj-2", unique_code: "EVD-001", project_name: "Beta Tunnel", title: "Thermal test certificate",
    description: "", issuing_organisation: "Acme Labs", issued_date: "2025-01-01", expiry_date: "2026-08-01",
    provided_by: "user-1", provided_at: "2025-01-01T00:00:00Z", notes: "", validity_state: "expired",
    status: "active", is_ended: false,
    created_at: "2025-01-01T00:00:00Z", updated_at: "2025-01-01T00:00:00Z",
    linked_requirement_ids: [], linked_required_action_assessment_ids: [],
  },
];

const REVIEWS_DUE: OrgReviewDue[] = [
  {
    project_id: "proj-1", project_name: "Alpha Bridge",
    review: {
      id: "rev-1", standard_id: "std-1", standard_version_id: "ver-1",
      standard_reference: "ISO-27001", standard_name: "ISO 27001", version_label: "v1.0",
      project_compliance_id: "pc-1", frequency_label: "Annual security review",
      recurrence_days: 365, next_due_date: "2026-09-01", owner: null, status: "scheduled", schedule_state: "overdue",
      notes: "", outcome: null, completed_at: null, completed_by: null, created_by: "user-1",
      created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", linked_evidence_ids: [],
    },
  },
];

export const WithOutstandingItems: Story = {
  decorators: [withRouter(DEFAULT_PATH)],
  beforeEach: () =>
    mockApis({
      nonCompliant: NON_COMPLIANT, pending: PENDING, outstandingActions: OUTSTANDING_ACTIONS,
      expiringEvidence: EXPIRING_EVIDENCE, reviewsDue: REVIEWS_DUE,
    }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/Missing MFA on admin accounts/)).toBeInTheDocument());
    await expect(canvas.getAllByText("Alpha Bridge").length).toBeGreaterThan(0);
    await expect(canvas.getAllByText("Beta Tunnel").length).toBeGreaterThan(0);
    await expect(canvas.getByText(/Enable MFA for admin accounts/)).toBeInTheDocument();
    await expect(canvas.getByText(/Thermal test certificate/)).toBeInTheDocument();
    await expect(canvas.getByText(/Annual security review/)).toBeInTheDocument();
  },
};

/** `OrgComplianceWidgets.tsx`'s "Projects with expired
 * evidence" tile links here with `?category=evidence&validity=expired`, so
 * only the Evidence section renders, narrowed to the expired row alone. */
export const CategoryFilteredViaUrl: Story = {
  decorators: [withRouter(`${DEFAULT_PATH}&category=evidence&validity=expired`)],
  beforeEach: () =>
    mockApis({
      nonCompliant: NON_COMPLIANT, pending: PENDING, outstandingActions: OUTSTANDING_ACTIONS,
      expiringEvidence: EXPIRING_EVIDENCE, reviewsDue: REVIEWS_DUE,
    }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/Thermal test certificate/)).toBeInTheDocument());
    await expect(canvas.getByText("Evidence expired (1)")).toBeInTheDocument();
    // The other four sections' own content is absent, not just collapsed.
    await expect(canvas.queryByText(/Missing MFA on admin accounts/)).not.toBeInTheDocument();
    await expect(canvas.queryByText(/Enable MFA for admin accounts/)).not.toBeInTheDocument();
    await expect(canvas.queryByText(/Annual security review/)).not.toBeInTheDocument();
  },
};

const VER_1: ComplianceStandardVersion = {
  id: "ver-1", standard_id: "std-1", version_number: 1, version_label: "v1.0", status: "active",
  effective_date: null, change_note: "", summary: "", created_by: "user-1", published_at: "2026-01-01T00:00:00Z",
  published_by: "user-1", retired_at: null, retired_by: null,
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};

const REQUIREMENT_DEFAULTS = {
  description: "", reasoning: "", created_by: "user-1", clarification_count: 0, last_clarified_at: null,
  last_clarified_by: null, last_clarification_note: "", created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};

const REQUIREMENTS_VER_1: ComplianceRequirement[] = [
  { id: "sec-4", standard_version_id: "ver-1", parent_requirement_id: null, reference: "Clause 4", name: "Context of the organization", sort_order: 0, ...REQUIREMENT_DEFAULTS },
  { id: "sec-5", standard_version_id: "ver-1", parent_requirement_id: null, reference: "Annex A.5", name: "Organizational controls", sort_order: 1, ...REQUIREMENT_DEFAULTS },
  { id: "req-1", standard_version_id: "ver-1", parent_requirement_id: "sec-5", reference: "A.5.15", name: "Access control", sort_order: 0, ...REQUIREMENT_DEFAULTS },
  { id: "req-2", standard_version_id: "ver-1", parent_requirement_id: "sec-5", reference: "A.5.16", name: "Identity management", sort_order: 1, ...REQUIREMENT_DEFAULTS },
];

/** Filtering by Project narrows every section carrying a `project_id` (all five). Filtering by Standard and then Sub-section
 * narrows the three requirement-scoped sections (`req-1` and `req-2` sit under "Annex A.5", so "Clause 4" empties them) while
 * Evidence and Reviews, which are not per-requirement, are unaffected by the sub-section. */
export const FilteredByProjectStandardAndSubSection: Story = {
  decorators: [withRouter(DEFAULT_PATH)],
  beforeEach: () =>
    mockApis({
      nonCompliant: NON_COMPLIANT, pending: PENDING, outstandingActions: OUTSTANDING_ACTIONS,
      expiringEvidence: EXPIRING_EVIDENCE, reviewsDue: REVIEWS_DUE,
      versions: [VER_1], requirementsByVersion: { "ver-1": REQUIREMENTS_VER_1 },
    }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/Missing MFA on admin accounts/)).toBeInTheDocument());

    await userEvent.selectOptions(canvas.getByLabelText("Project"), "proj-2");
    await waitFor(() => expect(canvas.queryByText(/Missing MFA on admin accounts/)).not.toBeInTheDocument());
    await expect(canvas.getByText(/Identity management/)).toBeInTheDocument();
    await userEvent.selectOptions(canvas.getByLabelText("Project"), "");

    await userEvent.selectOptions(canvas.getByLabelText("Standard"), "std-1");
    await waitFor(() => expect(canvas.getByLabelText("Sub-section")).toBeInTheDocument());
    await userEvent.selectOptions(canvas.getByLabelText("Sub-section"), "sec-4");
    await waitFor(() => expect(canvas.queryByText(/Missing MFA on admin accounts/)).not.toBeInTheDocument());
    await expect(canvas.getByText(/Thermal test certificate/)).toBeInTheDocument();
    await expect(canvas.getByText(/Annual security review/)).toBeInTheDocument();
  },
};

/** The "Export" trigger scopes its download to this panel's
 * current Project/Standard/Sub-section filters, matching `OrgComplianceStandardsPanel.tsx`'s
 * identical convention. */
export const ExportPassesActiveFiltersAsQueryParams: Story = {
  decorators: [withRouter(DEFAULT_PATH)],
  beforeEach: () => {
    mockApis({
      nonCompliant: NON_COMPLIANT, pending: PENDING, outstandingActions: OUTSTANDING_ACTIONS,
      expiringEvidence: EXPIRING_EVIDENCE, reviewsDue: REVIEWS_DUE,
      versions: [VER_1], requirementsByVersion: { "ver-1": REQUIREMENTS_VER_1 },
    });
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["pdf"], { type: "application/pdf" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/Missing MFA on admin accounts/)).toBeInTheDocument());
    await userEvent.selectOptions(canvas.getByLabelText("Standard"), "std-1");
    await waitFor(() => expect(canvas.getByLabelText("Sub-section")).toBeInTheDocument());
    await userEvent.selectOptions(canvas.getByLabelText("Sub-section"), "sec-5");

    await userEvent.click(canvas.getByRole("button", { name: "Export" }));
    const menu = within(document.body).getByRole("dialog", { name: "Export" });
    await userEvent.click(within(menu).getByRole("menuitem", { name: "Download PDF report" }));
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith(
      `/api/v1/orgs/${ORG_ID}/modules/compliance/reports?format=pdf&standard_id=std-1&requirement_id=sec-5`
    ));
  },
};

export const NothingOutstanding: Story = {
  decorators: [withRouter(DEFAULT_PATH)],
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getAllByText("None.")).toHaveLength(5));
  },
};

export const LightTheme: Story = { ...WithOutstandingItems };
export const DarkTheme: Story = { ...WithOutstandingItems, globals: { theme: "dark" } };

/** Reading two organisations joins their rows, each row states its organisation and Export is not offered. */
export const EveryOrganisationAtOnce: Story = {
  args: { frame: { tabs: undefined, contentProps: undefined, orgFilter: undefined, orgs: [ORG, OTHER_ORG], showOrg: true } },
  decorators: [withRouter("/standards/outstanding")],
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.startsWith(`/api/v1/orgs/${ORG_ID}/`) && path.endsWith("/non-compliant-requirements")) return NON_COMPLIANT;
      if (path.startsWith("/api/v1/orgs/org-2/") && path.endsWith("/pending-approvals")) return PENDING;
      if (path.includes("/reviews-due") || path.endsWith("/non-compliant-requirements") || path.endsWith("/pending-approvals") ||
          path.endsWith("/outstanding-required-actions") || path.endsWith("/expiring-evidence")) return [];
      throw new Error(`unmocked GET: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByText("Non-compliant requirements (1)");
    await expect(canvas.getByText("Pending approval (1)")).toBeInTheDocument();
    await expect(canvas.getAllByText("Acme")[0]).toBeInTheDocument();
    await expect(canvas.getAllByText("Globex")[0]).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Export" })).not.toBeInTheDocument();
  },
};

/** A search keeps the items that name the text, in every kind of outstanding work. */
export const SearchNarrowsEveryKind: Story = {
  ...WithOutstandingItems,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByText("Non-compliant requirements (1)");
    await userEvent.type(canvas.getByRole("textbox", { name: "Search outstanding items" }), "identity");
    await expect(await canvas.findByText("Non-compliant requirements (0)")).toBeInTheDocument();
    await expect(canvas.getByText("Pending approval (1)")).toBeInTheDocument();
    await expect(canvas.getByText(/Identity management/)).toBeInTheDocument();
  },
};
