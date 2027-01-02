import type { Meta, StoryObj } from "@storybook/react-vite";
import { page } from "vitest/browser";
import { expect, fn, mocked, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api, ApiError } from "../../api/client";
import { buildPart } from "../../testing/lifecyclePartsFixtures";
import { currentLifecycleStep } from "../../testing/lifecycleTrack";
import { chooseRecordAction, recordActionNames } from "../../testing/recordActions";
import { buttonHeightViolations } from "../../testing/buttonHeights";
import { expectContainerFits } from "../../testing/containerFits";
import { centreOf, drawFrom, handleOf, settled } from "../../testing/graphDrawing";
import { expectLabelInName } from "../../testing/labelInName";
import { buildComment, buildPin } from "../../testing/recordCommentsFake";
import { buildUser, withAuth, withRouter, withThemeProvider, withToast } from "../../testing/storybook-helpers";
import {
  buildDiagramText, buildDiagramTextPreview, buildElement, buildLeader, buildNote, buildState, buildStateMachine, buildStateMachineModel, buildTransition, captureDownloads, nextDownload, mockArchitectureReads, PROJECT_ID,
} from "./architectureFixtures";
import { StateMachineEditorPage } from "./StateMachineEditorPage";
import { chooseMenuRow } from "../../testing/menuTree";
import { expectTextRows } from "../../testing/menuRows";
import { isApplePlatform } from "../../utils/platform";
import { removeEditorDraft, writeEditorDraft } from "../../utils/editorDrafts";
import { stateMachineDraftKey } from "./useStateMachineEditor";
import { layoutFromModel } from "./stateMachineModel";
import { asReader } from "../../testing/recordAccessFixtures";
import { expectReaderPage } from "../../testing/readerView";

const BASE = `/api/v1/projects/${PROJECT_ID}/modules/architecture`;
const MACHINE = `${BASE}/state-machine-diagrams/smd-1`;

const meta: Meta<typeof StateMachineEditorPage> = {
  title: "Modules/Architecture/StateMachineEditorPage",
  component: StateMachineEditorPage,
  // Automatic saving waits far longer than a story, so an edit stays unsaved until a story saves it.
  args: { autoSaveDelayMs: 600_000 },
  decorators: [
    withAuth(buildUser({ id: "user-1" })),
    withRouter(
      `/projects/${PROJECT_ID}/modules/architecture/state-machine-diagrams/smd-1`,
      "/projects/:projectId/modules/architecture/state-machine-diagrams/:diagramId",
    ),
    withToast(),
    withThemeProvider(),
  ],
  // The canvas is a lazily loaded chunk; fetching it first keeps a cold load from racing the stories' first wait.
  loaders: [async () => { await import("../../components/GraphCanvasView"); return {}; }],
  beforeEach: () => { mockArchitectureReads({ elements: [buildElement()] }); },
};
export default meta;

type Story = StoryObj<typeof StateMachineEditorPage>;

/** Focuses a node, selects it with Enter and returns it. */
async function select(canvas: ReturnType<typeof within>, name: string) {
  const node = await canvas.findByLabelText(`${name}, node`);
  node.focus();
  await userEvent.keyboard("{Enter}");
  return node;
}

/** Chooses an editor tab (the Drawing tab is the default). */
async function openTab(canvas: ReturnType<typeof within>, name: "Drawing" | "Outline" | "Text" | "Configuration") {
  await userEvent.click(await canvas.findByRole("tab", { name }));
}

/** Chooses the Selection card's Comments tab (its name carries the count of comments). */
async function openCommentsTab(canvas: ReturnType<typeof within>) {
  await userEvent.click(await canvas.findByRole("tab", { name: /^Comments/ }));
}

/** Opens the "Add to diagram" menu and chooses an entry (the menu is a popover outside the story's canvas). */
async function addFromMenu(canvas: ReturnType<typeof within>, item: string) {
  await userEvent.click(await canvas.findByRole("button", { name: "Add to diagram" }));
  await userEvent.click(await within(document.body).findByRole("menuitem", { name: item }));
}

/** The toolbar's buttons and menu triggers are one height, and so are the Selection card's, at a wide and a narrow editor. */
export const ToolbarAndSelectionButtonsShareAHeight: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await expect(canvas.getByRole("toolbar")).toBeInTheDocument();
    await expect(buttonHeightViolations(canvasElement)).toEqual([]);
    await select(canvas, "Idle");
    await expect(buttonHeightViolations(canvasElement)).toEqual([]);
    // A line has its own Selection card.
    (await canvas.findByLabelText("start [ready], connection from Idle to Running")).focus();
    await userEvent.keyboard("{Enter}");
    await expect(buttonHeightViolations(canvasElement)).toEqual([]);
  },
};

/** The chevron beside the title lists the project's other state machine diagrams as links to their editors. */
export const TheTitleChevronSwitchesToAnotherStateMachineDiagram: Story = {
  beforeEach: () => {
    mockArchitectureReads({
      elements: [buildElement()],
      stateMachines: [buildStateMachine(), buildStateMachine({ id: "smd-2", unique_code: "SMD-002", name: "Gateway start-up" })],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("heading", { name: /Gateway modes/ });
    await userEvent.click(await canvas.findByRole("button", { name: "Switch state machine diagram" }));
    const link = await within(document.body).findByRole("link", { name: /SMD-002 Gateway start-up/ });
    await expect(link).toHaveAttribute("href", `/projects/${PROJECT_ID}/modules/architecture/state-machine-diagrams/smd-2`);
  },
};

/** The same check at a narrow width, where the toolbar wraps and each line is compared on its own. */
export const ToolbarButtonsShareAHeightWhenNarrow: Story = {
  decorators: [(Story) => <div style={{ width: 480 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByLabelText("Idle, node");
    await expect(buttonHeightViolations(canvasElement)).toEqual([]);
  },
};

export const DrawsStatesMarkersAndTransitionsFromTheModel: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: /Gateway modes/ })).toBeInTheDocument();
    await expect(await canvas.findByLabelText("Idle, node")).toBeInTheDocument();
    await expect(canvas.getByLabelText("Running, node")).toBeInTheDocument();
    // The markers are named for their kind and drawn as shapes with no text inside.
    await expect(canvas.getByLabelText("Initial state, node")).toBeInTheDocument();
    await expect(canvas.getByLabelText("Final state, node")).toBeInTheDocument();
    // Lines are drawn after the canvas has measured the state boxes, so they follow the nodes.
    await expect(await canvas.findByLabelText("start [ready], connection from Idle to Running")).toBeInTheDocument();
    // A transition from a state to itself is a loop on that state.
    await expect(canvas.getByLabelText("tick / adjust, connection from Running to Running")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Save diagram" })).toBeDisabled();
    // A state shows its entry and exit lines in the box.
    await expect(within(canvas.getByLabelText("Idle, node")).getByText(/entry \/ stop motor/)).toBeInTheDocument();
    await expect(canvas.getByText("Describes", { exact: false })).toBeInTheDocument();
    await expect(currentLifecycleStep(canvasElement)).toBe("Draft");
    await expect((await recordActionNames(canvas, "State machine diagram")).slice(0, 4)).toEqual(["Promote to Under review", "Copy", "Activate directly", "Reject"]);
  },
};

export const MovingAStateEnablesSaveAndSendsTheDrawingWithTheVersion: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.keyboard("{ArrowRight}{ArrowRight}");
    const save = canvas.getByRole("button", { name: "Save diagram" });
    await waitFor(() => expect(save).toBeEnabled());
    await userEvent.click(save);
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(
      `${MACHINE}/layout`,
      expect.objectContaining({
        version: 5,
        states: expect.arrayContaining([expect.objectContaining({ id: "ste-1", parent_state_id: null }), expect.objectContaining({ id: "ste-2" })]),
        transitions: expect.arrayContaining([expect.objectContaining({ id: "trn-1", source_point: null })]),
      }),
    ));
  },
};

/**
 * A second save made while the read after the first is still running quotes the version the first save gave, not the one
 * before it: the second save waits for the read (a stale version would be refused as a change by someone else).
 */
export const ASecondSaveDuringTheReadBackQuotesTheNewVersion: Story = {
  beforeEach: () => {
    let version = 5;
    const quoted: number[] = [];
    mockArchitectureReads({ elements: [buildElement()] });
    const reads = mocked(api.get).getMockImplementation()!;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      const result = await reads(path);
      if (path.includes("/state-machine-diagrams/smd-1/model")) {
        // The stored version after the read has run, which the slow read delivers late.
        await new Promise((resolve) => setTimeout(resolve, 300));
        const model = result as ReturnType<typeof buildStateMachineModel>;
        return { ...model, diagram: { ...model.diagram, version } };
      }
      return result;
    });
    spyOn(api, "put").mockImplementation(async (_path: string, body?: unknown) => {
      quoted.push((body as { version: number }).version);
      version += 1;
      return buildStateMachine({ version }) as never;
    });
    (globalThis as { __quoted?: number[] }).__quoted = quoted;
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await userEvent.click(canvas.getByRole("button", { name: "Save diagram" }));
    // Edit again at once, while the read after the first save is in flight, and save again.
    canvas.getByLabelText("Idle, node").focus();
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await userEvent.click(canvas.getByRole("button", { name: "Save diagram" }));
    await waitFor(() => expect((globalThis as { __quoted?: number[] }).__quoted).toEqual([5, 6]));
  },
};

/** Line hops is a setting of the diagram: the gear's switch stores it with the version. */
export const LineHopsIsStoredFromTheGear: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6, line_hops: true }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /^Diagram settings/ }));
    const hops = await within(document.body).findByRole("switch", { name: "Line hops" });
    await expect(hops).not.toBeChecked();
    await userEvent.click(hops);
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(MACHINE, expect.objectContaining({ version: 5, line_hops: true })));
  },
};

/** The default line shape is a select in the gear, stored with the version as Line hops is. */
export const TheDefaultLineShapeIsStoredFromTheGear: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6, line_shape: "curved" }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /^Diagram settings/ }));
    const shape = await within(document.body).findByRole("combobox", { name: "Default line shape" });
    await userEvent.selectOptions(shape, "curved");
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(MACHINE, expect.objectContaining({ version: 5, line_shape: "curved" })));
  },
};

/** A Curved default draws a transition as an arc and a transition's own shape wins over it; its card names what it follows. */
export const ACurvedDefaultDrawsTransitionsAsArcsAndATransitionKeepsItsOwn: Story = {
  beforeEach: () => {
    const base = buildStateMachineModel();
    mockArchitectureReads({
      elements: [buildElement()],
      stateMachineModel: buildStateMachineModel({
        diagram: buildStateMachine({ line_shape: "curved" }),
        transitions: base.transitions.map((t) => (t.id === "trn-3" ? { ...t, line_shape: "straight" as const } : t)),
      }),
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    const pathOf = (id: string) => canvasElement.querySelector(`.react-flow__edge[data-id="${id}"] path.react-flow__edge-path`)?.getAttribute("d") ?? "";
    await waitFor(() => expect(pathOf("trn-1")).toMatch(/ C /));
    await expect(pathOf("trn-3")).not.toMatch(/ C /);
    (await canvas.findByLabelText("start [ready], connection from Idle to Running")).focus();
    await userEvent.keyboard("{Enter}");
    const panel = within(await canvas.findByRole("region", { name: "Selection" }));
    await expect(panel.getByRole("combobox", { name: "Line shape" })).toHaveDisplayValue("Diagram default (Curved)");
  },
};

export const UndoReturnsToTheSavedDrawing: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.keyboard("{ArrowDown}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await userEvent.click(canvas.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeDisabled());
    await userEvent.click(canvas.getByRole("button", { name: "Redo" }));
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
  },
};

/**
 * The model the add stories read: a store call that creates a state appends it to the model, as the server's next read would
 * show it. Returns the model so a story can read what was created.
 */
function mockAddingStates() {
  const model = buildStateMachineModel();
  mockArchitectureReads({ elements: [buildElement()], stateMachineModel: model });
  spyOn(api, "post").mockImplementation((async (path: string, body: Record<string, unknown>) => {
    const created = buildState({
      id: "ste-9", unique_code: "STE-009", name: body.name as string, kind: body.kind as never, x: body.x as number, y: body.y as number,
      width: body.width as number, height: body.height as number,
    });
    if (path.endsWith("/states")) model.states = [...model.states, created];
    return created;
  }) as never);
  return model;
}

/** Choosing State adds it at once with a default name and no form; it is selected with the cursor in its name field. */
export const AddingAStateAddsItAtOnceAndFocusesItsName: Story = {
  beforeEach: () => { mockAddingStates(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await addFromMenu(canvas, "State");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `${MACHINE}/states`,
      expect.objectContaining({ version: 5, name: "State 1", kind: "state", parent_state_id: null, width: 160, height: 64 }),
    ));
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    const name = await canvas.findByRole("textbox", { name: /^Name/ });
    await expect(name).toHaveValue("State 1");
    await waitFor(() => expect(name).toHaveFocus());
    await expect(canvas.getByRole("combobox", { name: "Kind" })).toHaveValue("state");
  },
};

/** Adding while another state is selected replaces its card: only the new state's fields are shown, with the focus in its name. */
export const AddingWhileAnotherStateIsSelectedReplacesItsCard: Story = {
  beforeEach: () => { mockAddingStates(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Initial state");
    await expect(await canvas.findByRole("textbox", { name: /^Name/ })).toHaveValue("Initial state");
    await addFromMenu(canvas, "State");
    await waitFor(() => expect(canvas.getByRole("textbox", { name: /^Name/ })).toHaveValue("State 1"));
    await expect(canvas.getAllByRole("group", { name: "State details" })).toHaveLength(1);
    await waitFor(() => expect(canvas.getByRole("textbox", { name: /^Name/ })).toHaveFocus());
  },
};

/** Selecting another state replaces the card's fields (no copy of the previous state's remains). */
export const SelectingAnotherStateReplacesTheCard: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Initial state");
    await expect(await canvas.findByRole("textbox", { name: /^Name/ })).toHaveValue("Initial state");
    await select(canvas, "Idle");
    await waitFor(() => expect(canvas.getByRole("textbox", { name: /^Name/ })).toHaveValue("Idle"));
    await expect(canvas.getAllByRole("group", { name: "State details" })).toHaveLength(1);
  },
};

/** A marker is added with its kind as its name; its card offers the name and the kind only. */
export const AddingAMarkerAddsItAtOnce: Story = {
  beforeEach: () => { mockAddingStates(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await addFromMenu(canvas, "Choice");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `${MACHINE}/states`, expect.objectContaining({ name: "Choice", kind: "choice", width: 36, height: 36 }),
    ));
    await expect(await canvas.findByRole("textbox", { name: /^Name/ })).toHaveValue("Choice");
    await expect(canvas.queryByLabelText("Entry action")).not.toBeInTheDocument();
  },
};

/** A default name already in use is skipped: the state is named with the next free number. */
export const AddingAStateSkipsANameInUse: Story = {
  beforeEach: () => {
    mockArchitectureReads({
      elements: [buildElement()],
      stateMachineModel: buildStateMachineModel({
        states: [buildState({ id: "ste-1", name: "state 1" }), buildState({ id: "ste-2", unique_code: "STE-002", name: "State 2", x: 360 })],
        transitions: [],
      }),
    });
    spyOn(api, "post").mockResolvedValue(buildState({ id: "ste-9", name: "State 3" }) as never);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("state 1, node");
    await addFromMenu(canvas, "State");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${MACHINE}/states`, expect.objectContaining({ name: "State 3" })));
  },
};

/** A refused add shows an error and adds nothing: no state is drawn and no card opens. */
export const AFailedAddShowsAnErrorAndAddsNothing: Story = {
  beforeEach: () => { spyOn(api, "post").mockRejectedValue(new ApiError(400, "A state with that name already exists in this state machine diagram.")); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await addFromMenu(canvas, "State");
    await expect(await within(document.body).findByText("Could not add the state.")).toBeInTheDocument();
    await expect(await canvas.findByRole("alert")).toHaveTextContent("A state with that name already exists");
    await expect(canvas.queryByLabelText("State 1, node")).not.toBeInTheDocument();
    await expect(canvas.queryByRole("textbox", { name: /^Name/ })).not.toBeInTheDocument();
  },
};

/** The how-to is the Add to diagram button's tooltip, never text in the layout: an empty diagram shows no paragraph above the canvas. */
export const AnEmptyDiagramShowsNoHowToTextAboveTheCanvas: Story = {
  beforeEach: () => { mockArchitectureReads({ elements: [buildElement()], stateMachineModel: buildStateMachineModel({ states: [], transitions: [] }) }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const add = await canvas.findByRole("button", { name: "Add to diagram" });
    await expect(canvas.queryByText(/No states yet/)).not.toBeInTheDocument();
    await userEvent.hover(add);
    await expect(await within(document.body).findByRole("tooltip")).toHaveTextContent(/Initial state: where the machine starts/);
  },
};

/** Adding the first state does not move the canvas: its top edge is the same before and after. */
export const AddingTheFirstStateDoesNotMoveTheCanvas: Story = {
  beforeEach: () => {
    const model = buildStateMachineModel({ states: [], transitions: [] });
    mockArchitectureReads({ elements: [buildElement()], stateMachineModel: model });
    spyOn(api, "post").mockImplementation((async () => {
      const created = buildState({ id: "ste-9", name: "State 1" });
      model.states = [created];
      return created;
    }) as never);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("button", { name: "Add to diagram" });
    const top = () => canvasElement.querySelector<HTMLElement>("[aria-label^='State machine diagram']")!.getBoundingClientRect().top;
    const before = top();
    await addFromMenu(canvas, "State");
    await canvas.findByLabelText("State 1, node");
    await expect(top()).toBe(before);
  },
};

/** Double-clicking a state opens the shared fields in a dialog. */
export const DoubleClickingAStateOpensItsFieldsInADialog: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.dblClick(await canvas.findByLabelText("Idle, node"));
    const dialog = within(await within(document.body).findByRole("dialog"));
    await expect(dialog.getByLabelText(/^Name/)).toHaveValue("Idle");
    await expect(dialog.getByLabelText("Entry action")).toHaveValue("stop motor");
  },
};

/**
 * The model the transition stories read: a store call that creates a transition appends it to the model, as the server's next
 * read would show it.
 */
function mockAddingTransitions(model = buildStateMachineModel()) {
  mockArchitectureReads({ elements: [buildElement()], stateMachineModel: model });
  spyOn(api, "post").mockImplementation((async (path: string, body: Record<string, unknown>) => {
    const source = model.states.find((s) => s.id === body.source_state_id)!;
    const target = model.states.find((s) => s.id === body.target_state_id)!;
    const created = buildTransition({
      id: "trn-9", source_state_id: source.id, source_state_code: source.unique_code, target_state_id: target.id,
      target_state_code: target.unique_code, event: "", guard: "", action: "",
    });
    if (path.endsWith("/transitions")) model.transitions = [...model.transitions, created];
    return created;
  }) as never);
  return model;
}

/** Choosing a state in the card's list adds the transition at once, empty; it is selected with the cursor in its event, and no dialog opens. */
export const ATransitionIsAddedFromTheSelectionCardAtOnce: Story = {
  beforeEach: () => { mockAddingTransitions(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: "Add transition to" }), "ste-3");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `${MACHINE}/transitions`,
      expect.objectContaining({ version: 5, source_state_id: "ste-1", target_state_id: "ste-3", event: "", guard: "", action: "", description: "" }),
    ));
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    const card = within(await canvas.findByRole("group", { name: "Transition details" }));
    await expect(card.getByLabelText(/^From/)).toHaveValue("ste-1");
    await expect(card.getByLabelText(/^To/)).toHaveValue("ste-3");
    await waitFor(() => expect(card.getByLabelText("Event")).toHaveFocus());
  },
};

/** A line leaving a choice is told apart by its condition, so the guard takes the focus instead of the event. */
export const ATransitionLeavingAChoiceFocusesItsGuard: Story = {
  beforeEach: () => {
    const model = buildStateMachineModel();
    model.states = model.states.map((s) => (s.id === "ste-1" ? { ...s, kind: "choice" as const } : s));
    mockAddingTransitions(model);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Choice");
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: "Add transition to" }), "ste-3");
    const card = within(await canvas.findByRole("group", { name: "Transition details" }));
    await waitFor(() => expect(card.getByLabelText("Condition (guard)")).toHaveFocus());
  },
};

/** Choosing the state itself in the list draws a loop: both ends are the same state. */
export const ALoopIsAddedByChoosingTheStateItself: Story = {
  beforeEach: () => { mockAddingTransitions(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: "Add transition to" }), "ste-1");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `${MACHINE}/transitions`, expect.objectContaining({ source_state_id: "ste-1", target_state_id: "ste-1", event: "" }),
    ));
    const card = within(await canvas.findByRole("group", { name: "Transition details" }));
    await expect(card.getByLabelText(/^From/)).toHaveValue("ste-1");
    await expect(card.getByLabelText(/^To/)).toHaveValue("ste-1");
  },
};

/** A refused add shows an error and adds nothing: no transition is drawn and no card opens. */
export const AFailedTransitionAddShowsAnErrorAndAddsNothing: Story = {
  beforeEach: () => {
    mockArchitectureReads({ elements: [buildElement()], stateMachineModel: buildStateMachineModel() });
    spyOn(api, "post").mockRejectedValue(new ApiError(400, "A transition needs a source state and a target state."));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: "Add transition to" }), "ste-3");
    await expect(await within(document.body).findByText("Could not add the transition.")).toBeInTheDocument();
    await expect(canvas.queryByRole("group", { name: "Transition details" })).not.toBeInTheDocument();
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
  },
};

/** The transition's card edits in place: leaving its fields stores only what changed, quoting the version. */
export const EditingATransitionInTheCardStoresOnlyWhatChangedWhenTheFocusLeavesIt: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildTransition({ guard: "battery low" }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await openTab(canvas, "Outline");
    await userEvent.click(await canvas.findByRole("button", { name: /^Transition from STE-001 Idle to STE-002 Running/ }));
    const card = within(await canvas.findByRole("group", { name: "Transition details" }));
    // The Save button is on the card's heading line, outside the fields' group.
    const save = within(await canvas.findByRole("region", { name: "Selection" })).getByRole("button", { name: "Save transition" });
    await expect(save).toBeDisabled();
    const guard = card.getByLabelText("Condition (guard)");
    await userEvent.clear(guard);
    await userEvent.type(guard, "battery low");
    await expect(api.put).not.toHaveBeenCalled();
    await userEvent.click(document.body);
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${MACHINE}/transitions/trn-1`, { version: 5, guard: "battery low" }));
  },
};

/** Double-clicking a line opens the shared fields in a dialog. */
export const DoubleClickingALineOpensItsFieldsInADialog: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // Selecting redraws the line, so it is selected first and found again for the double-click.
    await userEvent.click(await canvas.findByLabelText("start [ready], connection from Idle to Running"));
    await userEvent.dblClick(await canvas.findByLabelText("start [ready], connection from Idle to Running"));
    const dialog = within(await within(document.body).findByRole("dialog"));
    await expect(dialog.getByRole("heading", { name: "Edit transition" })).toBeInTheDocument();
    await expect(dialog.getByLabelText("Event")).toHaveValue("start");
    await expect(dialog.getByLabelText("Condition (guard)")).toHaveValue("ready");
  },
};

/** The Selection card edits in place: moving the focus out of its fields stores only what changed, quoting the version. */
export const EditingAStateInTheCardStoresOnlyWhatChangedWhenTheFocusLeavesIt: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildState({ name: "Standby" }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    const name = await canvas.findByRole("textbox", { name: /^Name/ });
    await expect(name).toHaveValue("Idle");
    await userEvent.clear(name);
    await userEvent.type(name, "Standby");
    await expect(api.put).not.toHaveBeenCalled();
    // Moving between the card's own fields stores nothing; leaving them does.
    await userEvent.tab();
    await expect(api.put).not.toHaveBeenCalled();
    await userEvent.click(document.body);
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${BASE}/states/ste-1`, { version: 5, name: "Standby" }));
  },
};

/** The editor's save reads "Save" and is named "Save diagram"; the state and transition cards read "Save" and keep their own names. */
export const TheSaveButtonsReadSaveAndAreNamedForWhatTheyStore: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expectLabelInName(await canvas.findByRole("button", { name: "Save diagram" }), "Save", "Save diagram");
    await select(canvas, "Idle");
    await expectLabelInName(await canvas.findByRole("button", { name: "Save state" }), "Save", "Save state");
    await expect(canvas.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
    await openTab(canvas, "Outline");
    await userEvent.click(await canvas.findByRole("button", { name: /^Transition from STE-001 Idle to STE-002 Running/ }));
    await expectLabelInName(within(await canvas.findByRole("region", { name: "Selection" })).getByRole("button", { name: "Save transition" }), "Save", "Save transition");
  },
};

/** Save state stores the same changes without leaving the field, and is unavailable while nothing has changed. */
export const TheCardsSaveStateButtonStoresTheChanges: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildState({ entry_action: "stop fan" }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    const save = await canvas.findByRole("button", { name: "Save state" });
    await expect(save).toBeDisabled();
    const entry = canvas.getByLabelText("Entry action");
    await userEvent.clear(entry);
    await userEvent.type(entry, "stop fan");
    await expect(save).toBeEnabled();
    await userEvent.click(save);
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${BASE}/states/ste-1`, { version: 5, entry_action: "stop fan" }));
  },
};

/** A name cleared in the card is not stored: the card says a name is required and the state keeps its name. */
export const ABlankNameInTheCardIsNotStored: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildState() as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.clear(await canvas.findByRole("textbox", { name: /^Name/ }));
    await userEvent.click(document.body);
    await expect(await canvas.findByText("A name is required.")).toBeInTheDocument();
    await expect(api.put).not.toHaveBeenCalled();
  },
};

/** A choice's card offers a Symbol label that is stored on its own when the focus leaves it; the diamond draws the text inside it. */
export const AChoicesSymbolLabelIsStoredFromTheCardAndDrawnInsideTheSymbol: Story = {
  beforeEach: () => {
    const model = buildStateMachineModel();
    model.states = model.states.map((s) => (s.id === "ste-1" ? { ...s, kind: "choice" as const, name: "Branch", entry_action: "", exit_action: "", width: 36, height: 36 } : s));
    mockArchitectureReads({ elements: [buildElement()], stateMachineModel: model });
    spyOn(api, "put").mockResolvedValue(buildState({ kind: "choice", label: "Battery low?" }) as never);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Choice");
    const label = await canvas.findByLabelText("Symbol label");
    await expect(label).toHaveValue("");
    await userEvent.type(label, "  Battery low?  ");
    await userEvent.click(document.body);
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${BASE}/states/ste-1`, { version: 5, label: "Battery low?" }));
  },
};

/** A state that already has a label draws it inside its symbol, and an ordinary state's card has no Symbol label. */
export const AStoredSymbolLabelIsDrawnInsideItsSymbol: Story = {
  beforeEach: () => {
    const model = buildStateMachineModel();
    model.states = model.states.map((s) => (s.id === "ste-1"
      ? { ...s, kind: "choice" as const, name: "Branch", entry_action: "", exit_action: "", width: 36, height: 36, label: "Battery low?" }
      : s));
    mockArchitectureReads({ elements: [buildElement()], stateMachineModel: model });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const choice = await canvas.findByLabelText("Choice, node");
    await waitFor(() => expect(within(choice).getByText("Battery low?")).toBeInTheDocument());
    await select(canvas, "Running");
    await expect(canvas.queryByLabelText("Symbol label")).not.toBeInTheDocument();
  },
};

/** The card's Label position is stored on its own, and a label beside its symbol is drawn outside it while the symbol keeps its plain size. */
export const ALabelPositionIsChosenInTheCardAndTheTextIsDrawnBesideTheSymbol: Story = {
  beforeEach: () => {
    const model = buildStateMachineModel();
    model.states = model.states.map((s) => (s.id === "ste-1"
      ? { ...s, kind: "choice" as const, name: "Branch", entry_action: "", exit_action: "", width: 36, height: 36, label: "Battery low?" }
      : s));
    mockArchitectureReads({ elements: [buildElement()], stateMachineModel: model });
    spyOn(api, "put").mockResolvedValue(buildState({ kind: "choice", label: "Battery low?", label_position: "right" }) as never);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Choice");
    const position = await canvas.findByLabelText("Label position");
    await expect(position).toHaveValue("inside");
    await userEvent.selectOptions(position, "right");
    await userEvent.click(canvas.getByRole("button", { name: "Save state" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${BASE}/states/ste-1`, { version: 5, label_position: "right" }));
  },
};

/** A state whose label is beside its symbol draws the text outside the symbol, which keeps its plain size, and the Outline lists the position. */
export const AStoredLabelBesideItsSymbolIsDrawnOutsideIt: Story = {
  beforeEach: () => {
    const model = buildStateMachineModel();
    model.states = model.states.map((s) => (s.id === "ste-1"
      ? { ...s, kind: "choice" as const, name: "Branch", entry_action: "", exit_action: "", width: 36, height: 36, label: "Battery low?", label_position: "below" as const }
      : s));
    mockArchitectureReads({ elements: [buildElement()], stateMachineModel: model });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const choice = await canvas.findByLabelText("Choice, node");
    await waitFor(() => expect(choice.closest(".react-flow__node")?.querySelector(".graph-node-marker-text-block")).toHaveTextContent("Battery low?"));
    const node = choice.closest(".react-flow__node") as HTMLElement;
    await waitFor(() => expect(node.querySelector(".graph-node-marker-text-block")!.getBoundingClientRect().top).toBeGreaterThanOrEqual(node.getBoundingClientRect().bottom));
    await userEvent.click(await canvas.findByRole("tab", { name: "Outline" }));
    await expect(await canvas.findByText("Label position: Below")).toBeInTheDocument();
  },
};

/** Changing the kind in the card is the repair for a wrong choice: a state becomes a choice and its action fields go. */
export const TheCardKeepsTheKindSoAWrongChoiceCanBeRepaired: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildState({ kind: "choice" }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: "Kind" }), "choice");
    await expect(canvas.queryByLabelText("Entry action")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Save state" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${BASE}/states/ste-1`, { version: 5, kind: "choice" }));
  },
};

export const DeletingAStateNamesWhatGoesWithItAndNeedsItsCode: Story = {
  beforeEach: () => { spyOn(api, "delete").mockResolvedValue({ transitions: 2, links: 1, version: 6 } as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Running");
    await userEvent.click(await canvas.findByRole("button", { name: "Delete state…" }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    await expect(await dialog.findByText(/with its 2 transitions and 1 link/)).toBeInTheDocument();
    const confirm = dialog.getByRole("button", { name: "Delete" });
    await expect(confirm).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox"), "STE-002");
    await userEvent.click(confirm);
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(`${BASE}/states/ste-2?version=5`));
  },
};

/** The Delete key asks first, as the Selection card's button does. */
export const TheDeleteKeyAsksBeforeDeletingATransition: Story = {
  beforeEach: () => { spyOn(api, "delete").mockResolvedValue({ version: 6 } as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /^Transition from STE-001 Idle to STE-002 Running/ }).catch(async () => {
      await openTab(canvas, "Outline");
      return canvas.findByRole("button", { name: /^Transition from STE-001 Idle to STE-002 Running/ });
    }));
    await userEvent.click(await canvas.findByRole("button", { name: "Delete transition…" }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    await userEvent.click(dialog.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(`${MACHINE}/transitions/trn-1?version=5`));
  },
};

/**
 * The Delete key reaches a selected state wherever the focus is (here a toolbar button), asks first and names the state's code,
 * and is left alone in the card's name field; Escape in that field returns the focus to the state so the key then reaches it.
 */
export const TheDeleteKeyReachesTheSelectedStateFromAnywhereButATextField: Story = {
  beforeEach: () => { spyOn(api, "delete").mockResolvedValue({ transitions: 0, links: 0, version: 6 } as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Running");
    canvas.getByRole("button", { name: "Add to diagram" }).focus();
    await userEvent.keyboard("{Backspace}");
    const dialog = within(await within(document.body).findByRole("dialog"));
    await expect(await dialog.findByRole("textbox")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument());
    await expect(api.delete).not.toHaveBeenCalled();

    const name = canvas.getByRole("textbox", { name: /^Name/ });
    await userEvent.click(name);
    await userEvent.keyboard("{Backspace}");
    await expect(name).toHaveValue("Runnin");
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    await userEvent.keyboard("g{Escape}");
    await waitFor(() => expect(canvas.getByLabelText("Running, node")).toHaveFocus());
    await userEvent.keyboard("{Delete}");
    await expect(await within(document.body).findByRole("dialog")).toBeInTheDocument();
  },
};

/** The Delete button's tooltip names the key. */
export const TheDeleteButtonTooltipNamesTheKey: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Running");
    await userEvent.hover(await canvas.findByRole("button", { name: "Delete state…" }));
    await expect(await within(document.body).findByRole("tooltip")).toHaveTextContent("Delete or Backspace");
  },
};

/** A transition's vertices are set in the Selection card, shown in the Outline, and saved with the drawing. */
export const VerticesOfATransitionAreSetInTheCardListedInTheOutlineAndSaved: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await openTab(canvas, "Outline");
    await userEvent.click(await canvas.findByRole("button", { name: /^Transition from STE-001 Idle to STE-002 Running/ }));
    const panel = within(await canvas.findByRole("region", { name: "Selection" }));
    await expect(panel.getByText("No vertices.")).toBeInTheDocument();
    await userEvent.click(panel.getByRole("button", { name: "Add vertex" }));
    await userEvent.selectOptions(panel.getByRole("combobox", { name: "Line shape" }), "spline");
    // The Outline follows the unsaved drawing: the transition now has one vertex.
    const row = canvas.getByRole("button", { name: /^Transition from STE-001 Idle to STE-002 Running/ }).closest("tr") as HTMLElement;
    await waitFor(() => expect(within(row).getAllByRole("cell").slice(-1)[0]).toHaveTextContent("1"));
    await userEvent.click(canvas.getByRole("button", { name: "Save diagram" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(
      `${MACHINE}/layout`,
      expect.objectContaining({
        transitions: expect.arrayContaining([expect.objectContaining({ id: "trn-1", points: [{ x: 320, y: 106 }], line_shape: "spline" })]),
      }),
    ));
  },
};

/** Nesting is a drawing edit: the state moves into the frame, the frame grows, and Save sends the new parent. */
export const NestingAStateFromTheSelectionCardIsAnUnsavedDrawingEdit: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: "Inside" }), "ste-2");
    const save = canvas.getByRole("button", { name: "Save diagram" });
    await waitFor(() => expect(save).toBeEnabled());
    await userEvent.click(save);
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(
      `${MACHINE}/layout`,
      expect.objectContaining({ states: expect.arrayContaining([expect.objectContaining({ id: "ste-1", parent_state_id: "ste-2" })]) }),
    ));
  },
};

const ISSUES = [
  { severity: "error" as const, code: "initial_incoming", subject: "STE-000", message: "STE-000 is an initial state and has an incoming transition." },
  { severity: "warning" as const, code: "unreachable", subject: "STE-003", message: "STE-003 cannot be reached from the initial state." },
];

/** The toolbar's Validation button counts the errors, opens the list, and a row selects its state. */
export const ValidationIsCountedListedAndSelectsItsState: Story = {
  beforeEach: () => {
    mockArchitectureReads({
      stateMachineModel: buildStateMachineModel({ diagram: buildStateMachine({ error_count: 1, warning_count: 1 }), validation: ISSUES }),
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const button = await canvas.findByRole("button", { name: "Validation: 1 error and 1 warning" });
    await expect(button.textContent).toBe("Validation 1"); // the visible word leads the accessible name
    await userEvent.click(button);
    const list = within(await within(document.body).findByRole("group", { name: "Validation issues" }));
    await expect(list.getByText("1 error")).toBeInTheDocument();
    await expect(list.getByText("1 warning")).toBeInTheDocument();
    await expect(list.getByText(/has an incoming transition/)).toBeInTheDocument();
    // A row selects its state and closes the list.
    await userEvent.click(list.getByRole("button", { name: /STE-003 cannot be reached/ }));
    await expect(await within(await canvas.findByRole("region", { name: "Selection" })).findByText("STE-003 Final state", { selector: "h2" })).toBeInTheDocument();
    await expect(within(document.body).queryByRole("group", { name: "Validation issues" })).not.toBeInTheDocument();
    // The card keeps one line, never the list, and its button opens the list again.
    const card = within(canvas.getByRole("region", { name: "Selection" }));
    await expect(card.queryByText(/cannot be reached/)).not.toBeInTheDocument();
    await userEvent.click(card.getByRole("button", { name: "Show 1 issue in Validation" }));
    await expect(await within(document.body).findByRole("group", { name: "Validation issues" })).toBeInTheDocument();
  },
};

export const ASoundDiagramReportsNothingAndShowsNoCount: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const button = await canvas.findByRole("button", { name: "Validation: no issues" });
    await expect((button.textContent ?? "").trim()).toBe("Validation");
    await userEvent.click(button);
    await expect(await within(document.body).findByText("Nothing to report.")).toBeInTheDocument();
    await expect(within(document.body).getByText("0 errors")).toBeInTheDocument();
  },
};

/** The Validation button is the same height as the other toolbar buttons, with and without a count. */
export const TheValidationButtonSharesTheToolbarHeight: Story = {
  beforeEach: () => {
    mockArchitectureReads({ stateMachineModel: buildStateMachineModel({ validation: ISSUES }) });
  },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("button", { name: "Validation: 1 error and 1 warning" });
    await expect(buttonHeightViolations(canvasElement)).toEqual([]);
  },
};

/** An activation refused for errors shows the server's list, and is not mistaken for a stale save. */
export const ARefusedActivationShowsTheErrorsAndOffersNoReload: Story = {
  beforeEach: () => {
    spyOn(api, "post").mockRejectedValue(new ApiError(409, "This state machine diagram cannot be activated until its errors are resolved: The state machine diagram has no initial state at the top level."));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await chooseRecordAction(canvas, "State machine diagram", "Activate directly");
    await expect(await canvas.findByText(/cannot be activated until its errors are resolved/)).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Reload state machine diagram" })).not.toBeInTheDocument();
    await expect(api.post).toHaveBeenCalledWith(`${MACHINE}/status`, { version: 5, status: "active" });
  },
};

/** Approving a state machine diagram asks once about the element it describes and sends the choice with the move. */
export const ApprovingAMachineWithPartsAsksOnceAndSendsTheChoice: Story = {
  beforeEach: () => {
    mockArchitectureReads({
      stateMachineModel: buildStateMachineModel(), lifecycleParts: [buildPart({ id: "el-1", code: "ELM-001", title: "Gateway" })],
    });
    spyOn(api, "post").mockResolvedValue(buildStateMachine({ status: "active", version: 6 }) as never);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await chooseRecordAction(canvas, "State machine diagram", "Activate directly");
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Approve this state machine diagram" }));
    await userEvent.click(dialog.getByRole("button", { name: "Approve with 1 part" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${MACHINE}/status`, { version: 5, status: "active", cascade_parts: true }));
  },
};

export const AStaleVersionOffersAReloadInsteadOfOverwriting: Story = {
  beforeEach: () => {
    spyOn(api, "put").mockRejectedValue(new ApiError(409, "This record was changed by someone else. Reload it and apply your change again."));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.keyboard("{ArrowRight}");
    await userEvent.click(canvas.getByRole("button", { name: "Save diagram" }));
    await expect(await canvas.findByRole("button", { name: "Reload state machine diagram" })).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Save diagram" })).toBeDisabled();
  },
};

export const TheOutlineListsStatesAsATreeAndTransitionsAsATable: Story = {
  beforeEach: () => {
    const nested = buildStateMachineModel().states.map((s) => (s.id === "ste-1" ? { ...s, parent_state_id: "ste-2", parent_state_code: "STE-002" } : s));
    mockArchitectureReads({ stateMachineModel: buildStateMachineModel({ states: nested }) });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await openTab(canvas, "Outline");
    const outline = within(await canvas.findByRole("region", { name: "Outline" }));
    await expect(outline.getByText(/4 states, 4 transitions/)).toBeInTheDocument();
    // Idle is drawn inside Running, so the tree nests it under Running.
    const running = outline.getByRole("button", { name: "STE-002 Running" }).closest("li")!;
    await expect(within(running).getByRole("button", { name: "STE-001 Idle" })).toBeInTheDocument();
    const table = outline.getByRole("table", { name: "Transitions" });
    await expect(within(table).getByText("ready")).toBeInTheDocument();
    await userEvent.click(within(table).getByRole("button", { name: /Transition from STE-001 Idle to STE-002 Running/ }));
    await expect(within(canvas.getByRole("region", { name: "Selection" })).getByRole("group", { name: "Transition details" })).toBeInTheDocument();
  },
};

export const CommentsAreAnchoredToAStateAndNameIt: Story = {
  beforeEach: () => {
    mockArchitectureReads({
      comments: {
        pins: [buildPin({ id: "p-1", anchor_kind: "node", anchor_key: "ste-1" }), buildPin({ id: "p-2", anchor_kind: "edge", anchor_key: "trn-1" })],
        comments: [buildComment({ id: "c-1", pin_id: "p-1", body: "Why idle first?" }), buildComment({ id: "c-2", pin_id: "p-2", body: "Guard needs a timeout." })],
      },
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await openCommentsTab(canvas);
    await expect(await canvas.findByText("Why idle first?")).toBeInTheDocument();
    await expect(canvas.getByText("On STE-001 Idle")).toBeInTheDocument();
    await expect(canvas.getByText("On STE-001 → STE-002")).toBeInTheDocument();
  },
};

/** Threads pinned to one state overlap, so they are drawn as one counted marker that lists them. */
export const CrowdedCommentsAreOneCluster: Story = {
  beforeEach: () => {
    mockArchitectureReads({
      comments: {
        pins: [1, 2, 3].map((n) => buildPin({ id: `p-${n}`, anchor_kind: "node", anchor_key: "ste-1" })),
        comments: [1, 2, 3].map((n) => buildComment({ id: `c-${n}`, pin_id: `p-${n}`, body: `Question ${n} about this state.` })),
      },
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "3 comment threads close together, 3 open" }));
    const list = within(await within(document.body).findByRole("dialog", { name: "Comment threads" }));
    await expect(list.getAllByRole("menuitem")).toHaveLength(3);
    await userEvent.click(list.getByRole("menuitem", { name: /Question 3 about this state\./ }));
    await expect(await within(document.body).findByRole("dialog", { name: "Comment thread" })).toBeInTheDocument();
  },
};

/** The comments are a tab of the Selection card, with their count, and selecting a state returns the card to its properties. */
export const CommentsAreATabOfTheSelectionCard: Story = {
  beforeEach: () => {
    mockArchitectureReads({
      comments: {
        pins: [buildPin({ id: "p-1", anchor_kind: "node", anchor_key: "ste-1" })],
        comments: [buildComment({ id: "c-1", pin_id: "p-1", body: "Why idle first?" })],
      },
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await expect(canvas.queryByRole("tab", { name: "Comments" })).toBeNull();
    const card = within(await canvas.findByRole("region", { name: "Selection" }));
    await userEvent.click(await card.findByRole("tab", { name: "Comments (1)" }));
    await expect(await card.findByText("Why idle first?")).toBeInTheDocument();
    await select(canvas, "Idle");
    await expect(card.getByRole("tab", { name: /^Properties/ })).toHaveAttribute("aria-selected", "true");
    await expect(card.queryByText("Why idle first?")).toBeNull();
  },
};

export const AnEndedDiagramCannotBeEdited: Story = {
  beforeEach: () => {
    mockArchitectureReads({ stateMachineModel: buildStateMachineModel({ diagram: buildStateMachine({ is_ended: true }) }) });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await expect(canvas.getByRole("button", { name: "Add to diagram" })).toBeDisabled();
    await expect(canvas.getByRole("button", { name: "Undo" })).toBeDisabled();
    await select(canvas, "Idle");
    await expect(canvas.queryByRole("textbox", { name: /^Name/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Save state" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Delete state…" })).not.toBeInTheDocument();
  },
};

export const ConfigurationShowsTheElementAndOffersTheEditForm: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildStateMachine({ name: "Modes" }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await openTab(canvas, "Configuration");
    await expect(await within(await canvas.findByRole("region", { name: "Details" })).findByRole("link", { name: "ELM-001 Gateway" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Edit details" }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    const name = dialog.getByLabelText(/^Name/);
    await userEvent.clear(name);
    await userEvent.type(name, "Modes");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(MACHINE, { version: 5, name: "Modes" }));
  },
};

const PNG_SOURCE = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20" width="40" height="20"><rect width="40" height="20" fill="#0f766e"/></svg>';

/** Answers the export reads with a small SVG and Mermaid text. */
function mockExportReads() {
  spyOn(api, "getForBlob").mockImplementation(async (path: string) => {
    if (path.endsWith("/svg")) return new Blob([PNG_SOURCE], { type: "image/svg+xml" });
    return new Blob(["stateDiagram-v2\n"], { type: "text/plain" });
  });
}

/** Opens the Export menu and chooses an item (the menu is a popover outside the story's canvas). */
async function exportAs(canvas: ReturnType<typeof within>, item: string) {
  await userEvent.click(await canvas.findByRole("button", { name: "Export" }));
  await chooseMenuRow(item);
}

export const ExportingSvgAndMermaidAsksTheServerForTheStoredDiagram: Story = {
  beforeEach: () => { mockExportReads(); },
  play: async ({ canvasElement }) => {
    const names = captureDownloads();
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await exportAs(canvas, "SVG image");
    await waitFor(() => expect(names).toEqual(["SMD-001-gateway-modes.svg"]));
    expect(api.getForBlob).toHaveBeenCalledWith(`${MACHINE}/svg`);
    await exportAs(canvas, "Download Mermaid text");
    await waitFor(() => expect(names).toEqual(["SMD-001-gateway-modes.svg", "SMD-001-gateway-modes.mmd"]));
    expect(api.getForBlob).toHaveBeenCalledWith(`${MACHINE}/mermaid`);
  },
};

export const ExportingPngDrawsTheServersSvgAndCopyingPutsTheMermaidOnTheClipboard: Story = {
  beforeEach: () => {
    mockExportReads();
    Object.defineProperty(navigator, "clipboard", { value: { writeText: fn().mockResolvedValue(undefined) }, configurable: true });
  },
  play: async ({ canvasElement }) => {
    const download = nextDownload();
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await exportAs(canvas, "PNG image");
    await expect(await download).toBe("SMD-001-gateway-modes.png");
    await exportAs(canvas, "Copy Mermaid text");
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith("stateDiagram-v2\n"));
  },
};

export const ExportingSavesAPendingDrawingFirst: Story = {
  beforeEach: () => {
    mockExportReads();
    spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never);
  },
  play: async ({ canvasElement }) => {
    const names = captureDownloads();
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await exportAs(canvas, "SVG image");
    await waitFor(() => expect(names).toHaveLength(1));
    const put = (api.put as unknown as { mock: { invocationCallOrder: number[] } }).mock.invocationCallOrder[0];
    const read = (api.getForBlob as unknown as { mock: { calls: [string][]; invocationCallOrder: number[] } }).mock;
    expect(put).toBeLessThan(read.invocationCallOrder[read.calls.findIndex(([path]) => path.endsWith("/svg"))]);
  },
};

export const AFailedExportShowsAMessageAndDownloadsNothing: Story = {
  beforeEach: () => {
    spyOn(api, "getForBlob").mockImplementation(async () => { throw new ApiError(500, "Server error"); });
  },
  play: async ({ canvasElement }) => {
    const names = captureDownloads();
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await exportAs(canvas, "SVG image");
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith(`${MACHINE}/svg`));
    await waitFor(() => expect(canvas.getByRole("button", { name: "Export" })).toBeEnabled());
    expect(names).toEqual([]);
  },
};

/** The names of the actions a Selection card offers, in order. */
function actionNames(panel: ReturnType<typeof within>): string[] {
  const group = panel.getByRole("group", { name: "Actions" });
  return [...group.querySelectorAll("a, button")].map((el) => el.getAttribute("aria-label") ?? el.textContent ?? "");
}

/** A state's card offers Comment and Delete as icon buttons (the same set and icons as the block diagram's card); its fields are edited in place. */
export const AStateSelectionOffersItsActionsAsIconButtons: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    const panel = within(await canvas.findByRole("region", { name: "Selection" }));
    await expect(actionNames(panel)).toEqual(["Comment on this box", "Delete state…"]);
    for (const control of panel.getByRole("group", { name: "Actions" }).querySelectorAll("button")) await expect(control.textContent?.trim()).toBe("");
    await expect(buttonHeightViolations(canvasElement)).toEqual([]);
  },
};

/** A transition's card offers its actions as icon buttons: its fields are in the card, so there is no Edit. */
export const ATransitionSelectionOffersItsActionsAsIconButtons: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await openTab(canvas, "Outline");
    await userEvent.click(await canvas.findByRole("button", { name: /^Transition from STE-001 Idle to STE-002 Running/ }));
    const panel = within(await canvas.findByRole("region", { name: "Selection" }));
    await expect(actionNames(panel)).toEqual(["Comment on this connection", "Delete transition…"]);
  },
};

// --- Notes ---

/** Clicks empty canvas at a position inside the pane (a real pointer click, so the canvas reports its position). */
async function clickPane(canvasElement: HTMLElement, at: { x: number; y: number }) {
  const pane = canvasElement.querySelector(".react-flow__pane") as HTMLElement;
  const rect = pane.getBoundingClientRect();
  await userEvent.pointer({ keys: "[MouseLeft]", target: pane, coords: { clientX: rect.left + at.x, clientY: rect.top + at.y } });
}

/** The note card's fields (the card is the "Selection" region). */
const noteField = (canvas: ReturnType<typeof within>, name: string) => canvas.findByRole("combobox", { name });

/** A note on a state machine diagram with a leader to Idle, one to a transition and one to a spot. */
function modelWithNotes() {
  return buildStateMachineModel({
    notes: [
      buildNote({
        id: "nt-1", title: "Why", text: "Wait for the motor", leaders: [
          buildLeader({ id: "ld-1", kind: "state", state_id: "ste-1", x: null, y: null }),
          buildLeader({ id: "ld-2", kind: "transition", transition_id: "trn-1", x: null, y: null }),
          buildLeader({ id: "ld-3" }),
        ],
      }),
    ],
  });
}

export const AStoredNoteIsDrawnWithItsLeadersToAStateATransitionAndASpot: Story = {
  beforeEach: () => { mockArchitectureReads({ elements: [buildElement()], stateMachineModel: modelWithNotes() }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByLabelText("Why: Wait for the motor, node")).toBeInTheDocument();
    await waitFor(() => expect(canvasElement.querySelectorAll(".react-flow__edge.graph-leader").length).toBe(3));
    await expect(canvas.getByRole("button", { name: "Save diagram" })).toBeDisabled();
  },
};

export const AddNoteInTheMenuPlacesAnEmptyNoteSelectsItAndFocusesItsText: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await addFromMenu(canvas, "Add note");
    const text = await canvas.findByRole("textbox", { name: "Note text" });
    await waitFor(() => expect(text).toHaveFocus());
    await userEvent.type(text, "Check the limit");
    await userEvent.tab();
    await expect(await canvas.findByLabelText("Check the limit, node")).toBeInTheDocument();
    // A note is part of the drawing, so it is saved with it and nothing was stored at once.
    await expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled();
  },
};

export const NoteModePlacesANoteAtEachClickAndEscapeLeavesItAndNeverMeetsComment: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    const noteToggle = canvas.getByRole("button", { name: "Note" });
    const commentToggle = canvas.getByRole("button", { name: "Comment" });
    await userEvent.click(noteToggle);
    await expect(noteToggle).toHaveAttribute("aria-pressed", "true");
    await clickPane(canvasElement, { x: 40, y: 300 });
    const text = await canvas.findByRole("textbox", { name: "Note text" });
    await waitFor(() => expect(text).toHaveFocus());
    await userEvent.type(text, "First");
    await userEvent.tab();
    await expect(noteToggle).toHaveAttribute("aria-pressed", "true");
    await clickPane(canvasElement, { x: 300, y: 300 });
    await waitFor(() => expect(canvasElement.querySelectorAll(".graph-node-tone").length).toBe(2));
    await userEvent.click(commentToggle);
    await expect(noteToggle).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(noteToggle);
    await expect(commentToggle).toHaveAttribute("aria-pressed", "false");
    (document.activeElement as HTMLElement | null)?.blur();
    await userEvent.keyboard("{Escape}");
    await expect(noteToggle).toHaveAttribute("aria-pressed", "false");
    await clickPane(canvasElement, { x: 560, y: 300 });
    await expect(canvasElement.querySelectorAll(".graph-node-tone").length).toBe(2);
  },
};

export const ANoteWithALeaderToAStateAndOneToATransitionIsSavedWithTheDrawing: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await addFromMenu(canvas, "Add note");
    await userEvent.type(await canvas.findByRole("textbox", { name: "Note text" }), "Reason");
    await userEvent.tab();
    await userEvent.selectOptions(await noteField(canvas, "Tone"), "info");
    await userEvent.click(await canvas.findByRole("button", { name: "Add leader" }));
    await canvas.findByText("Leader 1");
    await userEvent.selectOptions(await noteField(canvas, "Points at"), "state:ste-1");
    await userEvent.click(canvas.getByRole("button", { name: "Select note" }));
    await userEvent.click(await canvas.findByRole("button", { name: "Add leader" }));
    await canvas.findByText("Leader 2");
    await userEvent.selectOptions(await noteField(canvas, "Points at"), "transition:trn-1");
    await userEvent.click(canvas.getByRole("button", { name: "Save diagram" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(
      `${MACHINE}/layout`,
      expect.objectContaining({
        version: 5,
        notes: [expect.objectContaining({
          id: null, text: "Reason", tone: "info",
          leaders: [
            expect.objectContaining({ id: null, kind: "state", state_id: "ste-1", transition_id: null, element_id: null, connection_id: null }),
            expect.objectContaining({ id: null, kind: "transition", transition_id: "trn-1", state_id: null }),
          ],
        })],
      }),
    ));
  },
};

export const ThePointsAtListOffersTheStatesAndTransitionsOfThisDiagramOnly: Story = {
  beforeEach: () => { mockArchitectureReads({ elements: [buildElement()], stateMachineModel: modelWithNotes() }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("tab", { name: "Outline" }));
    await userEvent.click(await canvas.findByRole("button", { name: "Leader 1" }));
    const list = await noteField(canvas, "Points at");
    const labels = within(list).getAllByRole("option").map((o) => o.textContent);
    await expect(labels).toContain("State: STE-001 Idle");
    await expect(labels).toContain("Transition: STE-001 Idle to STE-002 Running (start)");
    await expect(labels.some((l) => /^(Box|Connection):/.test(l ?? ""))).toBe(false);
    await expect(labels).toContain("A spot on the canvas");
  },
};

export const TheOutlineListsNotesAndWhatEachLeaderPointsAt: Story = {
  beforeEach: () => { mockArchitectureReads({ elements: [buildElement()], stateMachineModel: modelWithNotes() }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("tab", { name: "Outline" }));
    await userEvent.click(await canvas.findByRole("button", { name: "Why — Wait for the motor" }));
    await expect(canvas.getByText("· Points at STE-001 Idle")).toBeInTheDocument();
    await expect(canvas.getByText("· Points at transition STE-001 Idle to STE-002 Running (start)")).toBeInTheDocument();
    await expect(canvas.getByText("· Points at a spot")).toBeInTheDocument();
    await expect(await canvas.findByRole("textbox", { name: "Title" })).toHaveValue("Why");
  },
};

export const TheDeleteKeyRemovesASelectedNoteAtOnceAndUndoBringsItBack: Story = {
  beforeEach: () => { mockArchitectureReads({ elements: [buildElement()], stateMachineModel: modelWithNotes() }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const note = await canvas.findByLabelText("Why: Wait for the motor, node");
    note.focus();
    await userEvent.keyboard("{Enter}");
    await userEvent.keyboard("{Delete}");
    await waitFor(() => expect(canvas.queryByLabelText("Why: Wait for the motor, node")).toBeNull());
    // Nothing is asked and nothing is stored until Save; the removal is one undo step.
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled();
    await userEvent.click(canvas.getByRole("button", { name: "Undo" }));
    await expect(await canvas.findByLabelText("Why: Wait for the motor, node")).toBeInTheDocument();
  },
};

export const AnEndedDiagramCannotPlaceOrEditNotes: Story = {
  beforeEach: () => {
    mockArchitectureReads({ elements: [buildElement()], stateMachineModel: { ...modelWithNotes(), diagram: buildStateMachine({ is_ended: true }) } });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Note" })).toBeDisabled();
    const note = await canvas.findByLabelText("Why: Wait for the motor, node");
    note.focus();
    await userEvent.keyboard("{Enter}");
    await expect(await canvas.findByRole("textbox", { name: "Title" })).toBeDisabled();
    await expect(canvas.queryByRole("button", { name: "Add leader" })).toBeNull();
  },
};

/** Drags the node `id` by `dx`, `dy` screen pixels and returns how far its drawn frame moved. */
async function dragNode(canvasElement: HTMLElement, id: string, dx: number, dy: number) {
  const frameOf = () => canvasElement.querySelector(`.react-flow__node[data-id="${id}"]`) as HTMLElement;
  const before = frameOf().getBoundingClientRect();
  const x = before.left + before.width / 2;
  const y = before.top + before.height / 2;
  const steps = 8;
  const along = (i: number) => ({ clientX: x + (dx * i) / steps, clientY: y + (dy * i) / steps });
  await userEvent.pointer([
    { keys: "[MouseLeft>]", target: frameOf(), coords: along(0) },
    ...Array.from({ length: steps }, (_, i) => ({ target: frameOf(), coords: along(i + 1) })),
    { target: frameOf(), coords: along(steps) },
    { keys: "[/MouseLeft]", target: frameOf(), coords: along(steps) },
  ]);
  await new Promise((resolve) => setTimeout(resolve, 300));
  const after = frameOf().getBoundingClientRect();
  return { dx: Math.round(after.left - before.left), dy: Math.round(after.top - before.top) };
}

/**
 * Symbols dragged with Snap to grid off: the rule is stated on the stories below. They are split in two so each story drags few
 * enough symbols to finish within a test's time under load.
 */
const SNAP_OFF_GROUPS = {
  choicesAndInitials: ["a", "b", "c", "d", "h"],
  finalsAndStates: ["i", "j", "f", "g"],
} as const;

function snapOffStory(group: keyof typeof SNAP_OFF_GROUPS): Story {
  return {
    beforeEach: () => {
      mockArchitectureReads({
        stateMachineModel: buildStateMachineModel({
          states: [
            buildState({ id: "a", unique_code: "STE-010", name: "Plain choice", kind: "choice", x: 40, y: 40, width: 36, height: 36 }),
            buildState({ id: "b", unique_code: "STE-011", name: "Inside choice", kind: "choice", x: 240, y: 40, width: 36, height: 36, label: "Battery low?" }),
            buildState({ id: "c", unique_code: "STE-012", name: "Right choice", kind: "choice", x: 440, y: 40, width: 36, height: 36, label: "Battery low?", label_position: "right" }),
            buildState({ id: "d", unique_code: "STE-013", name: "Inside initial", kind: "initial", x: 40, y: 240, width: 20, height: 20, label: "Go" }),
            buildState({ id: "h", unique_code: "STE-017", name: "Plain initial", kind: "initial", x: 120, y: 240, width: 20, height: 20 }),
            buildState({ id: "i", unique_code: "STE-018", name: "Plain final", kind: "final", x: 160, y: 240, width: 28, height: 28 }),
            buildState({ id: "e", unique_code: "STE-014", name: "Frame", x: 240, y: 200, width: 720, height: 420 }),
            buildState({ id: "f", unique_code: "STE-015", name: "Inner", x: 280, y: 260, parent_state_id: "e", parent_state_code: "STE-014" }),
            buildState({ id: "g", unique_code: "STE-016", name: "Inner final", kind: "final", x: 460, y: 300, width: 28, height: 28, parent_state_id: "e", parent_state_code: "STE-014" }),
            buildState({ id: "j", unique_code: "STE-019", name: "Loose", x: 40, y: 340 }),
          ],
          transitions: [],
        }),
      });
      spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never);
    },
    play: async ({ canvasElement }) => {
      const ids = SNAP_OFF_GROUPS[group];
      const canvas = within(canvasElement);
      await canvas.findByLabelText("Frame, node");
      // The view fits itself to the nodes once they are measured; drag only after it has settled. The frame is large enough that
      // no drag reaches its edge (a state inside a frame cannot be dragged out of it).
      await new Promise((resolve) => setTimeout(resolve, 1500));
          for (const id of ids) await dragNode(canvasElement, id, 37, 31);
      await userEvent.click(canvas.getByRole("button", { name: "Save diagram" }));
      await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${MACHINE}/layout`, expect.anything()));
      const sent = (api.put as unknown as ReturnType<typeof fn>).mock.calls.find((call) => call[0] === `${MACHINE}/layout`)![1] as { states: { id: string; x: number; y: number }[] };
      for (const id of ids) {
        const stored = sent.states.find((s) => s.id === id)!;
        // Moved by about the pointer's distance (less the first step React Flow spends starting the drag), never onto a grid line.
        await expect(stored.x % 20).not.toBe(0);
        await expect(stored.y % 20).not.toBe(0);
      }
      // Every symbol moved by the same amount: the kind makes no difference.
      const moved = ids.map((id) => {
        const stored = sent.states.find((s) => s.id === id)!;
        const start = { a: [40, 40], b: [240, 40], c: [440, 40], d: [40, 240], h: [120, 240], i: [160, 240], j: [40, 340], f: [280, 260], g: [460, 300] }[id]!;
        return [stored.x - start[0], stored.y - start[1]];
      });
      for (const delta of moved) await expect(delta).toEqual(moved[0]);
    },
  };
}

/**
 * With Snap to grid off, a dropped symbol is stored where the pointer put it: the one rule for a choice, an initial and a final
 * symbol (plain, labelled inside and labelled beside), an ordinary state and a state inside a frame. Every box starts on the
 * grid and is moved by an amount that is not a grid step, so a snapped result would be a multiple of 20.
 */
export const WithSnapOffChoicesAndInitialsAreStoredWhereTheyAreDropped: Story = snapOffStory("choicesAndInitials");
export const WithSnapOffFinalsAndStatesAreStoredWhereTheyAreDropped: Story = snapOffStory("finalsAndStates");

/**
 * A symbol whose label inside it makes its drawn frame larger than its stored box (the frame grows around the box's centre) is
 * dragged by the pointer's distance each time, with Snap to grid off, on and off again: it never drifts up and to the left by
 * half the growth, as it did when the frame's corner was stored as the box.
 */
export const ALabelledSymbolMovesByTheDragWhateverTheSnapSetting: Story = {
  beforeEach: () => {
    mockArchitectureReads({
      stateMachineModel: buildStateMachineModel({
        states: [
          buildState({ id: "b", unique_code: "STE-011", name: "Inside choice", kind: "choice", x: 240, y: 200, width: 36, height: 36, label: "Battery low enough to charge?" }),
          buildState({ id: "k", unique_code: "STE-012", name: "Inside final", kind: "final", x: 640, y: 200, width: 28, height: 28, label: "Landed" }),
        ],
        transitions: [],
      }),
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Choice, node");
    await new Promise((resolve) => setTimeout(resolve, 1500));
    const frames = (id: string) => (canvasElement.querySelector(`.react-flow__node[data-id="${id}"]`) as HTMLElement).getBoundingClientRect();
    // The frame is larger than the stored box (36 units), which is what made the stored corner differ from the box.
    await expect(frames("b").width).toBeGreaterThan(60);
    const free: { dx: number; dy: number }[] = [];
    for (const snapOn of [false, true, false]) {
      try {
        localStorage.setItem("reqtrack.canvasSnapToGrid", snapOn ? "1" : "0");
        window.dispatchEvent(new StorageEvent("storage", { key: "reqtrack.canvasSnapToGrid" }));
      } catch { /* storage may be blocked; the next drag then uses the setting as it is */ }
      await new Promise((resolve) => setTimeout(resolve, 200));
      for (const id of ["b", "k"]) {
        const moved = await dragNode(canvasElement, id, 61, 43);
        if (!snapOn) free.push(moved);
      }
    }
    // Free drags move by the pointer's distance (less the first step React Flow spends starting a drag), every time.
    for (const moved of free) {
      await expect(Math.abs(moved.dx - free[0].dx)).toBeLessThanOrEqual(2);
      await expect(Math.abs(moved.dy - free[0].dy)).toBeLessThanOrEqual(2);
    }
    await expect(free[0].dx).toBeGreaterThan(40);
  },
};

/** The Selection card holds a state's and a transition's fields at a phone width and beside the drawing, and is never taller than the drawing. */
export const TheSelectionCardFitsAtEveryWidthAndNeverOutgrowsTheDrawing: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (const width of [320, 520, 1280]) {
      await page.viewport(width, 800);
      await select(canvas, "Idle");
      const stateCard = await canvas.findByRole("region", { name: "Selection" });
      await expectContainerFits(stateCard, "Selection card (state)");
      (await canvas.findByLabelText("start [ready], connection from Idle to Running")).focus();
      await userEvent.keyboard("{Enter}");
      const transitionCard = await canvas.findByRole("region", { name: "Selection" });
      await expectContainerFits(transitionCard, "Selection card (transition)");
      const drawing = canvasElement.querySelector<HTMLElement>(".react-flow");
      await expect(transitionCard.getBoundingClientRect().height).toBeLessThanOrEqual(drawing!.getBoundingClientRect().height + 1);
    }
  },
};

/** The transitions of the last drawing save, or undefined when none was sent. */
const savedTransitions = () => {
  const call = (api.put as unknown as { mock: { calls: [string, { transitions?: { id: string }[] }][] } }).mock.calls.find(([path]) => path.endsWith("/layout"));
  return call?.[1].transitions;
};

/** A transition drawn from one attach point to another keeps both ends: it is added and its drawing stored at once, leaving nothing unsaved. */
export const ATransitionDrawnBetweenAttachPointsKeepsBothEnds: Story = {
  beforeEach: () => { mockAddingTransitions(); spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const idle = await canvas.findByLabelText("Idle, node");
    const running = await canvas.findByLabelText("Running, node");
    await settled(canvasElement);
    const end = handleOf(running, "left");
    await drawFrom(canvasElement, idle, "bottom", centreOf(end), end);
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${MACHINE}/transitions`, expect.objectContaining({ source_state_id: "ste-1", target_state_id: "ste-2" })));
    await waitFor(() => expect(savedTransitions()).toEqual(expect.arrayContaining([expect.objectContaining({ id: "trn-9", source_point: "bottom", target_point: "left" })])));
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeDisabled());
  },
};

/** A transition released on another state's body keeps the end it was drawn from; the end on the body stays automatic. */
export const ATransitionReleasedOnAStateBodyLeavesThatEndAutomatic: Story = {
  beforeEach: () => { mockAddingTransitions(); spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const idle = await canvas.findByLabelText("Idle, node");
    const running = await canvas.findByLabelText("Running, node");
    await settled(canvasElement);
    await drawFrom(canvasElement, idle, "bottom", centreOf(running), running);
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${MACHINE}/transitions`, expect.objectContaining({ source_state_id: "ste-1", target_state_id: "ste-2" })));
    await waitFor(() => expect(savedTransitions()).toEqual(expect.arrayContaining([expect.objectContaining({ id: "trn-9", source_point: "bottom", target_point: null })])));
  },
};

/** A loop drawn on a state stores no ends: the loop's slot rule places it. */
export const ALoopDrawnOnAStateStoresNoEnds: Story = {
  beforeEach: () => { mockAddingTransitions(); spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const running = await canvas.findByLabelText("Running, node");
    await settled(canvasElement);
    const end = handleOf(running, "bottom");
    await drawFrom(canvasElement, running, "top", centreOf(end), end);
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${MACHINE}/transitions`, expect.objectContaining({ source_state_id: "ste-2", target_state_id: "ste-2" })));
    await new Promise((resolve) => setTimeout(resolve, 400));
    await expect(savedTransitions()).toBeUndefined();
  },
};


/** The box's top-left corner on the screen. */
const cornerOf = (el: Element) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top }; };

/** Auto arrange, top to bottom, stacks Idle above Running as one undo step; Undo returns to the saved layout. */
export const AutoArrangeIsOneUndoStep: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const idle = await canvas.findByLabelText("Idle, node");
    const running = await canvas.findByLabelText("Running, node");
    await settled(canvasElement);
    await expect(Math.abs(cornerOf(running).y - cornerOf(idle).y)).toBeLessThan(2);
    await userEvent.click(canvas.getByRole("button", { name: "Auto arrange" }));
    const menu = await within(document.body).findByRole("menu", { name: "Auto arrange direction" });
    await expectTextRows(menu, 2);
    await userEvent.click(within(menu).getByRole("menuitem", { name: "Top to bottom" }));
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() => expect(cornerOf(running).y).toBeGreaterThan(cornerOf(idle).y + 40));
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await userEvent.click(canvas.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(Math.abs(cornerOf(running).y - cornerOf(idle).y)).toBeLessThan(2));
    await expect(canvas.getByRole("button", { name: "Save diagram" })).toBeDisabled();
  },
};

/** A transition with a chosen attach point asks before Auto arrange returns it to Automatic, and the save sends it cleared. */
export const AutoArrangeAsksBeforeDiscardingARoute: Story = {
  beforeEach: () => {
    const base = buildStateMachineModel();
    mockArchitectureReads({
      elements: [buildElement()],
      stateMachineModel: { ...base, transitions: base.transitions.map((t) => (t.id === "trn-1" ? { ...t, source_point: "bottom" as const } : t)) },
    });
    spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await userEvent.click(canvas.getByRole("button", { name: "Auto arrange" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Left to right" }));
    const dialog = await within(document.body).findByRole("dialog", { name: "Arrange automatically?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Arrange" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save diagram" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(
      `${MACHINE}/layout`,
      expect.objectContaining({ transitions: expect.arrayContaining([expect.objectContaining({ id: "trn-1", source_point: null, target_point: null, points: [] })]) }),
    ));
  },
};


/** The Text tab holds the stored text instead of the drawing, and shows no drawing toolbar. */
export const TheTextTabShowsTheStoredTextInsteadOfTheDrawing: Story = {
  beforeEach: () => { mockArchitectureReads({ elements: [buildElement()], diagramText: buildDiagramText({ kind: "state", text: '@diagram state\n+start [initial]\nSTE-001 "Idle"\n' }) }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await openTab(canvas, "Text");
    await expect(await canvas.findByRole("textbox", { name: "Diagram text" })).toHaveValue('@diagram state\n+start [initial]\nSTE-001 "Idle"\n');
    await expect(canvas.queryByRole("button", { name: "Save diagram" })).toBeNull();
  },
};

/** Opening the Text tab with unsaved drawing changes asks first; Cancel stays on the drawing and keeps the changes. */
export const OpeningTheTextTabWithUnsavedChangesAsksFirst: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await openTab(canvas, "Text");
    const dialog = await within(document.body).findByRole("dialog", { name: "Unsaved drawing changes" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(within(document.body).queryByRole("dialog")).toBeNull());
    await expect(canvas.queryByRole("textbox", { name: "Diagram text" })).toBeNull();
    await expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled();
  },
};

/** Save drawing stores the layout and then opens the Text tab. */
export const SavingTheDrawingOpensTheTextTab: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 9 }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await openTab(canvas, "Text");
    await userEvent.click(await within(document.body).findByRole("button", { name: "Save drawing" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(expect.stringContaining("/layout"), expect.anything()));
    await expect(await canvas.findByRole("textbox", { name: "Diagram text" })).toBeInTheDocument();
  },
};

/** Discard changes drops the unsaved drawing and opens the Text tab without storing anything. */
export const DiscardingTheDrawingOpensTheTextTab: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 9 }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await openTab(canvas, "Text");
    await userEvent.click(await within(document.body).findByRole("button", { name: "Discard changes" }));
    await expect(await canvas.findByRole("textbox", { name: "Diagram text" })).toBeInTheDocument();
    await expect(api.put).not.toHaveBeenCalled();
    await openTab(canvas, "Drawing");
    await expect(await canvas.findByRole("button", { name: "Save diagram" })).toBeDisabled();
  },
};

/** Text typed in the tab is kept when the person looks at another tab and comes back. */
export const TheTypedTextSurvivesAChangeOfTab: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await openTab(canvas, "Text");
    await userEvent.type(await canvas.findByRole("textbox", { name: "Diagram text" }), "# note");
    await openTab(canvas, "Outline");
    await openTab(canvas, "Text");
    await expect((await canvas.findByRole("textbox", { name: "Diagram text" }) as HTMLTextAreaElement).value).toContain("# note");
  },
};

/** Applying a text reads the diagram again, so the drawing shows what was stored. */
export const ApplyingATextReadsTheDiagramAgain: Story = {
  beforeEach: () => {
    spyOn(api, "post").mockImplementation(async (path: string) => {
      if (path.endsWith("/text/preview")) return buildDiagramTextPreview({ kind: "state" }) as never;
      return { version: 9, kind: "state", changes: [], counts: { "create:element": 1 }, text: '@diagram state\n+start [initial]\nSTE-001 "Idle"\n' } as never;
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Idle, node");
    await openTab(canvas, "Text");
    await userEvent.click(await canvas.findByRole("button", { name: "Preview changes" }));
    await userEvent.click(await canvas.findByRole("button", { name: "Apply" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(expect.stringContaining("/text/apply"), expect.objectContaining({ confirm_removals: false })));
    const reads = (api.get as unknown as { mock: { calls: unknown[][] } }).mock.calls.filter(([path]) => String(path).endsWith("/state-machine-diagrams/smd-1/model"));
    await expect(reads.length).toBeGreaterThan(1);
  },
};

const SAVE_KEYS = isApplePlatform() ? "{Meta>}s{/Meta}" : "{Control>}s{/Control}";

/** Seeds the browser draft of a drawing with Idle moved right, made against `baseVersion`; the cleanup removes it. */
function seedMachineDraft(baseVersion: number): () => void {
  const stored = layoutFromModel(buildStateMachineModel());
  const moved = { ...stored, boxes: stored.boxes.map((box) => (box.id === "ste-1" ? { ...box, x: box.x + 60 } : box)) };
  writeEditorDraft("user-1", stateMachineDraftKey("smd-1"), { baseVersion, value: moved });
  return () => removeEditorDraft("user-1", stateMachineDraftKey("smd-1"));
}

/** With Auto-save on, an edit is stored once editing pauses, with no press of Save. */
export const AnEditIsSavedAutomaticallyOnceEditingPauses: Story = {
  args: { autoSaveDelayMs: 200 },
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${MACHINE}/layout`, expect.objectContaining({ version: 5 })));
    await waitFor(() => expect(canvas.getByRole("status", { name: "Save status" })).toHaveTextContent(/^Saved /));
  },
};

/** Unsaved edits kept in the browser come back when the diagram is opened again. */
export const AKeptDraftIsRestoredOnOpening: Story = {
  beforeEach: () => seedMachineDraft(5),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await expect(canvas.queryByRole("button", { name: "Reload state machine diagram" })).toBeNull();
  },
};

/** A draft made against an older version is restored but never stored over the newer save: the editor offers a reload. */
export const ADraftOfAnOlderVersionOffersAReload: Story = {
  args: { autoSaveDelayMs: 200 },
  beforeEach: () => {
    spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never);
    return seedMachineDraft(4);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Reload state machine diagram" })).toBeInTheDocument();
    await new Promise((done) => setTimeout(done, 600));
    await expect(api.put).not.toHaveBeenCalled();
  },
};

/** Command or Control with S stores the drawing. */
export const TheSaveKeyStoresTheDrawing: Story = {
  beforeEach: () => { spyOn(api, "put").mockResolvedValue(buildStateMachine({ version: 6 }) as never); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Idle");
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await userEvent.keyboard(SAVE_KEYS);
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${MACHINE}/layout`, expect.objectContaining({ version: 5 })));
  },
};

/** A person who may not edit the diagram reads it: no editing tool, no stored setting and no change in the Selection card. */
export const AReaderSeesADrawingWithNoEditingTools: Story = {
  beforeEach: () => { mockArchitectureReads({ elements: [buildElement()] }); asReader(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expectReaderPage(canvasElement, {
      heading: /./, noun: "State machine diagram",
      absent: ["Undo", "Redo", "Save diagram", "Add to diagram", "Arrange automatically", /^Note mode/],
    });
    await select(canvas, "Idle");
    await expect(canvas.queryByRole("button", { name: /^Delete/ })).toBeNull();
    await expect(canvas.queryByLabelText("Add transition to")).toBeNull();
    await userEvent.click(canvas.getByRole("button", { name: /^Diagram settings/ }));
    const body = within(document.body);
    await expect(await body.findByRole("switch", { name: /Snap to grid/ })).toBeInTheDocument();
    await expect(body.queryByRole("switch", { name: /Line hops/ })).toBeNull();
  },
};
