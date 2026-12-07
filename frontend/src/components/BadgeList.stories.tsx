import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { Badge } from "./Badge";
import { BadgeList } from "./BadgeList";
import { CellText } from "./CellText";
import { DirectoryTable } from "./DirectoryTable";

const meta: Meta<typeof BadgeList> = { title: "Components/BadgeList", component: BadgeList };
export default meta;

type Story = StoryObj<typeof BadgeList>;

/** Badges share a row and keep their own shape. */
export const SeveralBadges: Story = {
  render: () => (
    <BadgeList>
      <Badge tone="info">Service</Badge>
      <Badge tone="warning">No responsible party</Badge>
    </BadgeList>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Service")).toBeInTheDocument();
    await expect(canvas.getByText("No responsible party")).toBeInTheDocument();
  },
};

/** No badges draw nothing, so a cell keeps the height of its name. */
export const NoBadgesDrawsNothing: Story = {
  render: () => <div data-testid="host"><BadgeList>{false}{null}</BadgeList></div>,
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByTestId("host")).toBeEmptyDOMElement();
  },
};

/** Five badges in a narrow cell wrap onto further lines under the name; the name keeps its own line and no badge is squeezed. */
export const LongText: Story = {
  render: () => (
    <TextStress
      width={420}
      render={(long) => (
        <DirectoryTable
          ariaLabel="Users"
          rows={[{ id: "1" }, { id: "2" }]}
          rowKey={(row) => row.id}
          columns={[
            {
              key: "name", label: "Name", minWidth: "10rem",
              render: () => (
                <div className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }} data-stress-row>
                  <CellText lines={2}>{stressText(long, "Build agent")}</CellText>
                  <BadgeList>
                    <Badge tone="info">Service</Badge>
                    <Badge tone="warning">No responsible party</Badge>
                    <Badge tone="warning">Administrator rights</Badge>
                    <Badge>{long ? "A badge with a long label of its own" : "Extra"}</Badge>
                    <Badge>Archived</Badge>
                  </BadgeList>
                </div>
              ),
            },
            { key: "role", label: "Role", render: () => "Member" },
          ]}
          emptyState={null}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
    for (const box of Array.from(canvasElement.querySelectorAll<HTMLElement>("[data-stress]"))) {
      for (const badge of Array.from(box.querySelectorAll<HTMLElement>(".badge-list__item"))) {
        await expect(badge.getBoundingClientRect().width).toBeGreaterThan(24);
      }
    }
  },
};
