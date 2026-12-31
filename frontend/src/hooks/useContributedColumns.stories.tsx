import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, within } from "storybook/test";

import { api } from "../api/client";
import { DirectoryTable, type DirectoryColumn } from "../components/DirectoryTable";
import { buildRecordExtensions } from "../testing/recordExtensionsFixtures";
import { buildUser, withRouter, withStatefulAuth } from "../testing/storybook-helpers";
import { whenPresent } from "../testing/whenPresent";
import { useOptionalColumns } from "./useOptionalColumns";

interface Row { id: string; name: string; from_project_id?: string }
const ROWS: Row[] = [{ id: "req-1", name: "Respond quickly" }, { id: "req-2", name: "Encrypt at rest" }];
const COLUMNS: DirectoryColumn<Row>[] = [
  { key: "name", label: "Name", render: (row) => row.name },
  { key: "order", label: "Reorder", render: () => null },
];

/** A record list whose columns include the ones modules add for its records. */
function Host() {
  const shown = useOptionalColumns("story_records", COLUMNS, {
    empty: false, records: { projectId: "p-1", artefactType: "requirement", rows: ROWS, rowId: (row) => row.id },
  });
  return (
    <div className="stack">
      <div className="row">{shown.chooser}</div>
      <DirectoryTable ariaLabel="Records" columns={shown.columns} rows={ROWS} rowKey={(row) => row.id} emptyState={null} />
    </div>
  );
}

const meta: Meta<typeof Host> = {
  title: "Hooks/useContributedColumns",
  component: Host,
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/")],
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/enabled-modules")) return [{ module_key: "traceability" }];
      if (path.includes("/records/requirement/extensions")) return buildRecordExtensions();
      if (path.includes("/modules/traceability/status/requirement")) {
        return {
          artefact_type: "requirement", unevaluated_rules: [], cross_project_counting: null, links_left_out: false, total: 1,
          records: [
            { record_id: "req-1", code: "REQ-001", title: "Respond quickly", status: "excepted", highest_level: null, applicable: 1, unmet: 0, inherited: 0, excepted: 1 },
            { record_id: "req-2", code: "REQ-002", title: "Encrypt at rest", status: "not_applicable", highest_level: null, applicable: 0, unmet: 0, inherited: 0, excepted: 0 },
          ],
        };
      }
      throw new Error(`Unmocked GET: ${path}`);
    });
  },
};
export default meta;

type Story = StoryObj<typeof Host>;

/** A module's column is shown by default; a link column is offered and off until chosen. */
export const ModuleColumnShownLinkColumnOffered: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // A module's column and its cells are code imported when first needed, so the story waits for them to appear.
    await expect(await whenPresent(canvasElement, () => canvas.queryByRole("columnheader", { name: "Traceability" }))).toBeInTheDocument();
    await expect(await whenPresent(canvasElement, () => canvas.queryByText("Excepted"))).toBeInTheDocument();
    // A module's column is data, so it comes before the row's controls.
    await expect(canvas.getAllByRole("columnheader").map((header) => header.textContent)).toEqual(["Name", "Traceability", "Reorder"]);
    await expect(canvas.queryByRole("columnheader", { name: "Derives from" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Derives from" }));
    await expect(canvas.getByRole("link", { name: "REQ-009" })).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Traceability" }));
    await expect(canvas.queryByRole("columnheader", { name: "Traceability" })).not.toBeInTheDocument();
  },
};
