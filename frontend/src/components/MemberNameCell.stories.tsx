import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { DirectoryTable } from "./DirectoryTable";
import { MemberNameCell } from "./MemberNameCell";

const meta: Meta<typeof MemberNameCell> = { title: "Components/MemberNameCell", component: MemberNameCell };
export default meta;

type Story = StoryObj<typeof MemberNameCell>;

/** The name stands alone: the handle is not drawn in the table. */
export const NameOnly: Story = {
  args: { displayName: "Alex Morgan", userId: "u-1" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Alex Morgan")).toBeInTheDocument();
    await expect(canvas.queryByText(/^@/)).not.toBeInTheDocument();
    await expect(canvas.queryByText("Service")).not.toBeInTheDocument();
  },
};

/** A service user's badge is on a line under the name, not beside it. */
export const ServiceBadgeUnderTheName: Story = {
  args: { displayName: "Build agent", isServiceAccount: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const name = canvas.getByText("Build agent");
    const badge = canvas.getByText("Service");
    await expect(badge.getBoundingClientRect().top).toBeGreaterThanOrEqual(name.getBoundingClientRect().bottom - 1);
  },
};

/** A long name and a service user's badge keep the table's shape: the badge never squeezes the name to a letter a line. */
export const LongText: Story = {
  render: () => (
    <TextStress
      width={480}
      render={(long) => (
        <DirectoryTable
          ariaLabel="Members"
          rows={[{ id: "1", service: false }, { id: "2", service: true }, { id: "3", service: true }]}
          rowKey={(row) => row.id}
          columns={[
            {
              key: "name", label: "Name", minWidth: "10rem",
              render: (row: { id: string; service: boolean }) => (
                <MemberNameCell displayName={stressText(long, "Build agent", row.id === "3" ? "word" : "name")} isServiceAccount={row.service} />
              ),
            },
            { key: "role", label: "Role", render: () => "Member" },
          ]}
          emptyState={null}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => { await expectStressStable(canvasElement); },
};
