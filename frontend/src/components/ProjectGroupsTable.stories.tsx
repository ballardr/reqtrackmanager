import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import type { ProjectGroup, ProjectMemberSource } from "../api/types";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { buildUser, withStatefulAuth } from "../testing/storybook-helpers";
import { ProjectGroupsTable, type ProjectGroupSortKey } from "./ProjectGroupsTable";
import { cycleSort, type SortState } from "./sortState";

const group = (over: Partial<ProjectGroup>): ProjectGroup => ({
  id: "g", name: "Group", roles: ["member"], member_user_ids: [], member_org_group_ids: [], member_source_project_ids: [],
  manager_count: 0, ...over,
});

// In the server's order for a Source sort, ascending: "By policy", "Direct", "Direct and by policy".
const GROUPS: ProjectGroup[] = [
  group({ id: "g-required", name: "Safety team", roles: ["stakeholder"], required_by: ["Safety critical"], added_directly: false }),
  group({ id: "g-own", name: "Own team", member_user_ids: ["u1", "u2"] }),
  group({ id: "g-both", name: "Review board", required_by: ["Regulated"], added_directly: true }),
];
const SOURCES: ProjectMemberSource[] = [
  { source_project_id: "p-auth", source_project_name: "Authentication", mirror_mode: "mirror_all", mirror_filter_role: null },
];

type Args = Parameters<typeof ProjectGroupsTable>[0];

function Sorting(args: Args) {
  const [sort, setSort] = useState<SortState<ProjectGroupSortKey> | null>(null);
  return <ProjectGroupsTable {...args} sort={sort} onSort={(key) => setSort((current) => cycleSort(current, key))} />;
}

const meta: Meta<typeof ProjectGroupsTable> = {
  title: "Components/ProjectGroupsTable",
  component: ProjectGroupsTable,
  decorators: [withStatefulAuth(buildUser())],
  args: {
    filtered: { sectionKey: "story", search: "", onSearchChange: fn(), searchPlaceholder: "Search by name" },
    narrowed: false, addButton: <button type="button" className="btn btn-primary">New group</button>,
    groups: GROUPS, memberSources: SOURCES, total: 4, sort: null, managerSourceCount: 2,
    onSort: fn(), onLoadMore: fn(), onOpenGroup: fn(), onToggleRole: fn(), onRemoveMemberSource: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof ProjectGroupsTable>;

const body = () => within(document.body);
const rowOf = (canvas: ReturnType<typeof within>, name: string) => canvas.getByText(name).closest("tr")!;

/** The Source column says why each row is on the project; a required group's card names what requires it, and its roles
 * are text. A group both added and required says both. */
export const SourcesNameWhatRequiresAGroup: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByText("Required")).toBeNull();
    await expect(within(rowOf(canvas, "Own team")).getByText("Direct")).toBeInTheDocument();
    await expect(within(rowOf(canvas, "Authentication")).getByText("Direct")).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Safety team's roles" })).toBeNull();

    await userEvent.hover(within(rowOf(canvas, "Safety team")).getByText("By policy"));
    await waitFor(async () => expect(body().getByRole("tooltip")).toHaveTextContent("Required by Safety critical."));
    await expect(body().getByRole("tooltip")).not.toHaveTextContent("added to the project directly");
    await userEvent.keyboard("{Escape}");

    await userEvent.click(within(rowOf(canvas, "Review board")).getByText("Direct and by policy"));
    await waitFor(async () => expect(body().getByRole("tooltip")).toHaveTextContent("Also added to the project directly."));
    await expect(body().getByRole("tooltip")).toHaveTextContent("Required by Regulated.");
  },
};

/** Under a Source sort the member-source rows, which are "Direct", stand where "Direct" falls among the groups. */
export const SourceSortPlacesMemberSources: Story = {
  render: (args) => <Sorting {...args} />,
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table", { name: "Groups" });
    const names = () => within(table).getAllByRole("row").slice(1).map((row) => within(row).getAllByRole("cell")[0].textContent);
    await userEvent.click(within(table).getByRole("button", { name: "Source" }));
    await expect(names()).toEqual(["Safety team", "Authentication", "Own team", "Review board"]);
  },
};

/** The Source column can be hidden from the column chooser; the name and the actions cannot. */
export const SourceCanBeHidden: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const chooser = within(await body().findByRole("dialog", { name: "Columns" }));
    await userEvent.click(chooser.getByRole("checkbox", { name: "Source" }));
    await expect(canvas.queryByRole("columnheader", { name: "Source" })).toBeNull();
    await userEvent.click(chooser.getByRole("checkbox", { name: "Source" }));
    await expect(canvas.getByRole("columnheader", { name: "Source" })).toBeInTheDocument();
  },
};

/** In a panel too narrow for every column the Name column keeps its floor and a Source phrase keeps its icon beside it;
 * the table scrolls instead of breaking names into fragments. */
export const NarrowPanelKeepsNamesReadable: Story = {
  decorators: [(Story) => <div style={{ width: 620 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const nameCell = canvas.getByText("Safety team").closest("td")!;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    await expect(nameCell.getBoundingClientRect().width).toBeGreaterThanOrEqual(12 * rem - 1);
    const trigger = canvas.getByText("By policy").closest<HTMLElement>(".source-trigger")!;
    const icon = trigger.querySelector("svg")!.getBoundingClientRect();
    const words = document.createRange();
    words.selectNodeContents(trigger.lastChild!);
    // The first line of the phrase is level with the icon, not under it.
    await expect(words.getClientRects()[0].top).toBeLessThan(icon.bottom);
  },
};

/** The icon beside a Source phrase keeps one size in every row, whether the phrase fits on one line or wraps. */
export const SourceIconKeepsItsSize: Story = {
  decorators: [(Story) => <div style={{ width: 620 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const widths = ["By policy", "Direct and by policy"].map(
      (text) => canvas.getByText(text).closest<HTMLElement>(".source-trigger")!.querySelector("svg")!.getBoundingClientRect().width,
    );
    await expect(widths[0]).toBeCloseTo(widths[1], 1);
    await expect(widths[0]).toBeCloseTo(14, 0);
  },
};

/** A member-source row cannot be opened: its name is plain text that says why on hover, and a group's name still opens. */
export const MemberSourceNameIsNotALink: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: "Authentication" })).toBeNull();
    await userEvent.hover(canvas.getByText("Authentication"));
    await waitFor(async () => expect(body().getByRole("tooltip")).toHaveTextContent("It has no page of its own here"));
    await userEvent.unhover(canvas.getByText("Authentication"));
    await userEvent.click(canvas.getByRole("button", { name: "Own team" }));
    await expect(args.onOpenGroup).toHaveBeenCalledWith("g-own");
  },
};

/** Long group, source project and requirement names keep every column and control in place. */
export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={900}
      render={(long) => (
        <ProjectGroupsTable
          {...args}
          groups={GROUPS.map((g) => ({ ...g, name: stressText(long, g.name), required_by: g.required_by?.map((n) => stressText(long, n)) }))}
          memberSources={SOURCES.map((s) => ({ ...s, source_project_name: stressText(long, s.source_project_name) }))}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
