import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { Tabs, tabPanelProps } from "../../components/Tabs";
import { api } from "../../api/client";
import { buildRecordColumns } from "../../testing/recordTablesFixtures";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { TextStress } from "../../testing/TextStress";
import { buildException, EXCEPTION_PROJECT_ID } from "./exceptionFixtures";
import { ExceptionsTab } from "./ExceptionsTab";
import type { TraceabilityException } from "./types";
import { DESKTOP_CONTENT_WIDTH, expectNameReadable } from "../../testing/listTitle";

const ROWS: TraceabilityException[] = [
  buildException(),
  buildException({
    id: "tex-2", unique_code: "TEX-002", title: "Exception awaiting a decision", status: "under_review", covers: false,
    no_cover_reason: "not_approved", expires_on: null, decided_at: null, decided_by_name: null,
  }),
];

function mockApis(rows: TraceabilityException[] = ROWS) {
  return spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/records/traceability_exception/columns")) return buildRecordColumns({ label: "Traceability exceptions" });
    if (path.split("?")[0].endsWith("/modules/traceability/exceptions")) return rows;
    if (path.endsWith(`/projects/${EXCEPTION_PROJECT_ID}`)) return { id: EXCEPTION_PROJECT_ID, organization_id: "org-1" };
    if (path.endsWith("/comments") || path.endsWith("/files")) return [];
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const TAB_STRIP = (
  <Tabs idPrefix="trace" tabs={[{ key: "coverage", label: "Coverage" }, { key: "exceptions", label: "Exceptions" }]} active="exceptions" onChange={fn()} />
);

const meta: Meta<typeof ExceptionsTab> = {
  title: "Modules/Traceability/ExceptionsTab",
  component: ExceptionsTab,
  args: { projectId: EXCEPTION_PROJECT_ID, title: "Traceability", tabs: TAB_STRIP, contentProps: tabPanelProps("trace", "exceptions") },
  decorators: [
    withStatefulAuth(buildUser({ id: "user-1", display_name: "Alex Morgan", ui_preferences: {} })),
    withRouter(`/projects/${EXCEPTION_PROJECT_ID}/modules/traceability/overview?view=exceptions`, "/projects/:projectId/modules/traceability/overview"),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ExceptionsTab>;

/** Each row shows its state apart from whether it covers the record and links to its page; a request starts here too. */
export const ListsExceptionsWithTheirCover: Story = {
  beforeEach: () => { mockApis(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Traceability exceptions" });
    const approved = within(within(table).getByRole("link", { name: "TEX-001" }).closest("tr")!);
    await expect(approved.getByText("Approved")).toBeInTheDocument();
    await expect(approved.getByText("Covering")).toBeInTheDocument();
    await expect(approved.getByText("SW-PERF-001 Respond within one second")).toBeInTheDocument();
    const waiting = within(within(table).getByRole("link", { name: "TEX-002" }).closest("tr")!);
    await expect(waiting.getByText("Under review")).toBeInTheDocument();
    await expect(waiting.getByText("Not approved")).toBeInTheDocument();
    await expect(within(table).getByRole("link", { name: "TEX-001" })).toHaveAttribute(
      "href", `/projects/${EXCEPTION_PROJECT_ID}/modules/traceability/exceptions/tex-1`,
    );
    // The list is the tab's panel, under the page's title and tab strip.
    await expect(canvas.getByRole("heading", { level: 1, name: "Traceability" })).toBeInTheDocument();
    await expect(within(canvas.getByRole("tabpanel", { name: "Exceptions" })).getByRole("table", { name: "Traceability exceptions" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "New exception" }));
    await expect(await within(document.body).findByRole("dialog", { name: "Request an exception" })).toBeInTheDocument();
  },
};

/** "Open only" asks the server for the exceptions awaiting a decision or in force. */
export const OpenOnlyIsAskedOfTheServer: Story = {
  beforeEach: () => { mockApis(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Traceability exceptions" });
    await userEvent.click(canvas.getByRole("checkbox", { name: "Open only" }));
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(
      `/api/v1/projects/${EXCEPTION_PROJECT_ID}/modules/traceability/exceptions?open_only=true`,
    ));
  },
};

export const Empty: Story = {
  beforeEach: () => { mockApis([]); },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("No traceability exceptions recorded for this project yet.")).toBeInTheDocument();
  },
};

/** A list that cannot be read says why, and the page's title and tabs stay. */
export const LoadFailureKeepsTheTabs: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.split("?")[0].endsWith("/modules/traceability/exceptions")) throw new Error("Not available.");
      if (path.endsWith("/records/traceability_exception/columns")) return buildRecordColumns({ label: "Traceability exceptions" });
      if (path.endsWith(`/projects/${EXCEPTION_PROJECT_ID}`)) return { id: EXCEPTION_PROJECT_ID, organization_id: "org-1" };
      throw new Error(`Unmocked GET: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/Not available|not enabled/)).toBeInTheDocument();
    await expect(canvas.getByRole("tab", { name: "Coverage" })).toBeInTheDocument();
    await expect(canvas.queryByRole("table", { name: "Traceability exceptions" })).not.toBeInTheDocument();
  },
};

/** Long and unbroken text in several cells of several rows leaves the table's shape unchanged. */
export const LongText: Story = {
  beforeEach: () => {
    // The first render reads the short rows, the second the long ones.
    let reads = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.split("?")[0].endsWith("/modules/traceability/exceptions")) {
        const long = reads++ > 0;
        return ROWS.map((row) => ({
          ...row,
          title: stressText(long, row.title),
          rule_name: stressText(long, row.rule_name, "word"),
          record: { ...row.record, label: stressText(long, row.record.label) },
        }));
      }
      if (path.endsWith("/records/traceability_exception/columns")) return buildRecordColumns({ label: "Traceability exceptions" });
      if (path.endsWith(`/projects/${EXCEPTION_PROJECT_ID}`)) return { id: EXCEPTION_PROJECT_ID, organization_id: "org-1" };
      throw new Error(`Unmocked GET: ${path}`);
    });
  },
  render: (args) => <TextStress width={1100} render={() => <ExceptionsTab {...args} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table", { name: "Traceability exceptions" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

/** On a desktop window the Title column keeps its floor width, so a long name is read over a few lines. */
export const LongNameStaysReadable: Story = {
  decorators: [(Story) => <div style={{ width: DESKTOP_CONTENT_WIDTH }}><Story /></div>],
  beforeEach: () => { mockApis(); },
  play: async ({ canvasElement }) => {
    await expectNameReadable(await within(canvasElement).findByRole("table", { name: "Traceability exceptions" }), "Title");
  },
};
