import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { BlueprintView } from "./BlueprintView";
import { lineOverlaps } from "./connectionSeparation";
import { EditorHost } from "./EditorHost";
import { expectEditorFits } from "./editorFits";
import type { LineNames, WorkflowContent } from "./types";
import type { ViewSelection } from "./viewSelection";
import {
  BLUEPRINT_MARKERS, buildBlueprintContent, buildDetail, buildStep, fakeWorkflowApi, mockSharedReads, PROJECT_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

/**
 * The grid's own long-text check: `expectStressStable` finds no grid in a blueprint, whose cells are laid out by
 * `blueprintLayout`. Every step, stage and lane name fits its box (text is cut by the layout, never by the box), and the
 * drawing is no wider with long text than with short text unless `widens` says connection words may grow a corridor.
 */
async function expectBlueprintStable(canvasElement: HTMLElement, widens = false): Promise<void> {
  const widthOf = (root: HTMLElement | null) => root?.querySelector<HTMLElement>(".blueprint")?.getBoundingClientRect().width ?? 0;
  const short = canvasElement.querySelector<HTMLElement>('[data-stress="short"]');
  const long = canvasElement.querySelector<HTMLElement>('[data-stress="long"]');
  if (!short || !long) throw new Error("expectBlueprintStable needs a story rendered with TextStress");
  for (const root of [short, long]) {
    const items = [...root.querySelectorAll<HTMLElement>(".blueprint__item")];
    await expect(items.length).toBeGreaterThan(0);
    const cut = items.filter((item) => item.scrollWidth > item.clientWidth + 1 || item.scrollHeight > item.clientHeight + 1);
    await expect(cut.map((item) => item.textContent), "text cut off by its box").toEqual([]);
  }
  if (!widens) await expect(widthOf(long)).toBe(widthOf(short));
}

interface HostArgs {
  content: WorkflowContent;
  editable: boolean;
  dirty: boolean;
  client?: ReturnType<typeof fakeWorkflowApi>;
  onExport: (format: "bpmn" | "svg" | "png") => void;
  selection: ViewSelection | null;
  requestedStepId?: string | null;
  onRequestClosed: () => void;
  lineNames?: LineNames;
}

/** The view over a real editor, keeping its own selection as the workflow page does. */
function Host({ content, editable, dirty, client = fakeWorkflowApi(), onExport, selection: first, requestedStepId, onRequestClosed, lineNames = "header" }: HostArgs) {
  const [selection, setSelection] = useState<ViewSelection | null>(first);
  const workflow = buildDetail({ content, line_names: lineNames });
  return (
    <EditorHost client={client} scope={SCOPE} workflow={workflow} editable={editable}>
      {(editor, edited) => (
        <>
          <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
          <BlueprintView
            content={edited} editor={editor} editable={editable} client={client} scope={SCOPE} workflow={workflow}
            codeOf={(code) => code} selection={selection} onSelect={setSelection} dirty={dirty} downloading={false}
            requestedStepId={requestedStepId} onRequestClosed={onRequestClosed}
            onExport={onExport}
          />
        </>
      )}
    </EditorHost>
  );
}

/** The Service blueprint tab: the grid of stages and lanes, full width, with an editor that opens on a clicked cell. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/BlueprintView",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  beforeEach: mockSharedReads,
  args: { content: buildBlueprintContent(), editable: true, dirty: false, onExport: fn(), selection: null, onRequestClosed: fn() },
  parameters: { a11y: { test: "error" }, layout: "fullscreen" },
};
export default meta;

type Story = StoryObj<typeof Host>;

export const ShowsTheGridWithItsMarkers: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const grid = within(await canvas.findByRole("group", { name: "Service blueprint" }));
    await expect(grid.getByRole("button", { name: /Take the order/ })).toHaveAccessibleName(/PAI-001/);
    await expect(grid.getByRole("button", { name: /Prepare the order.*fail point/ })).toBeInTheDocument();
    await expect(canvas.queryByRole("heading", { name: /Workflow settings/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("group", { name: "Visible views" })).not.toBeInTheDocument();
  },
};

/** The toolbar's controls, all in one row: Add, Export and the zoom controls, every button of one height. */
const toolbarControls = (canvasElement: HTMLElement) => {
  const bar = within(canvasElement).getByRole("toolbar", { name: "Service blueprint tools" });
  return within(bar).getAllByRole("button").map((button) => button.getBoundingClientRect());
};

/** Zoom out, the zoom level, zoom in and Fit sit on the toolbar with Add and Export, on one line and one button size. */
export const ZoomControlsShareTheToolbarWithAddAndExport: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const bar = await canvas.findByRole("toolbar", { name: "Service blueprint tools" });
    const names = within(bar).getAllByRole("button").map((button) => button.getAttribute("aria-label") ?? button.textContent);
    await expect(names).toEqual(["Add", "Export", "Zoom out", "Zoom 100%, reset to 100%", "Zoom in", "Fit to view"]);
    const rects = toolbarControls(canvasElement);
    await expect(new Set(rects.map((r) => Math.round(r.top))).size).toBe(1);
    await expect(new Set(rects.map((r) => Math.round(r.height))).size).toBe(1);
    await expect(canvas.queryByRole("group", { name: "Service blueprint" })?.previousElementSibling).toBeNull();
  },
};

/** At a narrow width the toolbar still holds its controls on one line, and with a step selected its extra control may wrap below. */
export const ToolbarIsOneLineWhenNarrow: Story = {
  decorators: [(Story) => <div style={{ width: 380 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("toolbar", { name: "Service blueprint tools" });
    const rects = toolbarControls(canvasElement);
    await expect(new Set(rects.map((r) => Math.round(r.top))).size).toBe(1);
  },
};

/** The grid zooms from the view: zooming out keeps the selection, and Fit shows the whole grid. */
export const ZoomsTheGridWithoutLosingTheSelection: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const grid = within(await canvas.findByRole("group", { name: "Service blueprint" }));
    await userEvent.click(grid.getByRole("button", { name: /Take the order/ }));
    await within(document.body).findByRole("dialog", { name: /^Edit step/ });
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(within(document.body).queryByRole("dialog", { name: /^Edit step/ })).not.toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Zoom out" }));
    await expect(canvas.getByRole("button", { name: "Zoom 80%, reset to 100%" })).toBeInTheDocument();
    await expect(grid.getByRole("button", { name: /Take the order/ })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(canvas.getByRole("button", { name: "Fit to view" }));
    await expect(grid.getByRole("button", { name: /Take the order/ })).toHaveAttribute("aria-pressed", "true");
  },
};

/** A step with no lane or stage in effect is on the grid, in the muted "No lane" row and "No stage" column, and nothing is listed apart. */
export const DrawsAStepWithNoLaneOrStageInTheImplicitRowAndColumn: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const grid = within(await canvas.findByRole("group", { name: "Service blueprint" }));
    await expect(grid.getByRole("button", { name: /Print a receipt.*no lane, no stage/ })).toBeInTheDocument();
    await expect(grid.getByRole("group", { name: /^No stage\./ })).toHaveAttribute("data-implicit", "stage");
    await expect(grid.getByRole("group", { name: /^No lane\./ })).toHaveAttribute("data-implicit", "lane");
    await expect(canvas.queryByRole("list", { name: "Steps not on the grid" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /^Place / })).not.toBeInTheDocument();
  },
};

/** The implicit row and column are not stored, so they cannot be selected, and they disappear once no step is in them. */
export const TheImplicitCellsAreOnlyDrawnWhileAStepIsInThem: Story = {
  args: { content: buildBlueprintContent({ steps: buildBlueprintContent().steps.filter((s) => s.id !== "step-5") }) },
  play: async ({ canvasElement }) => {
    const grid = within(await within(canvasElement).findByRole("group", { name: "Service blueprint" }));
    await expect(grid.queryByRole("group", { name: /^No stage\./ })).not.toBeInTheDocument();
    await expect(grid.queryByRole("group", { name: /^No lane\./ })).not.toBeInTheDocument();
  },
};

/** Arrow keys carry a step out of the implicit row, the first, and back into it; with nothing before it the step stays in the implicit cell. */
export const MovesAStepOutOfTheImplicitCellWithTheArrowKeys: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const step = await canvas.findByRole("button", { name: /Print a receipt/ });
    await userEvent.click(step);
    await within(document.body).findByRole("dialog", { name: /^Edit step/ });
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(step).toHaveFocus());
    await userEvent.keyboard("{ArrowDown}");
    await expect(canvas.getByRole("button", { name: /Print a receipt.*Physical evidence lane, no stage/ })).toBeInTheDocument();
    await userEvent.keyboard("{ArrowUp}");
    await expect(canvas.getByRole("button", { name: /Print a receipt.*no lane, no stage/ })).toBeInTheDocument();
    await expect(within(document.body).queryByText(/which it takes from the step before it/)).not.toBeInTheDocument();
  },
};

/** An unset lane takes the one of the step before it, so a step moved into the implicit row that follows a step in a lane stays in that lane, and says so. */
export const SaysWhereAStepIsDrawnWhenItTakesTheLaneOfTheStepBeforeIt: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const step = await canvas.findByRole("button", { name: /Prepare the order/ });
    await userEvent.click(step);
    await within(document.body).findByRole("dialog", { name: /^Edit step/ });
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(step).toHaveFocus());
    await userEvent.keyboard("{ArrowUp}{ArrowUp}{ArrowUp}{ArrowUp}");
    await expect(await within(document.body).findByText(/Prepare the order is drawn in the .* lane, which it takes from the step before it\./)).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: /Prepare the order.*Frontstage actions lane, Order stage/ })).toBeInTheDocument();
  },
};

/** A workflow with steps and neither lanes nor stages draws every step in the implicit cell, and Add stage and Add lane still create real ones. */
export const WorksBeforeAnyLaneOrStageIsSet: Story = {
  args: { content: buildBlueprintContent({ lanes: [], areas: [], stages: [] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const grid = within(await canvas.findByRole("group", { name: "Service blueprint" }));
    for (const name of ["Print a receipt", "Walk in", "Greet the customer", "Take the order", "Prepare the order"]) {
      await expect(grid.getByRole("button", { name: new RegExp(`${name}.*no lane, no stage`) })).toBeInTheDocument();
    }
    await userEvent.click(canvas.getByRole("button", { name: "Add" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Stage" }));
    await within(document.body).findByRole("dialog", { name: /^Edit stage/ });
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(grid.getByRole("button", { name: /^Stage Stage/ })).toBeInTheDocument());
    await expect(grid.getByRole("group", { name: /^No stage\./ })).toBeInTheDocument();
  },
};

export const AddsAStepALaneAndAStage: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    for (const [item, name] of [["Step", /New step/], ["Stage", "Stage Stage 4"], ["Lane", "Lane Lane 6"]] as const) {
      await userEvent.click(await canvas.findByRole("button", { name: "Add" }));
      await userEvent.click(await body.findByRole("menuitem", { name: item }));
      await waitFor(() => expect(canvas.getAllByRole("button", { name }).length).toBeGreaterThan(0));
    }
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

export const MovesAStepWithTheArrowKeys: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const step = await canvas.findByRole("button", { name: /Walk in/ });
    await userEvent.click(step);
    // The click opens the step's editor, which takes the focus; Escape returns it to the step.
    await within(document.body).findByRole("dialog", { name: /^Edit step/ });
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(step).toHaveFocus());
    await userEvent.keyboard("{ArrowRight}");
    await expect(canvas.getByRole("button", { name: /Walk in.*Order stage/ })).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** A step's editor holds its connections, so a connection from the step is made there. */
export const ConnectsFromTheSelectedStep: Story = {
  args: { selection: { kind: "step", id: "step-1" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Walk in/ }));
    const editor = within(await within(document.body).findByRole("dialog", { name: /^Edit step/ }));
    await userEvent.click(editor.getByRole("button", { name: "Add a step this one goes to" }));
    const goesTo = within(editor.getByRole("list", { name: /^Goes to/ }));
    await userEvent.selectOptions(goesTo.getAllByRole("combobox", { name: /^Step/ }).slice(-1)[0], "step-3");
    await userEvent.click(editor.getByRole("button", { name: "Save" }));
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** A click on a step, a lane or a stage opens its editor in a dialog; Escape closes it and returns the focus to that cell. */
export const AClickOpensTheEditorOnTheCell: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    const grid = within(await canvas.findByRole("group", { name: "Service blueprint" }));
    for (const [button, dialog, heading] of [
      [grid.getByRole("button", { name: /Take the order/ }), /^Edit step/, /STP-.*Take the order/],
      [grid.getAllByRole("button", { name: /^Lane / })[0], /^Edit lane/, /Lane/],
      [grid.getAllByRole("button", { name: /^Stage / })[0], /^Edit stage/, /Stage/],
    ] as const) {
      await userEvent.click(button);
      const editor = within(await body.findByRole("dialog", { name: dialog }));
      await expect(editor.getByRole("heading", { name: heading })).toBeInTheDocument();
      await userEvent.keyboard("{Escape}");
      await waitFor(() => expect(body.queryByRole("dialog", { name: dialog })).not.toBeInTheDocument());
      await waitFor(() => expect(button).toHaveFocus());
    }
  },
};

/** A lane's name is changed in its editor and drawn once the editor is saved. */
export const RenamesALaneInItsEditor: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    const grid = within(await canvas.findByRole("group", { name: "Service blueprint" }));
    await userEvent.click(grid.getAllByRole("button", { name: /^Lane / })[0]);
    const editor = within(await body.findByRole("dialog", { name: /^Edit lane/ }));
    const name = editor.getByRole("textbox", { name: /^Name/ });
    await userEvent.clear(name);
    await userEvent.type(name, "Front desk");
    await userEvent.click(editor.getByRole("button", { name: "Save" }));
    await expect(await grid.findByRole("button", { name: "Lane Front desk" })).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** An address that names a step opens its editor on the grid. */
export const ARequestedStepOpensItsEditor: Story = {
  args: { requestedStepId: "step-1" },
  play: async ({ args, canvasElement }) => {
    const body = within(document.body);
    await within(canvasElement).findByRole("group", { name: "Service blueprint" });
    const editor = within(await body.findByRole("dialog", { name: /^Edit step/ }));
    await userEvent.click(editor.getByRole("button", { name: "Close" }));
    await expect(args.onRequestClosed).toHaveBeenCalled();
  },
};

/** Files are those of the stored workflow, so unsaved changes disable them with the reason. */
export const ExportsPicturesOfTheStoredWorkflow: Story = {
  play: async ({ args, canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Export" }));
    await expect(body.queryByRole("menuitem", { name: /BPMN file/ })).not.toBeInTheDocument();
    await userEvent.click(await body.findByRole("menuitem", { name: "Export SVG picture" }));
    await expect(args.onExport).toHaveBeenCalledWith("svg");
  },
};

export const UnsavedChangesDisableTheFiles: Story = {
  args: { dirty: true },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Export" }));
    await expect(await within(document.body).findByRole("menuitem", { name: /Export SVG picture/ })).toBeDisabled();
  },
};

export const ReadOnly: Story = {
  args: { editable: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("group", { name: "Service blueprint" });
    await expect(canvas.queryByRole("button", { name: "Add" })).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={1100}
      render={(long) => {
        const base = buildBlueprintContent();
        const content = {
          ...base,
          stages: base.stages.map((s) => ({ ...s, name: long ? `${STRESS_TEXT.name} ${s.position}` : s.name })),
          steps: base.steps.map((s) => ({ ...s, name: long ? STRESS_TEXT.name : s.name })),
        };
        return <Host {...args} content={content} client={fakeWorkflowApi({ markers: async () => BLUEPRINT_MARKERS })} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectBlueprintStable(canvasElement);
  },
};

/** Long and unbroken text in a step, a lane and a stage does not widen the editor or push a field out of it. */
export const LongTextKeepsTheEditorWithinItsWidth: Story = {
  render: (args) => {
    const base = buildBlueprintContent();
    const content = {
      ...base,
      lanes: base.lanes.map((l) => ({ ...l, name: STRESS_TEXT.word })),
      stages: base.stages.map((s) => ({ ...s, name: STRESS_TEXT.word })),
      steps: base.steps.map((s) => ({ ...s, name: STRESS_TEXT.name })),
    };
    return <Host {...args} content={content} />;
  },
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    const grid = within(await within(canvasElement).findByRole("group", { name: "Service blueprint" }));
    // A name cut to fit its cell is read out in full as the description.
    await expect(grid.getAllByRole("button", { name: /^Stage / })[0]).toHaveAccessibleDescription(STRESS_TEXT.word);
    await expect(grid.getAllByRole("button", { name: /^Lane / })[0]).toHaveAccessibleDescription(STRESS_TEXT.word);
    for (const [button, dialog] of [
      [grid.getAllByRole("button", { name: /^Lane / })[0], /^Edit lane/],
      [grid.getAllByRole("button", { name: /^Stage / })[0], /^Edit stage/],
      [grid.getAllByRole("button", { name: /STP-001|STP-002/ })[0], /^Edit step/],
    ] as const) {
      await userEvent.click(button);
      const open = await body.findByRole("dialog", { name: dialog });
      await expectEditorFits(open);
      // The dialog takes focus and listens for Escape in an effect that runs after it is drawn; a key sent before then is lost.
      await waitFor(() => expect(open).toContainElement(document.activeElement as HTMLElement));
      await userEvent.keyboard("{Escape}");
      await waitFor(() => expect(body.queryByRole("dialog", { name: dialog })).not.toBeInTheDocument());
    }
  },
};

/** An editor opened before the frame that follows the closing of another keeps the focus, so Escape still closes it. */
export const AnEditorOpenedAtOnceAfterAnotherKeepsTheFocus: Story = {
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    const grid = within(await within(canvasElement).findByRole("group", { name: "Service blueprint" }));
    const lane = grid.getAllByRole("button", { name: /^Lane / })[0];
    await userEvent.click(lane);
    const first = await body.findByRole("dialog", { name: /^Edit lane/ });
    await waitFor(() => expect(first).toContainElement(document.activeElement as HTMLElement));
    // The frames asked for from here are held until the second editor is open, as on a busy page.
    const held: FrameRequestCallback[] = [];
    const frames = spyOn(window, "requestAnimationFrame").mockImplementation((run) => held.push(run));
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(first).not.toBeInTheDocument());
    await userEvent.click(grid.getAllByRole("button", { name: /^Stage / })[0]);
    const second = await body.findByRole("dialog", { name: /^Edit stage/ });
    await waitFor(() => expect(second).toContainElement(document.activeElement as HTMLElement));
    frames.mockRestore();
    for (const run of held) run(performance.now());
    await expect(second).toContainElement(document.activeElement as HTMLElement);
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(second).not.toBeInTheDocument());
  },
};

/** The text drawn for each of the three lines, read from the page. */
const lineNameText = (canvasElement: HTMLElement) => [...canvasElement.querySelectorAll<SVGTextElement>(".blueprint__line-name")];

/** By default the names of the lines are written at the left, in the header column, left aligned. */
export const LineNamesAreInTheHeaderColumn: Story = {
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("group", { name: "Service blueprint" });
    const names = lineNameText(canvasElement);
    await expect(names.map((n) => n.textContent)).toEqual(["Line of interaction", "Line of visibility", "Line of internal interaction"]);
    for (const name of names) {
      await expect(name.getAttribute("text-anchor")).toBe("start");
      await expect(name.querySelector("tspan")?.getAttribute("x")).toBe("6");
    }
  },
};

/** The setting moves the names to the right edge, right aligned, where the width of the grid ends. */
export const LineNamesAtTheRightEdge: Story = {
  args: { lineNames: "right" },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("group", { name: "Service blueprint" });
    const names = lineNameText(canvasElement);
    await expect(names).toHaveLength(3);
    for (const name of names) await expect(name.getAttribute("text-anchor")).toBe("end");
  },
};

/** The setting can leave the lines without names, which also gives the grid back the height the names took. */
export const LineNamesHidden: Story = {
  args: { lineNames: "hidden" },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("group", { name: "Service blueprint" });
    await expect(lineNameText(canvasElement)).toHaveLength(0);
    await expect(canvasElement.querySelectorAll(".blueprint__layer line[stroke-dasharray='8 5']")).toHaveLength(3);
  },
};

/** Crowded connections with words: backward, forward, between stacked steps and a loop; in the browser's own font none of the words meets a step or other words. */
const WORDED = buildBlueprintContent({
  flows: [
    { id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: "" },
    { id: "flow-2", source_step_id: "step-3", target_step_id: "step-4", flow_kind: "message", label: "Order slip" },
    { id: "flow-3", source_step_id: "step-4", target_step_id: "step-1", flow_kind: "failure", label: "The order is wrong and the customer leaves" },
    { id: "flow-4", source_step_id: "step-2", target_step_id: "step-3", flow_kind: "sequence", label: "Customer waits" },
    { id: "flow-5", source_step_id: "step-3", target_step_id: "step-3", flow_kind: "sequence", label: "Asks again" },
  ],
});

export const WordsOnConnectionsMeetNoStepAndNoOtherWords: Story = {
  args: { content: WORDED },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("group", { name: "Service blueprint" });
    const words = [...canvasElement.querySelectorAll<SVGTextElement>(".blueprint__layer:last-of-type text")];
    await expect(words.map((w) => w.textContent).join("|")).toContain("Order slip");
    const steps = [...canvasElement.querySelectorAll<HTMLElement>("[data-element^='step:']")].map((s) => s.getBoundingClientRect());
    const meets = (a: DOMRect, b: DOMRect) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
    const boxes = words.map((w) => w.getBoundingClientRect());
    boxes.forEach((box, index) => {
      steps.forEach((step) => { if (meets(box, step)) throw new Error(`The words "${words[index].textContent}" meet a step.`); });
      boxes.forEach((other, next) => { if (next !== index && meets(box, other)) throw new Error(`The words "${words[index].textContent}" meet "${words[next].textContent}".`); });
    });
  },
};

/** A connection with long words keeps the grid's shape: the words wrap to three lines at most and a cut text shows its whole text. */
export const LongConnectionText: Story = {
  render: (args) => (
    <TextStress
      width={1100}
      render={(long) => {
        const base = buildBlueprintContent();
        const content = {
          ...base,
          flows: [
            { id: "flow-1", source_step_id: "step-1", target_step_id: "step-3", flow_kind: "failure" as const, label: long ? STRESS_TEXT.name : "Declined" },
            ...base.flows.filter((flow) => flow.id !== "flow-1"),
          ],
        };
        return <Host {...args} content={content} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectBlueprintStable(canvasElement, true);
    const long = canvasElement.querySelector<HTMLElement>('[data-stress="long"]') as HTMLElement;
    const words = [...long.querySelectorAll<SVGTextElement>(".blueprint__layer text")].filter((text) => text.querySelector("title"));
    await expect(words).toHaveLength(1);
    await expect(words[0].querySelectorAll("tspan")).toHaveLength(3);
    await expect(words[0].querySelector("title")?.textContent).toBe(STRESS_TEXT.name);
    await expect(words[0].textContent).toContain("…");
  },
};

/** Connections in both directions between steps, and a step that three connections reach and two leave. */
const BOTH_WAYS = (routing: "merge" | "separate", name = "") => buildBlueprintContent({
  connection_routing: routing,
  steps: buildBlueprintContent().steps.filter((step) => step.id !== "step-5").map((step) => (name ? { ...step, name } : step)),
  flows: [
    { id: "flow-1", source_step_id: "step-2", target_step_id: "step-3", flow_kind: "sequence", label: "" },
    { id: "flow-2", source_step_id: "step-3", target_step_id: "step-2", flow_kind: "sequence", label: "" },
    { id: "flow-3", source_step_id: "step-1", target_step_id: "step-3", flow_kind: "sequence", label: "" },
    { id: "flow-4", source_step_id: "step-3", target_step_id: "step-4", flow_kind: "sequence", label: "" },
    { id: "flow-5", source_step_id: "step-4", target_step_id: "step-3", flow_kind: "sequence", label: "" },
    { id: "flow-6", source_step_id: "step-2", target_step_id: "step-4", flow_kind: "sequence", label: "" },
  ],
});

/** The connections as drawn, read back from the rendered lines, with the steps each joins. */
const drawnConnections = (canvasElement: HTMLElement, content: WorkflowContent) => {
  const lines = [...canvasElement.querySelectorAll<SVGPolylineElement>(".blueprint__layer polyline")];
  return lines.map((line, index) => ({
    id: content.flows[index].id, source: content.flows[index].source_step_id, target: content.flows[index].target_step_id,
    points: (line.getAttribute("points") ?? "").split(" ").map((pair) => pair.split(",").map(Number) as [number, number]),
  }));
};

/** Two connections in opposite directions never run along one line, and under Separate no two connections do, as drawn. */
export const SeparateRoutingDrawsNoTwoConnectionsAlongOneLine: Story = {
  args: { content: BOTH_WAYS("separate") },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("group", { name: "Service blueprint" });
    const drawn = drawnConnections(canvasElement, BOTH_WAYS("separate"));
    await expect(drawn).toHaveLength(6);
    await expect(lineOverlaps(drawn, "separate")).toEqual([]);
  },
};

/** Under Merge, connections that share a step may share a stretch, but opposite connections still never do. */
export const MergeRoutingKeepsOppositeConnectionsApart: Story = {
  args: { content: BOTH_WAYS("merge") },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("group", { name: "Service blueprint" });
    const drawn = drawnConnections(canvasElement, BOTH_WAYS("merge"));
    await expect(lineOverlaps(drawn, "merge")).toEqual([]);
  },
};

/** Long step names with connections in both directions keep the grid's shape. */
export const LongTextWithConnectionsInBothDirections: Story = {
  render: (args) => (
    <TextStress
      width={1100}
      render={(long) => (
        <Host {...args} content={BOTH_WAYS("separate", long ? STRESS_TEXT.name : "")} />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectBlueprintStable(canvasElement, true);
  },
};

/** A blueprint with six steps that have two child steps each, so their markers sit close together. */
const manyParents = () => {
  const base = buildBlueprintContent();
  const parents = base.steps.filter((step) => step.parent_step_id === null).slice(0, 5);
  const children = parents.flatMap((parent) => [0, 1].map((position) => buildStep({
    id: `${parent.id}-child-${position}`, unique_code: `STP-9${parents.indexOf(parent)}${position}`, name: `Child ${position} of ${parent.name}`,
    parent_step_id: parent.id, position, lane_id: null,
  })));
  return { ...base, steps: [...base.steps, ...children] };
};

/** The rectangle of every child step marker on screen. */
const markerRects = (canvasElement: HTMLElement) => [...canvasElement.querySelectorAll<HTMLElement>(".child-peek__trigger")].map((marker) => marker.getBoundingClientRect());

/** Zooms the grid out with the toolbar until the zoom button reads `percent`. */
const zoomOutTo = async (canvasElement: HTMLElement, percent: number) => {
  const canvas = within(canvasElement);
  for (let guard = 0; guard < 12 && !canvas.queryByRole("button", { name: `Zoom ${percent}%, reset to 100%` }); guard += 1) {
    await userEvent.click(canvas.getByRole("button", { name: "Zoom out" }));
  }
  await canvas.findByRole("button", { name: `Zoom ${percent}%, reset to 100%` });
};

/** The marker shrinks as the grid zooms out, never above its step's size, and is not offered below 40 per cent. */
export const TheChildStepMarkerShrinksThenIsNotOffered: Story = {
  args: { content: manyParents() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const markers = () => canvasElement.querySelectorAll<HTMLElement>(".child-peek__trigger");
    await canvas.findByRole("group", { name: "Service blueprint" });
    await waitFor(() => expect(markers().length).toBe(5));
    const full = markers()[0].getBoundingClientRect().height;
    // Zoom 80%: smaller than full size on screen and still offered.
    await zoomOutTo(canvasElement, 80);
    await expect(markers()[0].getBoundingClientRect().height).toBeLessThan(full);
    // Just above the hiding zoom (41 per cent) the marker is at its minimum, clickable, and smaller than the step it is on.
    await zoomOutTo(canvasElement, 41);
    await expect(markers().length).toBe(5);
    const rects = markerRects(canvasElement);
    for (const marker of rects) await expect(marker.height).toBeGreaterThanOrEqual(11);
    const steps = [...canvasElement.querySelectorAll<HTMLElement>(".blueprint__step")].map((card) => card.getBoundingClientRect());
    const shortest = Math.min(...steps.map((rect) => rect.height));
    for (const marker of rects) await expect(marker.height).toBeLessThan(shortest);
    // No marker covers another.
    for (const [index, a] of rects.entries()) {
      for (const b of rects.slice(index + 1)) {
        const apart = a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top;
        await expect(apart).toBe(true);
      }
    }
    // Below 40 per cent no marker is offered; the step is still there and opens its editor.
    await userEvent.click(canvas.getByRole("button", { name: "Zoom out" }));
    await waitFor(() => expect(markers().length).toBe(0));
    await expect(canvas.getAllByRole("button", { name: /^STP-/ }).length).toBeGreaterThan(0);
    // Zooming back in offers them again.
    await userEvent.click(canvas.getByRole("button", { name: "Zoom in" }));
    await waitFor(() => expect(markers().length).toBe(5));
    // At 200 per cent the marker is back at full size and still clear of its neighbours.
    for (let guard = 0; guard < 12 && !canvas.queryByRole("button", { name: "Zoom 200%, reset to 100%" }); guard += 1) {
      await userEvent.click(canvas.getByRole("button", { name: "Zoom in" }));
    }
    await canvas.findByRole("button", { name: "Zoom 200%, reset to 100%" });
    await expect(markers()[0].getBoundingClientRect().height).toBeCloseTo(full, 0);
    const wide = markerRects(canvasElement);
    for (const [index, a] of wide.entries()) {
      for (const b of wide.slice(index + 1)) {
        await expect(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top).toBe(true);
      }
    }
  },
};

/** A step with child steps carries a peek control on the corner of its card; its rows open a child step, and there is no drill-in. */
export const AStepWithChildStepsCarriesAPeek: Story = {
  args: {
    content: (() => {
      const base = buildBlueprintContent();
      return {
        ...base,
        steps: [
          ...base.steps,
          buildStep({ id: "step-6", unique_code: "STP-006", name: "Write the order", parent_step_id: "step-3", position: 0, lane_id: null }),
          buildStep({ id: "step-7", unique_code: "STP-007", name: "Confirm the order", parent_step_id: "step-3", position: 1, lane_id: null }),
        ],
      };
    })(),
  },
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    const grid = within(await within(canvasElement).findByRole("group", { name: "Service blueprint" }));
    const peek = grid.getByRole("button", { name: /^Show 2 child steps of / });
    await userEvent.hover(peek);
    await expect(await body.findByRole("tooltip")).toBeInTheDocument();
    await userEvent.click(peek);
    const list = await body.findByRole("dialog", { name: /^Child steps of / });
    await expect(within(list).queryByRole("menuitem", { name: /Open sub-process/ })).not.toBeInTheDocument();
    await userEvent.click(within(list).getByRole("menuitem", { name: /Confirm the order/ }));
    await expect(await body.findByRole("dialog", { name: /^Edit step: Confirm the order/ })).toBeInTheDocument();
  },
};
