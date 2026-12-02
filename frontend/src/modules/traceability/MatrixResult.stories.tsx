import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { ProjectContext } from "../../context/ProjectContextValue";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { withRouter } from "../../testing/storybook-helpers";
import { TextStress } from "../../testing/TextStress";
import { ChainTable, GridTable } from "./MatrixResult";
import { buildChain, buildGrid, RULE_PROJECT_ID } from "./ruleFixtures";

const meta: Meta<typeof ChainTable> = {
  title: "Modules/Traceability/MatrixResult",
  component: ChainTable,
  args: { view: buildChain(), projectId: RULE_PROJECT_ID },
  decorators: [withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof ChainTable>;

/** A gap reads as a missing link, while a record the viewer may not see is counted and not called missing. */
export const ChainShowsGapsAndUnseenRecords: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Missing link")).toBeInTheDocument();
    await expect(canvas.getByText("2 not shown")).toBeInTheDocument();
    await expect(canvas.getByText("Inherited")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /REQ-001/ })).toHaveAttribute("href", `/projects/${RULE_PROJECT_ID}/requirements/req-1`);
  },
};

/** The grid marks a linked pair and says when it is only carried over. */
export const GridMarksCarriedOverLinks: Story = {
  render: () => <GridTable view={buildGrid()} projectId={RULE_PROJECT_ID} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("img", { name: "Is verified by (inherited)" })).toBeInTheDocument();
    await expect(canvas.getByText("* Linked only through a carried-over link.")).toBeInTheDocument();
  },
};

/** Long titles stay inside their cells. */
export const LongText: Story = {
  render: () => <TextStress width={900} render={(long) => <ChainTable view={buildChain(stressText(long, "Respond within one second"))} projectId={RULE_PROJECT_ID} />} />,
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

/** Long titles in the grid stay inside their cells. */
export const GridLongText: Story = {
  render: () => (
    <TextStress
      width={900}
      render={(long) => {
        const view = buildGrid();
        return <GridTable view={{ ...view, rows: view.rows.map((row) => ({ ...row, title: stressText(long, row.title) })) }} projectId={RULE_PROJECT_ID} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

/**
 * A record of this project takes the project code the viewer sees elsewhere; one of another project keeps the code the
 * server qualified for it.
 */
export const CodesFollowTheViewersRule: Story = {
  render: () => {
    const view = buildChain();
    const other = view.rows[1][0].record!;
    view.rows[1][0] = { ...view.rows[1][0], record: { ...other, project_id: "p-other", code: "CHILD-REQ-002" } };
    return (
      <ProjectContext.Provider value={{ terminology: {}, projectCode: "ACME" }}>
        <ChainTable view={view} projectId={RULE_PROJECT_ID} />
      </ProjectContext.Provider>
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("link", { name: /^ACME-REQ-001 / })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /^CHILD-REQ-002 / })).toBeInTheDocument();
  },
};
