import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, userEvent, waitFor, within } from "storybook/test";

import { buildGrid, buildRecordColumns, failing, fakeRecordTables } from "../testing/recordTablesFixtures";
import { withProjectCode, withRouter } from "../testing/storybook-helpers";
import { stressText } from "../testing/stressFixtures";
import { RecordPickerDialog } from "./RecordPickerDialog";

const meta: Meta<typeof RecordPickerDialog> = {
  title: "Components/RecordPickerDialog",
  component: RecordPickerDialog,
  args: {
    projectId: "project-1", title: "Add records", types: [{ type: "requirement", label: "Requirements" }, { type: "pain_point", label: "Pain Points" }],
    saveLabel: (count: number) => `Add ${count} records`, onChoose: fn(), onCancel: fn(), tables: fakeRecordTables(),
  },
  decorators: [withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof RecordPickerDialog>;

const opened = async () => {
  const dialog = within(await screen.findByRole("dialog"));
  await dialog.findByRole("table", { name: "Records" });
  return dialog;
};

/** Records of several types are chosen in one visit; the choice is kept while another type is shown. */
export const SeveralTypesAtOnce: Story = {
  play: async ({ args }) => {
    const dialog = await opened();
    const [first] = buildGrid().rows;
    await expect(dialog.getByRole("button", { name: "Add 0 records" })).toBeDisabled();
    await userEvent.click(dialog.getByRole("checkbox", { name: new RegExp(first.code) }));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Record type" }), "pain_point");
    await waitFor(() => expect(args.tables!.grid).toHaveBeenCalledWith("project-1", "pain_point", expect.any(String)));
    await userEvent.click(dialog.getByRole("button", { name: "Add 1 records" }));
    await expect(args.onChoose).toHaveBeenCalledWith([expect.objectContaining({ type: "requirement", id: first.id, code: first.code })]);
  },
};

/** With one record to choose, another choice replaces the first. */
export const OneRecord: Story = {
  args: { multiple: false, saveLabel: () => "Choose" },
  play: async ({ args }) => {
    const dialog = await opened();
    const [first, second] = buildGrid().rows;
    await userEvent.click(dialog.getByRole("checkbox", { name: new RegExp(first.code) }));
    await userEvent.click(dialog.getByRole("checkbox", { name: new RegExp(second.code) }));
    await userEvent.click(dialog.getByRole("button", { name: "Choose" }));
    await expect(args.onChoose).toHaveBeenCalledWith([expect.objectContaining({ id: second.id })]);
  },
};

/** A record that is chosen already cannot be chosen again. */
export const AlreadyPresent: Story = {
  args: { present: new Set([`requirement:${buildGrid().rows[0].id}`]) },
  play: async () => {
    const dialog = await opened();
    await expect(dialog.getByRole("checkbox", { name: new RegExp(buildGrid().rows[0].code) })).toBeDisabled();
  },
};

export const LoadFailure: Story = {
  args: { tables: fakeRecordTables({ grid: failing("The server is unavailable.") }, buildRecordColumns()) },
  play: async () => expect(await screen.findByText("The server is unavailable.")).toBeInTheDocument(),
};

/** A long title is cut off in its cell and the dialog keeps its width. */
export const LongText: Story = {
  args: {
    tables: fakeRecordTables({
      grid: fn(async () => {
        const grid = buildGrid();
        return { ...grid, rows: grid.rows.map((row) => ({ ...row, cells: { ...row.cells, [grid.title_column]: stressText(true, "Title", "word") } })) };
      }),
    }),
  },
  play: async () => {
    await opened();
    const dialog = await screen.findByRole("dialog");
    await expect(dialog.scrollWidth).toBeLessThanOrEqual(dialog.clientWidth + 1);
  },
};

const [OWN_ROW, OTHER_ROW] = buildGrid().rows;
const OTHER_PROJECT = buildGrid({ rows: [OWN_ROW, { ...OTHER_ROW, code: "BETA-PNP-002", project_id: "project-2" }] });
const ENFORCED = buildGrid({ rows: [{ ...OWN_ROW, code: "ACME-PNP-001" }] });

/** An own record's code follows the record code rule; the server has qualified another project's. */
export const CodesFollowTheRecordCodeRule: Story = {
  decorators: [withProjectCode("ACME")],
  args: { tables: fakeRecordTables({ grid: fn(async () => OTHER_PROJECT) }) },
  play: async () => {
    const dialog = await opened();
    await expect(dialog.getByText("ACME-PNP-001")).toBeInTheDocument();
    await expect(dialog.getByText("BETA-PNP-002")).toBeInTheDocument();
  },
};

/** Where the organisation shows the project code everywhere the list arrives with it, and it is not repeated. */
export const EnforcedCodesAreNotRepeated: Story = {
  decorators: [withProjectCode("ACME", true)],
  args: { tables: fakeRecordTables({ grid: fn(async () => ENFORCED) }) },
  play: async () => {
    const dialog = await opened();
    await expect(dialog.getByText("ACME-PNP-001")).toBeInTheDocument();
  },
};
