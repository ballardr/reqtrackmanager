import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import type { WorkflowApi } from "./api";
import { EditorHost } from "./EditorHost";
import type { WorkflowContent } from "./types";
import { WorkflowStructure } from "./WorkflowStructure";
import {
  buildActor, buildBlueprintContent, buildBpmnContent, buildContent, buildDetail, buildLane, fakeWorkflowApi, PROJECT_ID,
  WORKFLOW_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

interface HostArgs {
  content: WorkflowContent;
  editable: boolean;
  context?: string;
  /** The server stand-in, for a story that counts its calls; each story gets its own otherwise. */
  client?: WorkflowApi;
}

/** The lists over a real editor, with a line that says whether anything is unsaved. */
function Host({ content, editable, context, client: given }: HostArgs) {
  const [own] = useState(() => fakeWorkflowApi());
  const client = given ?? own;
  return (
    <EditorHost client={client} scope={SCOPE} workflow={buildDetail({ content })}>
      {(editor, edited) => (
        <>
          <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
          <WorkflowStructure
            content={edited} editor={editor} editable={editable} client={client} scope={SCOPE} workflowId={WORKFLOW_ID}
            context={context}
          />
        </>
      )}
    </EditorHost>
  );
}

/** The pools, lanes, areas and stages a workflow's steps are placed by, edited in place. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/WorkflowStructure",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { content: buildBlueprintContent(), editable: true },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Host>;

async function choose(canvasElement: HTMLElement, menu: string, item: string) {
  await userEvent.click(within(canvasElement).getByRole("button", { name: menu }));
  await userEvent.click(within(document.body).getByRole("menuitem", { name: item }));
}

/** The records of a table, header excluded: a two-line table keeps each record in its own `tbody` (an element of its two rows). */
const tableRows = (canvasElement: HTMLElement, name: string) =>
  Array.from(within(canvasElement).getByRole("table", { name }).querySelectorAll<HTMLElement>("tbody"));

/** The first cell's name field of each record row of a table (a panel under a row has none). */
const names = (canvasElement: HTMLElement, name: string) =>
  within(within(canvasElement).getByRole("table", { name })).getAllByRole("textbox", { name: /name$/ }).map((box) => (box as HTMLInputElement).value);

export const ListsEveryKind: Story = {
  args: { content: buildBpmnContent({ stages: [{ id: "stage-1", name: "Arrive", position: 0 }] }), editable: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const lanes = within(canvas.getByRole("table", { name: "Pools and lanes" }));
    await expect(lanes.getAllByText("Clinic").length).toBeGreaterThan(0);
    await expect(lanes.getAllByText("Nurse").length).toBeGreaterThan(0);
    await expect(lanes.getAllByText("Laboratory").length).toBeGreaterThan(0);
    await expect(canvas.getByText(/^This workflow has no areas\./)).toBeInTheDocument();
    await expect(within(canvas.getByRole("table", { name: "Stages" })).getByText("Arrive")).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Add" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "New stage" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("textbox")).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /^Settings of/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /^Move / })).not.toBeInTheDocument();
  },
};

/** One Add menu holds Pool and Lane; each addition is made at once and its name is selected, so typing names it. */
export const AddsAPoolALaneAndAStage: Story = {
  args: { content: buildContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await choose(canvasElement, "Add", "Pool");
    const pool = await canvas.findByDisplayValue("Pool 1");
    await waitFor(() => expect(pool).toHaveFocus());
    await expect((pool as HTMLInputElement).selectionStart).toBe(0);
    await expect((pool as HTMLInputElement).selectionEnd).toBe("Pool 1".length);
    await userEvent.click(canvas.getByRole("button", { name: "New stage" }));
    const stage = await canvas.findByDisplayValue("Stage 1");
    await waitFor(() => expect(stage).toHaveFocus());
    await choose(canvasElement, "Add", "Lane");
    const lane = await canvas.findByDisplayValue("Lane 2");
    await waitFor(() => expect(lane).toHaveFocus());
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** An empty Areas names the five standard areas and offers them; once there are areas the menu offers them too. */
export const AddsAnAreaAndTheStandardAreas: Story = {
  args: { content: buildContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/Physical evidence, Customer actions, Frontstage actions, Backstage actions, Support processes/)).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "New area" }));
    const area = await canvas.findByDisplayValue("Area 1");
    await waitFor(() => expect(area).toHaveFocus());
    await expect(canvas.queryByRole("button", { name: "Add the standard areas" })).not.toBeInTheDocument();
    await choose(canvasElement, "Actions for areas", "Add the standard areas");
    await waitFor(() => expect(names(canvasElement, "Areas")).toHaveLength(6));
  },
};

/** The standard areas are added from the empty state itself. */
export const TheEmptyAreasOfferTheStandardAreas: Story = {
  args: { content: buildContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Add the standard areas" }));
    await waitFor(() => expect(names(canvasElement, "Areas")).toHaveLength(5));
    await expect(canvas.queryByText(/^This workflow has no areas\./)).not.toBeInTheDocument();
  },
};

/** A viewer who cannot edit is offered no standard areas. */
export const AReadOnlyEmptyAreasOffersNothing: Story = {
  args: { content: buildContent(), editable: false },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("button", { name: "Add the standard areas" })).not.toBeInTheDocument();
  },
};

/** Each table stops at a bounded width on a wide card, so no column stretches across it. */
export const TablesAreBounded: Story = {
  args: { content: buildBlueprintContent() },
  decorators: [(Story) => <div style={{ width: 1400 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    for (const [name, widest] of [["Pools and lanes", 62], ["Areas", 44], ["Stages", 32]] as const) {
      await expect(canvas.getByRole("table", { name }).getBoundingClientRect().width).toBeLessThanOrEqual(widest * rem + 1);
    }
  },
};

/** A pool is given lanes of its own and loses them when it is deleted. */
export const DeletingAPoolDeletesItsLanes: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await choose(canvasElement, "Actions for pool Clinic", "Delete pool");
    await waitFor(() => expect(canvas.queryByDisplayValue("Clinic")).not.toBeInTheDocument());
    await expect(canvas.queryByDisplayValue("Nurse")).not.toBeInTheDocument();
    await expect(canvas.getByDisplayValue("Laboratory")).toBeInTheDocument();
  },
};

/** A row's menu holds only what its own buttons do not: no Edit details, and Add lane for a pool. */
export const TheRowMenuHoldsOnlyAddAndDelete: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Actions for pool Clinic" }));
    await expect(within(await within(document.body).findByRole("menu")).getAllByRole("menuitem").map((m) => m.textContent?.trim())).toEqual(["Add lane", "Delete pool"]);
    await userEvent.keyboard("{Escape}");
    await userEvent.click(canvas.getByRole("button", { name: "Actions for lane Nurse" }));
    await expect(within(await within(document.body).findByRole("menu")).getAllByRole("menuitem").map((m) => m.textContent?.trim())).toEqual(["Delete lane"]);
  },
};

export const RenamesALane: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const name = canvas.getAllByRole("textbox", { name: "Lane name" })[0];
    await userEvent.clear(name);
    await userEvent.type(name, "Triage nurse");
    await userEvent.tab();
    await expect(await canvas.findByDisplayValue("Triage nurse")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** A name already used in the pool is refused with a message, and the list is unchanged. */
export const ADuplicateLaneNameIsRefused: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const name = canvas.getAllByRole("textbox", { name: "Lane name" })[0];
    await userEvent.clear(name);
    await userEvent.type(name, "Doctor");
    await userEvent.tab();
    await expect(await within(document.body).findByText(/already exists/)).toBeInTheDocument();
    await expect(canvas.getByText("No changes")).toBeInTheDocument();
  },
};

/** Opens a row's move menu from its grip and chooses a move. */
async function move(canvasElement: HTMLElement, row: string, item: string, table?: string) {
  const scope = table ? within(within(canvasElement).getByRole("table", { name: table })) : within(canvasElement);
  await userEvent.click(scope.getByRole("button", { name: `Move ${row}` }));
  await userEvent.click(within(document.body).getByRole("menuitem", { name: item }));
}

export const MovesAStage: Story = {
  args: { content: buildBlueprintContent() },
  play: async ({ canvasElement }) => {
    await move(canvasElement, "Arrive", "Move down");
    await waitFor(() => expect(names(canvasElement, "Stages")).toEqual(["Order", "Arrive", "Pay"]));
    await expect(await within(document.body).findByText("Moved stage Arrive.")).toBeInTheDocument();
  },
};

export const MovesAnArea: Story = {
  args: { content: buildBlueprintContent() },
  play: async ({ canvasElement }) => {
    const before = names(canvasElement, "Areas");
    await move(canvasElement, before[1], "Move up", "Areas");
    await waitFor(() => expect(names(canvasElement, "Areas").slice(0, 2)).toEqual([before[1], before[0]]));
  },
};

/** A lane moves among the lanes of its pool and a pool among the pools; neither is offered a place under another row. */
export const PoolsAndLanesMoveWithinTheirOwnGroup: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(names(canvasElement, "Pools and lanes")).toEqual(["Clinic", "Nurse", "Doctor", "Laboratory"]);
    await userEvent.click(canvas.getByRole("button", { name: "Move Doctor" }));
    const menu = within(await within(document.body).findByRole("menu"));
    await expect(menu.getAllByRole("menuitem").map((m) => m.textContent?.trim())).toEqual(["Move up"]);
    await userEvent.click(menu.getByRole("menuitem", { name: "Move up" }));
    await waitFor(() => expect(names(canvasElement, "Pools and lanes")).toEqual(["Clinic", "Doctor", "Nurse", "Laboratory"]));
    await move(canvasElement, "Laboratory", "Move up");
    await waitFor(() => expect(names(canvasElement, "Pools and lanes")).toEqual(["Laboratory", "Clinic", "Doctor", "Nurse"]));
  },
};

/** A workflow's only pool has no place to move to, so it has no grip; its lanes can reorder and keep theirs. */
export const TheOnlyPoolHasNoGrip: Story = {
  args: { content: buildBpmnContent({ lanes: [
    buildLane({ id: "pool-1", name: "Clinic", kind: "pool", position: 0 }),
    buildLane({ id: "lane-1", name: "Nurse", pool_id: "pool-1", position: 1 }),
    buildLane({ id: "lane-2", name: "Doctor", pool_id: "pool-1", position: 2 }),
  ] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: "Move Clinic" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Move Nurse" })).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Move Doctor" })).toBeInTheDocument();
    await choose(canvasElement, "Add", "Pool");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Move Clinic" })).toBeInTheDocument());
  },
};

/** With nothing to reorder anywhere (one pool with one lane, one stage), no grip is drawn and no empty column is left. */
export const NoGripWhereNothingMoves: Story = {
  args: { content: buildBpmnContent({
    lanes: [buildLane({ id: "pool-1", name: "Clinic", kind: "pool", position: 0 }), buildLane({ id: "lane-1", name: "Nurse", pool_id: "pool-1", position: 1 })],
    stages: [{ id: "stage-1", name: "Arrive", position: 0 }],
  }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: /^Move / })).not.toBeInTheDocument();
    for (const name of ["Pools and lanes", "Stages"]) {
      const table = within(canvas.getByRole("table", { name }));
      await expect(table.getAllByRole("columnheader").length).toBeGreaterThan(0);
      await expect(table.queryAllByRole("columnheader", { name: "" }).filter((h) => h.querySelector(".row-reorder__grip, .row-reorder__none"))).toHaveLength(0);
      await expect(canvasElement.querySelector(`table[aria-label="${name}"] .row-reorder__none`)).toBeNull();
    }
  },
};

export const UsesTheStandardAreas: Story = {
  args: { content: buildContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await choose(canvasElement, "Actions for areas", "Add the standard areas");
    const areas = within(await canvas.findByRole("table", { name: "Areas" }));
    await expect(areas.getAllByRole("textbox", { name: "Area name" })).toHaveLength(5);
    await expect(areas.getByRole("textbox", { name: "Line label of area Frontstage actions" })).toHaveValue("Line of interaction");
    await expect(areas.getByRole("checkbox", { name: "Line above area Frontstage actions" })).toBeChecked();
    await expect(areas.getByRole("checkbox", { name: "Line above area Physical evidence" })).not.toBeChecked();
  },
};

/** A lane's pool, area and actor are controls on its own row: no settings button, no panel under the row. */
export const ALaneIsEditedOnItsRow: Story = {
  args: { content: buildBpmnContent() },
  decorators: [(Story) => <div style={{ width: 1000 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: /^Settings of/ })).not.toBeInTheDocument();
    const lanes = within(canvas.getByRole("table", { name: "Pools and lanes" }));
    await expect(lanes.getByRole("combobox", { name: "Pool of lane Nurse" })).toHaveValue("pool-1");
    await expect(lanes.getByRole("combobox", { name: "Actor of lane Nurse" })).toBeInTheDocument();
    await expect(lanes.getByRole("combobox", { name: "Area of lane Nurse" })).toBeInTheDocument();
    await expect(lanes.getByRole("combobox", { name: "Actor of pool Clinic" })).toBeInTheDocument();
    await expect(lanes.queryByRole("combobox", { name: "Pool of pool Clinic" })).not.toBeInTheDocument();
    await expect(lanes.queryByRole("combobox", { name: "Area of pool Clinic" })).not.toBeInTheDocument();
    await expect(canvasElement.querySelector(".directory-table-details")).toBeNull();
  },
};

/** The Actor control is the row's second line, under Pool, and the controls keep a usable width. */
export const TheActorIsOnTheSecondLine: Story = {
  args: { content: buildBpmnContent() },
  decorators: [(Story) => <div style={{ width: 1000 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const lanes = within(within(canvasElement).getByRole("table", { name: "Pools and lanes" }));
    const pool = lanes.getByRole("combobox", { name: "Pool of lane Nurse" }).getBoundingClientRect();
    const actor = lanes.getByRole("combobox", { name: "Actor of lane Nurse" }).getBoundingClientRect();
    const area = lanes.getByRole("combobox", { name: "Area of lane Nurse" }).getBoundingClientRect();
    await expect(Math.abs(actor.left - pool.left)).toBeLessThan(2);
    await expect(actor.top).toBeGreaterThan(pool.bottom - 1);
    await expect(Math.abs(area.top - pool.top)).toBeLessThan(2);
    for (const box of [pool, actor, area]) await expect(box.width).toBeGreaterThan(100);
  },
};

/** A workflow with no pool is not offered a Pool choice, in the table or in the lane's dialog. */
export const NoPoolColumnWhileThereIsNoPool: Story = {
  args: { content: buildBpmnContent({ lanes: [buildLane({ id: "lane-1", name: "Nurse", position: 0 }), buildLane({ id: "lane-2", name: "Doctor", position: 1 })] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const lanes = within(canvas.getByRole("table", { name: "Pools and lanes" }));
    await expect(lanes.queryByRole("columnheader", { name: /^Pool/ })).not.toBeInTheDocument();
    await expect(lanes.queryByRole("combobox", { name: /^Pool of/ })).not.toBeInTheDocument();
    await expect(lanes.getByRole("combobox", { name: "Actor of lane Nurse" })).toBeInTheDocument();
    await choose(canvasElement, "Add", "Pool");
    await waitFor(() => expect(lanes.getByRole("combobox", { name: "Pool of lane Nurse" })).toBeInTheDocument());
  },
};

/** A lane moves to another pool, or to none, from its row, and takes the last place in its new group. */
export const ALaneIsMovedToAnotherPoolOrNone: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const lanes = within(canvas.getByRole("table", { name: "Pools and lanes" }));
    await userEvent.selectOptions(lanes.getByRole("combobox", { name: "Pool of lane Nurse" }), "");
    await waitFor(() => expect(names(canvasElement, "Pools and lanes")).toEqual(["Nurse", "Clinic", "Doctor", "Laboratory"]));
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
    await userEvent.selectOptions(lanes.getByRole("combobox", { name: "Pool of lane Nurse" }), "pool-2");
    await waitFor(() => expect(names(canvasElement, "Pools and lanes")).toEqual(["Clinic", "Doctor", "Laboratory", "Nurse"]));
  },
};

/** A lane cannot take a pool that already has a lane of its name; the row keeps its pool and a message says why. */
export const AMoveToAPoolWithTheSameNameIsRefused: Story = {
  args: { content: buildBpmnContent({ lanes: [
    buildLane({ id: "pool-1", name: "Clinic", kind: "pool", position: 0 }),
    buildLane({ id: "pool-2", name: "Laboratory", kind: "pool", position: 1 }),
    buildLane({ id: "lane-1", name: "Nurse", pool_id: "pool-1", position: 0 }),
    buildLane({ id: "lane-2", name: "Nurse", pool_id: "pool-2", position: 0 }),
  ] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const first = within(canvas.getByRole("table", { name: "Pools and lanes" })).getAllByRole("combobox", { name: "Pool of lane Nurse" })[0];
    await userEvent.selectOptions(first, "pool-2");
    await expect(await within(document.body).findByText(/already exists/)).toBeInTheDocument();
    await expect(canvas.getByText("No changes")).toBeInTheDocument();
  },
};

/** A viewer reads each lane's pool, area and actor as text. */
export const AViewerReadsTheLanes: Story = {
  args: { content: buildBlueprintContent(), editable: false },
  play: async ({ canvasElement }) => {
    const lanes = within(within(canvasElement).getByRole("table", { name: "Pools and lanes" }));
    await expect(lanes.queryByRole("combobox")).not.toBeInTheDocument();
    await expect(lanes.getAllByText("Physical evidence").length).toBeGreaterThan(0);
  },
};

/** An area is edited on its one row: no settings button, the label unavailable until a line is drawn, both edits saved. */
export const AnAreaIsEditedOnItsRow: Story = {
  args: { content: buildBlueprintContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: /^Settings of (area|stage)/ })).not.toBeInTheDocument();
    const areas = within(canvas.getByRole("table", { name: "Areas" }));
    const label = areas.getByRole("textbox", { name: "Line label of area Customer actions" });
    await expect(label).toBeDisabled();
    await userEvent.click(areas.getByRole("checkbox", { name: "Line above area Customer actions" }));
    await waitFor(() => expect(label).toBeEnabled());
    await userEvent.type(label, "Line of order{Enter}");
    await waitFor(() => expect(label).toHaveValue("Line of order"));
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
    await userEvent.click(areas.getByRole("checkbox", { name: "Line above area Customer actions" }));
    await waitFor(() => expect(label).toBeDisabled());
    await expect(label).toHaveValue("Line of order");
  },
};

/** The line of an area with a line but no label is a real state: the label is empty and the line stays on. */
export const AnUnlabelledLineStaysOn: Story = {
  args: { content: buildBlueprintContent() },
  play: async ({ canvasElement }) => {
    const areas = within(within(canvasElement).getByRole("table", { name: "Areas" }));
    const label = areas.getByRole("textbox", { name: "Line label of area Frontstage actions" });
    await userEvent.clear(label);
    await userEvent.tab();
    await waitFor(() => expect(label).toHaveValue(""));
    await expect(areas.getByRole("checkbox", { name: "Line above area Frontstage actions" })).toBeChecked();
  },
};

/** A viewer reads each area's line as text. */
export const AViewerReadsTheAreaLines: Story = {
  args: { content: buildBlueprintContent(), editable: false },
  play: async ({ canvasElement }) => {
    const areas = within(within(canvasElement).getByRole("table", { name: "Areas" }));
    await expect(areas.getByText("Line of interaction")).toBeInTheDocument();
    await expect(areas.queryByRole("checkbox")).not.toBeInTheDocument();
    await expect(areas.queryByRole("textbox")).not.toBeInTheDocument();
  },
};

/** The area controls keep a usable width and the table never scrolls sideways, at the widths a card can be given. */
const areasKeepTheirWidth = async (canvasElement: HTMLElement) => {
  const table = within(canvasElement).getByRole("table", { name: "Areas" });
  await expect(table.parentElement!.scrollWidth).toBeLessThanOrEqual(table.parentElement!.clientWidth + 1);
  for (const field of within(table).getAllByRole("textbox")) await expect(field.getBoundingClientRect().width).toBeGreaterThan(100);
};

/** One line down to 36rem of room. */
export const AreasInAMediumCard: Story = {
  args: { content: buildBlueprintContent() },
  decorators: [(Story) => <div style={{ width: 640 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    await areasKeepTheirWidth(canvasElement);
    const rows = within(within(canvasElement).getByRole("table", { name: "Areas" })).getAllByRole("row").slice(1);
    await expect(rows[0].getBoundingClientRect().height).toBeLessThan(60);
  },
};

/** Under 36rem each area stacks as a card with a caption on each field, and long text stays inside its cell. */
export const AreasInANarrowCard: Story = {
  args: {
    content: buildBlueprintContent({
      areas: buildBlueprintContent().areas.map((a) => ({ ...a, name: `${STRESS_TEXT.name} ${a.position}`, line_above: true, line_label: STRESS_TEXT.name })),
    }),
  },
  decorators: [(Story) => <div style={{ width: 360 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    await areasKeepTheirWidth(canvasElement);
    await expect(within(canvasElement).getAllByRole("textbox", { name: /^Line label of area/ })[0].closest("td")).toHaveAttribute("data-label", "Line label");
    for (const cell of within(canvasElement).getByRole("table", { name: "Areas" }).querySelectorAll("td")) {
      await expect(cell.scrollWidth).toBeLessThanOrEqual(cell.clientWidth + 1);
    }
  },
};

/** A lane's row names the record it stands for, and the choices are asked of the server once for the whole table. */
const countedClient = fakeWorkflowApi();
export const ALaneIsGivenAnActor: Story = {
  args: { content: buildBpmnContent(), client: countedClient },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const actor = canvas.getByRole("combobox", { name: "Actor of lane Nurse" });
    await waitFor(() => expect(actor).toBeEnabled());
    await userEvent.selectOptions(actor, "persona:persona-1");
    await expect(actor).toHaveValue("persona:persona-1");
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
    await expect(countedClient.actorOptions).toHaveBeenCalledTimes(1);
  },
};

/** A lane is placed in an area, or in a new one made by typing its name, from its row. */
export const ALaneIsPlacedInAnArea: Story = {
  args: { content: buildBlueprintContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const area = canvas.getByRole("combobox", { name: "Area of lane Physical evidence" });
    await expect(area).toHaveValue("Physical evidence");
    await userEvent.clear(area);
    await userEvent.type(area, "Back office");
    await userEvent.click(await within(document.body).findByRole("option", { name: 'Create "Back office"' }));
    await waitFor(() => expect(canvas.getByRole("combobox", { name: "Area of lane Physical evidence" })).toHaveValue("Back office"));
    await expect(within(canvas.getByRole("table", { name: "Areas" })).getByDisplayValue("Back office")).toBeInTheDocument();
  },
};

/** A lane sits under its pool on the pool's line, a pool folds its lanes away and a lane of no pool is at the root. */
export const DrawsLanesUnderTheirPoolAndFoldsThem: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const rows = () => tableRows(canvasElement, "Pools and lanes");
    await expect(rows()[0].querySelector(".tree-row__stem")).not.toBeNull();
    await expect(within(rows()[1]).getByRole("textbox", { name: "Lane name" })).toHaveValue("Nurse");
    const lines = rows()[1].querySelectorAll(".tree-row__line");
    await expect(lines).toHaveLength(1);
    await expect(lines[0]).not.toHaveClass("tree-row__line--end");
    await expect(rows()[2].querySelector(".tree-row__line")).toHaveClass("tree-row__line--end");
    await userEvent.click(canvas.getByRole("button", { name: "Hide the 2 lanes of pool Clinic" }));
    await expect(canvas.queryByDisplayValue("Nurse")).not.toBeInTheDocument();
    await expect(canvas.getByDisplayValue("Laboratory")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Show the 2 lanes of pool Clinic" }));
    await expect(canvas.getByDisplayValue("Nurse")).toBeInTheDocument();
  },
};

/**
 * The last lane's line ends on its branch, which meets the middle of its name field; each column starts at the same place
 * in every row, and the row's menu buttons stand in one column at its end.
 */
export const LinesAndColumnsAlignDownTheRows: Story = {
  args: { content: buildBpmnContent({ areas: buildBlueprintContent().areas, stages: buildBlueprintContent().stages }) },
  decorators: [(Story) => <div style={{ width: 1200 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const rows = tableRows(canvasElement, "Pools and lanes");
    const doctor = rows[2];
    const line = doctor.querySelector(".tree-row__line--end")!;
    const field = within(doctor).getByRole("textbox", { name: "Lane name" }).getBoundingClientRect();
    const branchY = line.getBoundingClientRect().top + parseFloat(getComputedStyle(line, "::after").top) + 0.5;
    await expect(Math.abs(branchY - (field.top + field.height / 2))).toBeLessThan(1.5);
    await expect(line.getBoundingClientRect().bottom - branchY).toBeLessThan(1.5);
    for (const label of ["Actor of", "Area of"]) {
      const lefts = rows.flatMap((row) => within(row).queryAllByRole("combobox", { name: new RegExp(`^${label}`) })).map((box) => box.getBoundingClientRect().left);
      await expect(Math.max(...lefts) - Math.min(...lefts)).toBeLessThan(1);
    }
    const buttons = rows.map((row) => within(row).getByRole("button", { name: /^Actions for/ }).getBoundingClientRect().left);
    await expect(Math.max(...buttons) - Math.min(...buttons)).toBeLessThan(1);
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      width={960}
      render={(long) => {
        const word = long ? STRESS_TEXT.word : "Pilot";
        const base = buildBlueprintContent();
        const content = buildContent({
          lanes: [
            buildLane({ id: "pool-1", name: word, kind: "pool" }),
            ...[1, 2].map((n) => buildLane({ id: `lane-${n}`, name: long ? `${STRESS_TEXT.name} ${n}` : `Lane ${n}`, pool_id: "pool-1", position: n, area_id: "area-1", actor: buildActor({ name: word }) })),
          ],
          areas: base.areas.map((a) => ({
            ...a, name: long ? `${STRESS_TEXT.name} ${a.position}` : a.name, line_above: true, line_label: long ? STRESS_TEXT.name : "Line",
          })),
          stages: base.stages.map((s) => ({ ...s, name: long ? `${STRESS_TEXT.name} ${s.position}` : s.name })),
          steps: [],
          flows: [],
        });
        return <Host content={content} editable context={long ? "of the long one" : "of the short one"} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

/** In the room the Configuration tab has beside its aside (44rem), a lane is still two lines with every control usable. */
export const PoolsAndLanesInTheRoomOfTheConfigurationTab: Story = {
  args: { content: buildBpmnContent() },
  decorators: [(Story) => <div style={{ width: 710 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table", { name: "Pools and lanes" });
    await expect(table.parentElement!.scrollWidth).toBeLessThanOrEqual(table.parentElement!.clientWidth + 1);
    const pool = within(table).getByRole("combobox", { name: "Pool of lane Nurse" }).getBoundingClientRect();
    const actor = within(table).getByRole("combobox", { name: "Actor of lane Nurse" }).getBoundingClientRect();
    await expect(actor.top).toBeGreaterThan(pool.bottom - 1);
    for (const box of [pool, actor, within(table).getByRole("combobox", { name: "Area of lane Nurse" }).getBoundingClientRect()]) await expect(box.width).toBeGreaterThan(100);
  },
};

/** Under 36rem of room a pool or lane stacks as a card with a caption on each field; the controls stay inside their cells. */
export const PoolsAndLanesInANarrowCard: Story = {
  args: { content: buildBlueprintContent({
    lanes: [
      buildLane({ id: "pool-1", name: STRESS_TEXT.name, kind: "pool", position: 0, actor: buildActor({ name: STRESS_TEXT.word }) }),
      buildLane({ id: "lane-1", name: STRESS_TEXT.name, pool_id: "pool-1", position: 1, area_id: "area-1", actor: buildActor({ name: STRESS_TEXT.word }) }),
    ],
  }) },
  decorators: [(Story) => <div style={{ width: 400 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table", { name: "Pools and lanes" });
    await expect(table.parentElement!.scrollWidth).toBeLessThanOrEqual(table.parentElement!.clientWidth + 1);
    await expect(within(table).getAllByRole("combobox")[0].closest("td")).toHaveAttribute("data-label");
    for (const control of within(table).getAllByRole("combobox")) await expect(control.getBoundingClientRect().width).toBeGreaterThan(100);
    for (const cell of table.querySelectorAll("td")) await expect(cell.scrollWidth).toBeLessThanOrEqual(cell.clientWidth + 1);
  },
};

/** The Kind, Pool, Actor and Area columns can be hidden; the name cannot, and a hidden column's partner takes both lines. */
export const TheColumnChooserHidesColumns: Story = {
  args: { content: buildBpmnContent() },
  decorators: [(Story) => <div style={{ width: 1000 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = within(canvas.getByRole("table", { name: "Pools and lanes" }));
    await userEvent.click(canvas.getByRole("button", { name: /column/i }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    await expect(dialog.getByRole("checkbox", { name: "Name" })).toBeDisabled();
    await userEvent.click(dialog.getByRole("checkbox", { name: "Pool" }));
    await waitFor(() => expect(table.queryByRole("columnheader", { name: /^Pool/ })).not.toBeInTheDocument());
    const actor = table.getAllByRole("combobox", { name: "Actor of lane Nurse" })[0].getBoundingClientRect();
    await expect(actor.width).toBeGreaterThan(100);
    await userEvent.click(dialog.getByRole("checkbox", { name: "Area" }));
    await waitFor(() => expect(table.queryByRole("combobox", { name: /^Area of/ })).not.toBeInTheDocument());
  },
};
