import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { withToast } from "../../testing/storybook-helpers";
import { AssignStandardModal } from "./AssignStandardModal";
import type { ComplianceStandard, ComplianceStandardVersion } from "./types";

const ORG_ID = "org-1";

const STANDARD: ComplianceStandard = {
  id: "std-1", organization_id: ORG_ID, reference: "ISO-27001", name: "ISO 27001", description: "", issuing_organisation: null,
  owner: { type: "user", id: "user-1", label: "Demo User", member_count: null, exists: true }, creator_id: "user-1",
  is_withdrawn: false, withdrawn_at: null, withdrawn_by: null, applicability_default: "opt_in",
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};
const VERSION: ComplianceStandardVersion = {
  id: "ver-2", standard_id: "std-1", version_number: 2, version_label: "v2.0", status: "active", effective_date: null, change_note: "", summary: "",
  created_by: "user-1", published_at: "2026-01-01T00:00:00Z", published_by: "user-1", retired_at: null, retired_by: null,
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};

const meta: Meta<typeof AssignStandardModal> = {
  title: "Modules/Compliance/AssignStandardModal",
  component: AssignStandardModal,
  decorators: [withToast()],
  args: { orgId: ORG_ID, onCancel: fn(), onSave: fn() },
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.includes("/versions")) return [VERSION];
      if (path.includes("/standards?")) return [STANDARD];
      throw new Error(`unmocked GET: ${path}`);
    });
  },
};
export default meta;

type Story = StoryObj<typeof AssignStandardModal>;

const body = () => within(document.body);

/** With the project fixed, the standard and its version are required and the date is optional. */
export const AssignsAStandardToTheCurrentProject: Story = {
  play: async ({ args }) => {
    const dialog = within(await body().findByRole("dialog", { name: "Assign compliance standard" }));
    await userEvent.selectOptions(await dialog.findByLabelText("Standard"), "std-1");
    await expect(await dialog.findByLabelText("Standard version")).toBeInTheDocument();
    await expect(requiredCaptions(document.body)).toEqual(["Standard", "Version"]);
    await userEvent.click(dialog.getByRole("button", { name: "Assign" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith({ standard_id: "std-1", standard_version_id: "ver-2", target_compliance_date: null }));
  },
};

/** When the dialog offers projects, the project is required too and is sent with the values. */
export const ChoosesTheProjectWhenOffered: Story = {
  args: { projects: [{ id: "proj-1", name: "Alpha Bridge" }, { id: "proj-2", name: "Beta Tunnel" }] },
  play: async ({ args }) => {
    const dialog = within(await body().findByRole("dialog", { name: "Assign compliance standard" }));
    await userEvent.selectOptions(await dialog.findByLabelText("Standard"), "std-1");
    await expect(await dialog.findByLabelText("Standard version")).toBeInTheDocument();
    await expect(requiredCaptions(document.body)).toEqual(["Project", "Standard", "Version"]);
    await expect(dialog.getByRole("button", { name: "Assign" })).toBeDisabled();
    await userEvent.selectOptions(dialog.getByLabelText("Project"), "proj-2");
    await userEvent.click(dialog.getByRole("button", { name: "Assign" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith({
      standard_id: "std-1", standard_version_id: "ver-2", target_compliance_date: null, project_id: "proj-2",
    }));
  },
};
