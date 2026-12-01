import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import type { OrgAuditEntry } from "../api/types";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { AuditEventDetailModal, AuditValue } from "./AuditEventDetailModal";

const entry: OrgAuditEntry = {
  id: "event-1", timestamp: "2026-11-30T23:15:00Z", entity_type: "governance_traceability_rule", entity_id: "rule-1",
  action: "updated", actor_id: "user-2", actor_display_name: "Alex Morgan", project_id: null, project_name: null,
  subject: "Requirements are verified",
  detail: {
    name: "Requirements are verified",
    before: { enabled: true, applies_when: null, requires: { op: "all", children: [] } },
    after: { enabled: false, roles: [{ role: "project:member", name: "Member" }] },
    owner: "profile",
  },
};

const meta: Meta<typeof AuditEventDetailModal> = {
  title: "Components/AuditEventDetailModal",
  component: AuditEventDetailModal,
  args: { entry, onClose: fn() },
};
export default meta;

type Story = StoryObj<typeof AuditEventDetailModal>;

/** Before and after are separate sections; yes, no and unset values are written as words. */
export const ShowsBeforeAndAfter: Story = {
  play: async ({ args }) => {
    const dialog = await within(document.body).findByRole("dialog", { name: "Audit event" });
    const before = within(dialog).getByRole("region", { name: "Before" });
    await expect(within(before).getByText("Yes")).toBeInTheDocument();
    await expect(within(before).getByText("Applies when")).toBeInTheDocument();
    await expect(within(within(dialog).getByRole("region", { name: "After" })).getByText("project:member")).toBeInTheDocument();
    await expect(within(dialog).getByRole("region", { name: "Other details" })).toHaveTextContent("profile");
    await userEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    await expect(args.onClose).toHaveBeenCalled();
  },
};

/** An event that is not a configuration change has no before or after. */
export const EventWithoutValues: Story = {
  args: { entry: { ...entry, action: "audit_log_exported", subject: null, detail: { rows: 3, format: "csv" } } },
  play: async () => {
    const dialog = await within(document.body).findByRole("dialog", { name: "Audit event" });
    await expect(within(dialog).queryByRole("region", { name: "Before" })).not.toBeInTheDocument();
    await expect(within(dialog).getByRole("region", { name: "Other details" })).toHaveTextContent("csv");
  },
};

/** Long and unbroken values wrap inside their own column. */
export const LongText: Story = {
  render: () => (
    <TextStress width={640} render={(long) => (
      <AuditValue value={{
        name: stressText(long, "Rule"), description: stressText(long, "Short", "word"),
        roles: [stressText(long, "Member"), stressText(long, "Member", "word")],
      }} />
    )} />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { ...ShowsBeforeAndAfter, globals: { theme: "dark" } };
