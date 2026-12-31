import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, within } from "storybook/test";

import { api } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { EvidenceFormModal } from "./EvidenceFormModals";
import type { ComplianceEvidence } from "./types";

const EVIDENCE: ComplianceEvidence = {
  id: "ev-1", project_id: "project-1", unique_code: "EVD-001", title: "ISO 27001 certificate", description: "Issued after the stage 2 audit.",
  issuing_organisation: "Certification Body", issued_date: "2026-01-10", expiry_date: "2029-01-09", provided_by: "user-1",
  provided_at: "2026-01-12T00:00:00Z", notes: "", validity_state: "valid", status: "active", is_ended: false,
  created_at: "2026-01-12T00:00:00Z", updated_at: "2026-01-12T00:00:00Z", linked_requirement_ids: [], linked_required_action_assessment_ids: [],
} as ComplianceEvidence;

const meta: Meta<typeof EvidenceFormModal> = {
  title: "Modules/Compliance/EvidenceFormModal",
  component: EvidenceFormModal,
  args: { projectId: "project-1", onCancel: fn(), onSave: fn() },
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async () => ({ items: [], truncated: false }) as never);
  },
};
export default meta;

type Story = StoryObj<typeof EvidenceFormModal>;

const dialog = () => within(within(document.body).getByRole("dialog"));

/** The title is the one required field; the create form also collects quick links and tags for the new record. */
export const CreateNeedsATitle: Story = {
  play: async ({ args }) => {
    const d = dialog();
    await expect(requiredCaptions(within(document.body).getByRole("dialog"))).toEqual(["Title"]);
    await expect(d.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(d.getByLabelText("Evidence title"), "Penetration test report");
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith(expect.objectContaining({ title: "Penetration test report" }), [], [], []);
  },
};

/** Editing starts from the stored values and offers no create-only controls. */
export const EditStartsFromTheStoredValues: Story = {
  args: { initial: EVIDENCE },
  play: async () => {
    await expect(dialog().getByLabelText("Evidence title")).toHaveValue("ISO 27001 certificate");
  },
};
