import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { buildException } from "./exceptionFixtures";
import { ExceptionEditModal, ExceptionRequestModal } from "./ExceptionFormModal";
import { buildRecordStatus, buildRule, buildTypeStatus, RULE_PROJECT_ID } from "./ruleFixtures";

const BASE = `/api/v1/projects/${RULE_PROJECT_ID}/modules/traceability`;

const meta: Meta<typeof ExceptionRequestModal> = {
  title: "Modules/Traceability/ExceptionFormModal",
  component: ExceptionRequestModal,
  args: { projectId: RULE_PROJECT_ID, onClose: fn(), onCreated: fn() },
  decorators: [withStatefulAuth(buildUser({ id: "user-1", ui_preferences: {} })), withRouter("/"), withToast()],
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path === `${BASE}/rules`) return { can_manage: false, rules: [buildRule()] };
      if (path === `${BASE}/status/requirement`) return buildTypeStatus();
      if (path.startsWith(`${BASE}/status/requirement/`)) return buildRecordStatus();
      if (path.endsWith(`/projects/${RULE_PROJECT_ID}`)) return { id: RULE_PROJECT_ID, organization_id: "org-1" };
      return [];
    });
    spyOn(api, "post").mockResolvedValue(buildException({ status: "under_review" }));
    spyOn(api, "patch").mockResolvedValue(buildException());
  },
};
export default meta;

type Story = StoryObj<typeof ExceptionRequestModal>;

const dialog = async (name: string | RegExp) => within(await within(document.body).findByRole("dialog", { name }));

/** From the list, the record is chosen by type, then the rule; a reason is required. */
export const RequestsForAChosenRecord: Story = {
  play: async ({ args }) => {
    const form = await dialog("Request an exception");
    await waitFor(() => expect(form.getByRole("option", { name: "Requirement" })).toBeInTheDocument());
    await expect(requiredCaptions(document.body)).toEqual(["Record type", "Record", "Rule", "Reason"]);
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Record type" }), "requirement");
    await waitFor(() => expect(form.getByRole("combobox", { name: "Record" })).toBeEnabled());
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Record" }), "req-1");
    await waitFor(() => expect(form.getByRole("combobox", { name: "Rule" })).toBeEnabled());
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Rule" }), "rule-1");
    await expect(form.getByRole("button", { name: "Request" })).toBeDisabled();
    await userEvent.type(form.getByRole("textbox", { name: "Reason" }), "Verified in flight test.");
    await userEvent.click(form.getByRole("button", { name: "Request" }));
    await waitFor(() => expect(args.onCreated).toHaveBeenCalled());
    await expect(api.post).toHaveBeenCalledWith(`${BASE}/exceptions`, expect.objectContaining({ artefact_id: "req-1", rule_id: "rule-1", title: null }));
  },
};

/** An approved exception is locked but for its approver and review date, and only changes are sent. */
export const EditsALockedException: Story = {
  render: () => <ExceptionEditModal projectId={RULE_PROJECT_ID} exception={{ ...buildException(), actions: ["edit"] }} onClose={fn()} onSaved={fn()} />,
  play: async () => {
    const form = await dialog("Edit TEX-001");
    await expect(await form.findByRole("textbox", { name: "Title" })).toBeDisabled();
    await expect(form.getByLabelText("Review date")).toBeEnabled();
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(api.patch).not.toHaveBeenCalled();
  },
};
