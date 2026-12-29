import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";
import { page } from "vitest/browser";

import { ApiError, api } from "../api/client";
import type { Organization, OrgStorage, OrgWorkLimit, ServerAccess } from "../api/types";
import { STRESS_TEXT } from "../testing/stressFixtures";
import { withRouter, withToast } from "../testing/storybook-helpers";
import { OrgOperatorView } from "./OrgOperatorView";

const ORG: Organization = {
  id: "org-1", name: "Acme Corp", created_at: "2026-01-01T00:00:00Z", logo_file_id: null, default_template_project_id: null,
  login_background_file_id: null, slug: "acme", is_active: true, disabled_at: null, accent_color_hex: null, logo_band_color_hex: null,
  logo_band_text_color_hex: null, footer_position: null, report_accent_color_hex: null, report_include_logo: true, header_title: null,
  email_footer_company_name: "Acme Corporation Pty Ltd", email_footer_website: null, email_footer_address: null, code: "ACME",
  project_code_policy: { kind: "alphanumeric", min_length: 2, max_length: 6, assignment: "auto", locked: false }, enforce_code_everywhere: false,
  force_require_change_request_for_approved_links: false, allow_ai_approvals: false,
};

const STORAGE: OrgStorage = {
  file_uploads_enabled: true, deployment_uploads_enabled: true, storage_quota_bytes: 2 * 1024 ** 3, storage_quota_unlimited: false,
  default_storage_quota_bytes: null, effective_quota_bytes: 2 * 1024 ** 3, quota_source: "organization",
  used_bytes: 1024 ** 3, file_count: 42, warning: false, can_edit: true,
};

const WORK: OrgWorkLimit = {
  work_limit: 3, work_limit_unlimited: false, default_work_limit: 2, effective_limit: 3, limit_source: "organization",
  running: 1, waiting: 4, refused_last_day: 7, can_edit: true,
};

const ADMIN: ServerAccess = {
  roles: ["server_admin"], can_view_organizations: true, can_create_organizations: true, can_delete_organizations: true,
  can_manage_entitlements: true, can_administer_server: true,
};
const MANAGER: ServerAccess = { ...ADMIN, roles: ["subscription_manager"], can_delete_organizations: false, can_administer_server: false };
const REMOVAL: ServerAccess = {
  ...ADMIN, roles: ["subscription_removal_authority"], can_create_organizations: false, can_manage_entitlements: false, can_administer_server: false,
};

/** Answers the reads of the page; `figures` false refuses the two the role may not make. */
function mockApis(org: Organization = ORG, figures = true) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === `/api/v1/orgs/${ORG.id}`) return org;
    if (path === "/api/v1/orgs?mine=true") return [];
    if (figures && path.endsWith("/storage")) return STORAGE;
    if (figures && path.endsWith("/work-limit")) return WORK;
    throw new ApiError(403, "Insufficient server permissions.");
  });
  spyOn(api, "post").mockResolvedValue(undefined as never);
  spyOn(api, "delete").mockResolvedValue(undefined as never);
}

const meta: Meta<typeof OrgOperatorView> = {
  title: "Pages/OrgOperatorView",
  component: OrgOperatorView,
  decorators: [withRouter("/orgs/org-1/admin"), withToast()],
  args: { orgId: ORG.id, access: ADMIN, group: undefined, section: undefined, onChanged: fn() },
  beforeEach: () => mockApis(),
};
export default meta;
type Story = StoryObj<typeof OrgOperatorView>;

/** The labels of the settings menu as shown. */
async function menuLabels(canvasElement: HTMLElement): Promise<string[]> {
  const nav = await within(canvasElement).findByRole("navigation", { name: "Organisation admin sections" });
  return [...nav.querySelectorAll("a, button")].map((el) => el.textContent ?? "");
}

/** Checks that the way back to the server's list stands above the page's title. */
async function expectBackAboveTitle(canvasElement: HTMLElement) {
  const canvas = within(canvasElement);
  const back = await canvas.findByRole("link", { name: /Organisations$/ });
  await expect(back).toHaveAttribute("href", "/server/organisations");
  const title = canvas.getByRole("heading", { level: 1 });
  await expect(back.getBoundingClientRect().bottom).toBeLessThanOrEqual(title.getBoundingClientRect().top);
}

/** The overview: why the rest is absent, how to join, and the figures the server's owner manages. */
export const Overview: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("You are not a member of this organisation")).toBeVisible();
    const usage = within(canvas.getByRole("table", { name: "Usage" }));
    await expect(usage.getByRole("row", { name: /Status Active/ })).toBeVisible();
    await expect(usage.getByRole("row", { name: /File storage 1.0 GB/ })).toBeVisible();
    await expect(usage.getByRole("row", { name: /Large operations at once 3/ })).toBeVisible();
    await expect(await menuLabels(canvasElement)).toEqual(["Overview", "Organisation details", "Users", "Server administration"]);
    await expectBackAboveTitle(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Become admin of this organisation" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/v1/orgs/org-1/join-as-admin"));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
  },
};

/** The directory details are read only, with a word for what is not set. */
export const Details: Story = {
  args: { group: "details" },
  play: async ({ canvasElement }) => {
    const card = await within(canvasElement).findByRole("region", { name: "Organisation details" });
    await expect(card).toHaveClass("card");
    const details = within(card);
    await expect(details.getByText("Acme Corporation Pty Ltd")).toBeVisible();
    await expect(details.getAllByText("Not set")).toHaveLength(2);
    await expect(details.queryByRole("textbox")).not.toBeInTheDocument();
    await expect(details.queryByRole("button")).not.toBeInTheDocument();
  },
};

/** The two ways to give the organisation an administrator; the created person is an organisation administrator. */
export const Users: Story = {
  args: { group: "users" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findAllByRole("button", { name: "Become admin of this organisation" })).toHaveLength(1);
    const form = within(canvas.getByRole("region", { name: "Create an admin user" }));
    await expect(canvas.getByRole("region", { name: "Create an admin user" })).toHaveClass("card");
    await expect(form.getByRole("button", { name: "New user" })).toBeDisabled();
    await userEvent.type(form.getByLabelText(/^Email/), "admin@example.com");
    await userEvent.type(form.getByLabelText(/^Name/), "Ada");
    await userEvent.type(form.getByLabelText(/^Password/), "Password123!");
    await userEvent.click(form.getByRole("button", { name: "New user" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/v1/orgs/org-1/users", {
      email: "admin@example.com", display_name: "Ada", password: "Password123!", role: "org_admin",
    }));
    await expect(await form.findByText(/User created/)).toBeVisible();
  },
};

/** The Limits page is the same component a member with a server role sees. */
export const Limits: Story = {
  args: { group: "server", section: "limits" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("spinbutton", { name: "Storage limit" })).toHaveValue(2);
    await expect(await menuLabels(canvasElement)).toEqual([
      "Overview", "Organisation details", "Users", "Server administration", "Limits", "Status and deletion",
    ]);
  },
};

/** Disable asks first and reads the organisation again; Delete asks for the name to be typed. */
export const StatusAndDeletion: Story = {
  args: { group: "server", section: "status" },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await expect(await canvas.findByRole("region", { name: "Status" })).toHaveClass("card");
    await expect(canvas.getByRole("region", { name: "Delete" })).toHaveClass("card");
    await userEvent.click(await canvas.findByRole("button", { name: "Disable" }));
    const disable = body.getByRole("dialog", { name: 'Disable "Acme Corp"?' });
    await expect(api.post).not.toHaveBeenCalled();
    await userEvent.click(within(disable).getByRole("button", { name: "Disable" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/v1/orgs/org-1/disable"));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
    await userEvent.click(canvas.getByRole("button", { name: "Delete" }));
    const remove = within(body.getByRole("dialog"));
    const confirm = remove.getAllByRole("button").find((button) => button.classList.contains("btn-danger"))!;
    await expect(confirm).toBeDisabled();
    await userEvent.type(remove.getByRole("textbox"), "Acme Corp");
    await userEvent.click(confirm);
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith("/api/v1/orgs/org-1", { confirm_name: "Acme Corp" }));
  },
};

/** A disabled organisation says so, offers Enable, and has no Users page or way to join. */
export const Disabled: Story = {
  args: { group: "server", section: "status" },
  beforeEach: () => mockApis({ ...ORG, is_active: false, disabled_at: "2026-02-01T09:00:00Z" }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("This organisation is disabled")).toBeVisible();
    await expect(await menuLabels(canvasElement)).not.toContain("Users");
    await expect(canvas.queryByRole("button", { name: /Become admin/ })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Enable" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/v1/orgs/org-1/enable"));
  },
};

/** A Platform subscription manager has the limits and Disable, and neither Delete nor a way to join. */
export const PlatformSubscriptionManager: Story = {
  args: { access: MANAGER, group: "server", section: "status" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Disable" })).toBeVisible();
    await expect(canvas.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /Become admin/ })).not.toBeInTheDocument();
    await expect(await menuLabels(canvasElement)).toEqual(["Overview", "Organisation details", "Server administration", "Limits", "Status and deletion"]);
  },
};

/** A Subscription removal authority has Delete alone; the figures the server refuses are left out. */
export const SubscriptionRemovalAuthority: Story = {
  args: { access: REMOVAL },
  beforeEach: () => mockApis(ORG, false),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const usage = within(await canvas.findByRole("table", { name: "Usage" }));
    await expect(usage.queryByText("File storage")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Server administration" }));
    await expect(await menuLabels(canvasElement)).toEqual(["Overview", "Organisation details", "Server administration", "Status and deletion"]);
  },
};

/** On a phone the way back is still above the title and the cards keep inside the page. */
export const OnAPhone: Story = {
  args: { group: "server", section: "limits" },
  play: async ({ canvasElement }) => {
    await page.viewport(390, 844);
    try {
      await expectBackAboveTitle(canvasElement);
      const card = await within(canvasElement).findByRole("region", { name: "File storage" });
      await expect(card.scrollWidth).toBeLessThanOrEqual(card.clientWidth);
    } finally {
      await page.viewport(1280, 720);
    }
  },
};

/** Long names and addresses wrap inside the page. */
export const LongText: Story = {
  args: { group: "details" },
  beforeEach: () => mockApis({ ...ORG, name: STRESS_TEXT.name, email_footer_company_name: STRESS_TEXT.name, email_footer_address: STRESS_TEXT.name }),
  play: async ({ canvasElement }) => {
    const details = await within(canvasElement).findByRole("region", { name: "Organisation details" });
    await expect(details.scrollWidth).toBeLessThanOrEqual(details.clientWidth);
  },
};
