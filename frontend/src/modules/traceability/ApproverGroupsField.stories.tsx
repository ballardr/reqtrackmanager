import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, within } from "storybook/test";

import { GROUP_OPTIONS } from "./approvalFixtures";
import { ApproverGroupsField } from "./ApproverGroupsField";
import { GOVERNANCE_HELP } from "./help";
import type { ApproverGroupOut, ApproverGroupRef } from "./types";

/** Holds the chosen groups so a story can tick and clear options. */
function Controlled({
  options, initial, onChange,
}: { options: ApproverGroupOut[]; initial: ApproverGroupRef[]; onChange: (next: ApproverGroupRef[]) => void }) {
  const [value, setValue] = useState(initial);
  return (
    <ApproverGroupsField
      label="Approver groups" help={GOVERNANCE_HELP.approvalGroups} options={options} value={value}
      onChange={(next) => { setValue(next); onChange(next); }}
    />
  );
}

const meta: Meta<typeof Controlled> = {
  title: "Modules/Governance/ApproverGroupsField",
  component: Controlled,
  args: {
    options: [...GROUP_OPTIONS, { kind: "required_group", id: "req-1", name: "Programme panel", member_count: null }],
    initial: [],
    onChange: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof Controlled>;

/** The groups are listed under their kind with their member counts; ticking one reports the new set. */
export const ChoosesGroups: Story = {
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Approver groups" }));
    const body = within(document.body);
    await expect(await body.findByText("Groups this profile requires")).toBeInTheDocument();
    await expect(body.getByText("Organisation groups")).toBeInTheDocument();
    await expect(body.getByText("3 members")).toBeInTheDocument();
    await expect(body.getByText("0 members")).toBeInTheDocument();
    await userEvent.click(body.getByRole("checkbox", { name: "Approver groups: Programme panel" }));
    await expect(args.onChange).toHaveBeenLastCalledWith([{ kind: "required_group", id: "req-1" }]);
  },
};

/** A chosen group that is not offered stays listed so it can be cleared. */
export const GroupNoLongerOffered: Story = {
  args: { initial: [{ kind: "org_group", id: "group-gone" }] },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Approver groups" }));
    const body = within(document.body);
    await expect(await body.findByText("No longer offered")).toBeInTheDocument();
    await userEvent.click(body.getByRole("checkbox", { name: "Approver groups: group-gone" }));
    await expect(args.onChange).toHaveBeenLastCalledWith([]);
  },
};

export const DarkTheme: Story = { ...ChoosesGroups, globals: { theme: "dark" } };
