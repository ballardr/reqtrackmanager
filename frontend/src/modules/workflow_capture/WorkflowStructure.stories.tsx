import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { EditorHost } from "./EditorHost";
import type { WorkflowContent } from "./types";
import { WorkflowStructure } from "./WorkflowStructure";
import {
  buildActor, buildBlueprintContent, buildBpmnContent, buildContent, buildDetail, buildLane, fakeWorkflowApi, PROJECT_ID,
  WORKFLOW_ID,
} from "./workflowFixtures";

/** The most room the actor's column may leave between a short actor link and the menu that follows it, in pixels. */
const ACTOR_COLUMN_SLACK = 240;

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

interface HostArgs {
  content: WorkflowContent;
  editable: boolean;
  context?: string;
}

/** The lists over a real editor, with a line that says whether anything is unsaved. */
function Host({ content, editable, context }: HostArgs) {
  const client = fakeWorkflowApi();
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

export const ListsEveryKind: Story = {
  args: { content: buildBpmnContent({ stages: [{ id: "stage-1", name: "Arrive", position: 0 }] }), editable: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const lanes = within(canvas.getByRole("list", { name: "Pools and lanes" }));
    await expect(lanes.getByText("Clinic")).toBeInTheDocument();
    await expect(lanes.getByText("Nurse")).toBeInTheDocument();
    await expect(lanes.getByText("Laboratory")).toBeInTheDocument();
    await expect(canvas.getByText("This workflow has no areas.")).toBeInTheDocument();
    await expect(within(canvas.getByRole("list", { name: "Stages" })).getByText("Arrive")).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Add" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "New stage" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("textbox")).not.toBeInTheDocument();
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

/** The five standard areas are a row of the Areas menu, beside the one New area button. */
export const AddsAnAreaAndTheStandardAreas: Story = {
  args: { content: buildContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: "Use the standard areas" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "New area" }));
    const area = await canvas.findByDisplayValue("Area 1");
    await waitFor(() => expect(area).toHaveFocus());
    await choose(canvasElement, "Actions for areas", "Use the standard areas");
    await waitFor(() => expect(within(canvas.getByRole("list", { name: "Areas" })).getAllByRole("textbox")).toHaveLength(6));
  },
};

/** A list and its name fields stop at a bounded width on a wide card, so no field stretches across it. */
export const NamesAndListsAreBounded: Story = {
  args: { content: buildBlueprintContent() },
  decorators: [(Story) => <div style={{ width: 1200 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    for (const name of ["Pools and lanes", "Areas", "Stages"]) {
      const list = canvas.getByRole("list", { name });
      await expect(list.getBoundingClientRect().width).toBeLessThanOrEqual(44 * rem + 1);
      for (const box of within(list).getAllByRole("textbox")) await expect(box.getBoundingClientRect().width).toBeLessThanOrEqual(18 * rem + 1);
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
async function move(canvasElement: HTMLElement, row: string, item: string, list?: string) {
  const scope = list ? within(within(canvasElement).getByRole("list", { name: list })) : within(canvasElement);
  await userEvent.click(scope.getByRole("button", { name: `Move ${row}` }));
  await userEvent.click(within(document.body).getByRole("menuitem", { name: item }));
}

const names = (canvasElement: HTMLElement, list: string) =>
  within(within(canvasElement).getByRole("list", { name: list })).getAllByRole("textbox").map((box) => (box as HTMLInputElement).value);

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
    const laneNames = () => within(canvas.getByRole("list", { name: "Pools and lanes" })).getAllByRole("textbox").map((box) => (box as HTMLInputElement).value);
    await expect(laneNames()).toEqual(["Clinic", "Nurse", "Doctor", "Laboratory"]);
    await userEvent.click(canvas.getByRole("button", { name: "Move Doctor" }));
    const menu = within(await within(document.body).findByRole("menu"));
    await expect(menu.getAllByRole("menuitem").map((m) => m.textContent?.trim())).toEqual(["Move up"]);
    await userEvent.click(menu.getByRole("menuitem", { name: "Move up" }));
    await waitFor(() => expect(laneNames()).toEqual(["Clinic", "Doctor", "Nurse", "Laboratory"]));
    await move(canvasElement, "Laboratory", "Move up");
    await waitFor(() => expect(laneNames()).toEqual(["Laboratory", "Clinic", "Doctor", "Nurse"]));
  },
};

export const UsesTheStandardAreas: Story = {
  args: { content: buildContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await choose(canvasElement, "Actions for areas", "Use the standard areas");
    const areas = within(await canvas.findByRole("list", { name: "Areas" }));
    await expect(areas.getAllByRole("textbox")).toHaveLength(5);
    await expect(areas.getByText("Line above: Line of interaction")).toBeInTheDocument();
  },
};

/** A lane's details name the record it stands for. */
export const ALaneIsGivenAnActor: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await choose(canvasElement, "Actions for lane Nurse", "Edit details");
    const actor = await canvas.findByRole("combobox", { name: "Actor" });
    await waitFor(() => expect(actor).toBeEnabled());
    await userEvent.selectOptions(actor, "persona:persona-1");
    await expect((await within(canvas.getByRole("list", { name: "Pools and lanes" })).findAllByText(/Persona: .*Field pilot/)).length).toBeGreaterThan(0);
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

export const ALaneIsPlacedInAnArea: Story = {
  args: { content: buildBlueprintContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Actions for lane Physical evidence" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Edit details" }));
    const area = await canvas.findByRole("combobox", { name: "Area" });
    await expect(area).toHaveValue("Physical evidence");
  },
};

/** A lane sits under its pool on the pool's line, a pool folds its lanes away and a lane of no pool is at the root. */
export const DrawsLanesUnderTheirPoolAndFoldsThem: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const list = within(canvas.getByRole("list", { name: "Pools and lanes" }));
    await expect(list.getAllByRole("listitem")[0].querySelector(".tree-row__stem")).not.toBeNull();
    const nurse = within(list.getAllByRole("listitem")[1]).getByRole("textbox", { name: "Lane name" });
    await expect(nurse).toHaveValue("Nurse");
    const lines = list.getAllByRole("listitem")[1].querySelectorAll(".tree-row__line");
    await expect(lines).toHaveLength(1);
    await expect(lines[0]).not.toHaveClass("tree-row__line--end");
    const doctorLine = list.getAllByRole("listitem")[2].querySelector(".tree-row__line");
    await expect(doctorLine).toHaveClass("tree-row__line--end");
    await userEvent.click(canvas.getByRole("button", { name: "Hide the 2 lanes of pool Clinic" }));
    await expect(list.queryByDisplayValue("Nurse")).not.toBeInTheDocument();
    await expect(list.getByDisplayValue("Laboratory")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Show the 2 lanes of pool Clinic" }));
    await expect(list.getByDisplayValue("Nurse")).toBeInTheDocument();
  },
};

/** A pool's details open under it with the line of its lanes passing behind them. */
export const TheLineRunsPastAPoolsOpenDetails: Story = {
  args: { content: buildBpmnContent() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await choose(canvasElement, "Actions for pool Clinic", "Edit details");
    const item = within(canvas.getByRole("list", { name: "Pools and lanes" })).getAllByRole("listitem")[0];
    await expect(item.querySelector(".tree-row--details .tree-row__stem")).not.toBeNull();
  },
};

/** The distance from a control's right edge to the left edge of the actions menu that follows it. */
const gapAfter = (control: Element, menu: Element) => menu.getBoundingClientRect().left - control.getBoundingClientRect().right;

/**
 * The last lane's line ends on its branch, which meets the middle of its name field; every row's actions menu follows
 * its controls and the menus of a list stand in one column.
 */
export const LinesAndMenusSitBesideTheControls: Story = {
  args: { content: buildBpmnContent({ areas: buildBlueprintContent().areas, stages: buildBlueprintContent().stages }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await choose(canvasElement, "Actions for lane Doctor", "Edit details");
    const items = within(canvas.getByRole("list", { name: "Pools and lanes" })).getAllByRole("listitem");
    const doctor = items[2];
    const line = doctor.querySelector(".tree-row__line--end")!;
    const field = within(doctor as HTMLElement).getByRole("textbox", { name: "Lane name" }).getBoundingClientRect();
    const branchY = line.getBoundingClientRect().top + parseFloat(getComputedStyle(line, "::after").top) + 0.5;
    await expect(Math.abs(branchY - (field.top + field.height / 2))).toBeLessThan(1.5);
    await expect(line.getBoundingClientRect().bottom - branchY).toBeLessThan(1.5);
    const lefts: number[] = [];
    for (const item of items) {
      const name = item.querySelector("input")!;
      const menu = within(item as HTMLElement).getByRole("button", { name: /^Actions for/ });
      await expect(gapAfter(name, menu)).toBeGreaterThanOrEqual(0);
      await expect(gapAfter(name, menu)).toBeLessThan(16);
      lefts.push(menu.getBoundingClientRect().left);
    }
    await expect(Math.max(...lefts) - Math.min(...lefts)).toBeLessThan(1);
    for (const [label, kind] of [["Areas", "area"], ["Stages", "stage"]] as const) {
      const rows = within(canvas.getByRole("list", { name: label })).queryAllByRole("listitem");
      for (const row of rows) {
        await expect(gapAfter(row.querySelector("input")!, within(row as HTMLElement).getByRole("button", { name: new RegExp(`^Actions for ${kind}`) }))).toBeLessThan(16);
      }
    }
  },
};

/** With an actor on a lane every row keeps the actor's column, and the menu follows it in one column. */
export const ActorsKeepTheMenusInOneColumn: Story = {
  args: {
    content: buildContent({
      lanes: [
        buildLane({ id: "pool-1", name: "Clinic", kind: "pool" }),
        buildLane({ id: "lane-1", name: "Nurse", pool_id: "pool-1", position: 1, actor: buildActor({ name: "Field pilot" }) }),
        buildLane({ id: "lane-2", name: "Doctor", pool_id: "pool-1", position: 2 }),
      ],
      areas: [], stages: [], steps: [], flows: [],
    }),
  },
  play: async ({ canvasElement }) => {
    const items = within(within(canvasElement).getByRole("list", { name: "Pools and lanes" })).getAllByRole("listitem");
    const menus = items.map((item) => within(item as HTMLElement).getByRole("button", { name: /^Actions for/ }).getBoundingClientRect());
    await expect(Math.max(...menus.map((m) => m.left)) - Math.min(...menus.map((m) => m.left))).toBeLessThan(1);
    const link = within(items[1] as HTMLElement).getByRole("link", { name: /Persona: PER-001/ }).getBoundingClientRect();
    await expect(menus[1].left - link.right).toBeGreaterThanOrEqual(0);
    await expect(menus[1].left - link.right).toBeLessThan(ACTOR_COLUMN_SLACK);
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      width={640}
      render={(long) => {
        const word = long ? STRESS_TEXT.word : "Pilot";
        const base = buildBlueprintContent();
        const content = buildContent({
          lanes: [
            buildLane({ id: "pool-1", name: word, kind: "pool" }),
            ...[1, 2].map((n) => buildLane({ id: `lane-${n}`, name: long ? `${STRESS_TEXT.name} ${n}` : `Lane ${n}`, pool_id: "pool-1", position: n, actor: buildActor({ name: word }) })),
          ],
          areas: base.areas.map((a) => ({ ...a, name: long ? `${STRESS_TEXT.name} ${a.position}` : a.name })),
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
