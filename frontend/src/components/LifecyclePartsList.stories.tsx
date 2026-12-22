import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { buildPart, buildParts } from "../testing/lifecyclePartsFixtures";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { partKey } from "./lifecyclePartKey";
import { ApprovalPartsList, WithdrawalPartsList } from "./LifecyclePartsList";

const meta: Meta<typeof ApprovalPartsList> = {
  title: "Components/LifecyclePartsList",
  component: ApprovalPartsList,
  decorators: [(Story) => <div style={{ maxWidth: 560 }}><Story /></div>],
  args: { parts: buildParts() },
};
export default meta;

type Story = StoryObj<typeof ApprovalPartsList>;

/** Each part shows its code, title and move; a part another record uses says so. */
export const Approval: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("ELM-001")).toBeInTheDocument();
    await expect(canvas.getAllByText("Draft to Active")).toHaveLength(3);
    await expect(canvas.getByText("Also used by DGM-002")).toBeInTheDocument();
  },
};

/** The reason the caller may not move a part is shown on that part. */
export const ApprovalBlocked: Story = {
  args: { parts: [buildPart({ blocked: "Only an Architect (or admin/manager) may do this." })] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("alert")).toHaveTextContent("Only an Architect");
  },
};

/** Long titles stay inside their rows. */
export const LongText: Story = {
  render: () => (
    <TextStress
      width={560}
      render={(long) => (
        <ApprovalPartsList
          parts={[
            buildPart({ id: "a", title: stressText(long, "Gateway") }),
            buildPart({ id: "b", code: "ELM-002", title: stressText(long, "Broker", "word"), used_by: ["DGM-002"] }),
          ]}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

function WithdrawalHost() {
  const parts = buildParts().map((part) => (part.id === "e2" ? { ...part, state: "active", state_label: "Active", offered: false } : { ...part, state: "active", state_label: "Active" }));
  const [selected, setSelected] = useState<Set<string>>(new Set(parts.filter((p) => p.offered).map(partKey)));
  return <WithdrawalPartsList parts={parts} selected={selected} onChange={setSelected} />;
}

/** A withdrawal ticks the offered parts, lists the part another record uses as kept, and lets a part be unticked. */
export const Withdrawal: Story = {
  render: () => <WithdrawalHost />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const gateway = canvas.getByRole("checkbox", { name: "ELM-001 Gateway" });
    await expect(gateway).toBeChecked();
    await expect(canvas.queryByRole("checkbox", { name: /ELM-002/ })).not.toBeInTheDocument();
    await expect(canvas.getByText("ELM-002 is also used by DGM-002.")).toBeInTheDocument();
    await userEvent.click(gateway);
    await expect(gateway).not.toBeChecked();
  },
};
