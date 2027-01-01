import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, waitFor, within } from "storybook/test";

import { api } from "../../../api/client";
import { withRouter, withToast } from "../../../testing/storybook-helpers";
import { expectStressStable, stressText } from "../../../testing/stressFixtures";
import { TextStress } from "../../../testing/TextStress";
import { ComparisonVersionsCard } from "./ComparisonVersionsCard";
import { buildVersionRow, COMPARISON_ID, mockComparisonReads, PROJECT_ID, RETURNED } from "./fixtures";

const meta: Meta<typeof ComparisonVersionsCard> = {
  title: "Modules/Decisions/Comparisons/ComparisonVersionsCard",
  component: ComparisonVersionsCard,
  args: { projectId: PROJECT_ID, comparisonId: COMPARISON_ID, reloadKey: 1 },
  decorators: [withRouter("/"), withToast()],
};
export default meta;

type Story = StoryObj<typeof ComparisonVersionsCard>;

export const LatestFirst: Story = {
  beforeEach: () => mockComparisonReads({ versions: [buildVersionRow({ version_number: 2, approved_at: "2027-01-25T09:00:00Z" }), buildVersionRow(RETURNED)] }),
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Versions" }));
    const rows = table.getAllByRole("row").slice(1);
    await expect(rows[0]).toHaveTextContent(/^Version 2Approved/);
    await expect(rows[1]).toHaveTextContent(/^Version 1Returned/);
    await expect(table.getByRole("link", { name: "Version 1" })).toHaveAttribute(
      "href", "/projects/project-1/modules/decisions/comparisons/comparison-1/versions/1",
    );
  },
};

export const NoConclusionNoCard: Story = {
  beforeEach: () => mockComparisonReads(),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    await expect(within(canvasElement).queryByRole("region")).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      const long = path.includes("/long/");
      return { total_count: 2, items: [2, 1].map((n) => buildVersionRow({
        version_number: n, recommended_options: [{ id: "option-1", label: stressText(long, "Managed queue", n === 1 ? "word" : "name") }],
        concluded_by_name: stressText(long, "Alex Morgan"),
      })) };
    });
  },
  render: () => <TextStress render={(long) => <ComparisonVersionsCard projectId="project-1" comparisonId={long ? "long" : "short"} reloadKey={1} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table")).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
