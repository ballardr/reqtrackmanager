import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildReportCatalogueEntry } from "../../testing/reportFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { PolicySummaryModal } from "./PolicySummaryModal";

const ORG_ID = "org-1";
const SUMMARY = buildReportCatalogueEntry({
  module_key: "traceability", module_name: "Traceability and Governance", key: "t4", slug: "governance-policy",
  title: "Governance policy summary", scope: "organization", supports_include_children: false, formats: ["pdf", "csv", "docx"],
  path: `/api/v1/orgs/${ORG_ID}/modules/traceability/reports/governance-policy`,
  params: [{ name: "profile_id", type: "string", default: "", choices: ["", "profile-1"], minimum: null, maximum: null, description: "Limit the summary to one profile." }],
});

const meta: Meta<typeof PolicySummaryModal> = {
  title: "Modules/Governance/PolicySummaryModal",
  component: PolicySummaryModal,
  args: { scope: { kind: "organization", id: ORG_ID }, onClose: fn() },
  decorators: [withToast(), withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof PolicySummaryModal>;

const dialog = () => within(document.body).findByRole("dialog", { name: "Policy summary" });

/** The summary report opens with its download menu and no on-screen run; Download writes the chosen format. */
export const DownloadsTheSummary: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/report-catalogue")) return [SUMMARY];
      throw new Error(`Unmocked GET: ${path}`);
    });
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["x"]));
    spyOn(URL, "createObjectURL").mockReturnValue("blob:story");
    spyOn(URL, "revokeObjectURL").mockReturnValue(undefined);
  },
  play: async () => {
    const form = within(await dialog());
    await userEvent.click(await form.findByRole("button", { name: "Download" }));
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalled());
    await expect(api.get).not.toHaveBeenCalledWith(expect.stringContaining("/reports/governance-policy"));
  },
};

/** A person without the right to manage governance sees why there is nothing to run. */
export const UnavailableWithoutTheRight: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([]);
  },
  play: async () => {
    const form = within(await dialog());
    await expect(await form.findByText(/needs the right to manage governance/)).toBeInTheDocument();
  },
};

export const DarkTheme: Story = { ...DownloadsTheSummary, globals: { theme: "dark" } };
