import type { Meta, StoryObj } from "@storybook/react-vite";
import { useMemo, useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { EditorHost } from "./EditorHost";
import type { WorkflowContent, WorkflowDetail } from "./types";
import { WorkflowSettingsPanel } from "./WorkflowSettingsPanel";
import {
  buildActor, buildBlueprintContent, buildContent, buildDetail, buildStep, buildStructureContent, fakeWorkflowApi, PROJECT_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

interface HostArgs {
  content: WorkflowContent;
  /** Fields of the workflow other than its content (the default failure mode, the lane labels). */
  detail?: Partial<WorkflowDetail>;
  editable: boolean;
  canChangeSettings: boolean;
  client?: ReturnType<typeof fakeWorkflowApi>;
  onChanged: () => void;
  context?: string;
  /** What another person saves when the story's "Another person saves" button is pressed. */
  elsewhere?: Partial<WorkflowDetail>;
}

/**
 * The panel over a real editor. A stored setting is kept and the workflow's version moves on after the page is told to
 * load it again, as the workflow page does.
 */
function Host({ content, detail, editable, canChangeSettings, client = fakeWorkflowApi(), onChanged, context, elsewhere }: HostArgs) {
  const [stored, setStored] = useState<Partial<WorkflowDetail>>({});
  const [version, setVersion] = useState(1);
  const keeping = useMemo(() => ({
    ...client,
    updateSettings: async (...args: Parameters<typeof client.updateSettings>) => {
      const saved = await client.updateSettings(...args);
      setStored((before) => ({ ...before, ...args[3] }));
      return saved;
    },
  }), [client]);
  const workflow = buildDetail({ content, ...detail, ...stored, row_version: version });
  return (
    <EditorHost client={keeping} scope={SCOPE} workflow={workflow}>
      {(editor, edited) => (
        <>
          <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
          {elsewhere && (
            <button type="button" onClick={() => { setStored((before) => ({ ...before, ...elsewhere })); setVersion((n) => n + 1); }}>
              Another person saves
            </button>
          )}
          <WorkflowSettingsPanel
            content={edited} editor={editor} editable={editable} canChangeSettings={canChangeSettings} client={keeping} scope={SCOPE}
            workflow={workflow} onChanged={() => { setVersion((n) => n + 1); onChanged(); }} context={context}
          />
        </>
      )}
    </EditorHost>
  );
}

/** The Configuration tab: the workflow's views, lane labels and failure handling, and the lists of pools, lanes, areas and stages. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/WorkflowSettingsPanel",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { content: buildBlueprintContent(), editable: true, canChangeSettings: true, onChanged: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Host>;

export const HoldsEverySettingTheCanvasesDoNot: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("heading", { name: /Workflow settings/ })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Edit workflow" })).not.toBeInTheDocument();
    for (const name of ["Lane labels", "Line names", "Connection routing", "Boundary event symbol", "Boundary event position"]) {
      await expect(canvas.getByRole("combobox", { name })).toBeEnabled();
    }
    await expect(canvas.getByRole("textbox", { name: "Default failure mode" })).toBeEnabled();
    await expect(canvas.getByRole("group", { name: "Visible views" })).toBeInTheDocument();
    await expect(canvas.getByRole("table", { name: "Pools and lanes" })).toBeInTheDocument();
    await expect(canvas.getByRole("table", { name: "Areas" })).toBeInTheDocument();
    await expect(canvas.getByRole("table", { name: "Stages" })).toBeInTheDocument();
  },
};

/** A view is hidden at once, and the last visible view cannot be hidden. */
export const HidingAView: Story = {
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("checkbox", { name: "Show the Service blueprint view" }));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
  },
};

export const TheLastVisibleViewStays: Story = {
  args: { content: buildContent({ hidden_views: ["bpmn", "blueprint"] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("checkbox", { name: "Show the Outline view" })).toBeDisabled();
    await expect(canvas.getByRole("checkbox", { name: "Show the BPMN view" })).toBeEnabled();
  },
};

export const AViewThatCannotBeStoredIsReported: Story = {
  args: { client: fakeWorkflowApi({ setViews: fn(async () => { throw new Error("offline"); }) }) },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("checkbox", { name: "Show the Service blueprint view" }));
    await expect(await within(document.body).findByText(/could not be changed|offline/)).toBeInTheDocument();
    await expect(args.onChanged).not.toHaveBeenCalled();
  },
};

export const ReadOnly: Story = {
  args: { editable: false, canChangeSettings: false, detail: { default_failure_description: "Stop the **work**." } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: "Edit workflow" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Show the BPMN view" })).toBeDisabled();
    for (const name of ["Lane labels", "Line names", "Connection routing", "Boundary event symbol", "Boundary event position"]) {
      await expect(canvas.getByRole("combobox", { name })).toBeDisabled();
    }
    // The failure mode is read as formatted text, with nothing to type in or save.
    await expect(canvas.getByText("work").tagName).toBe("STRONG");
    await expect(canvas.queryByRole("textbox", { name: "Default failure mode" })).not.toBeInTheDocument();
  },
};

/** A choice is stored as soon as it is made, with a confirmation, and the page is told to load the workflow again. */
export const AChoiceIsStoredAtOnce: Story = {
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Lane labels" }), "actor");
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
    await expect(await within(document.body).findByText("Setting saved.")).toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Lane labels" })).toHaveValue("actor");
    await expect(canvas.getByRole("combobox", { name: "Lane labels" })).toBeEnabled();
  },
};

const updateSettings = fn(async () => buildDetail());
/** Only the changed setting is sent, with the version it was based on. */
export const OnlyTheChangedSettingIsSent: Story = {
  args: { client: fakeWorkflowApi({ updateSettings }) },
  play: async ({ args, canvasElement }) => {
    updateSettings.mockClear();
    await userEvent.selectOptions(within(canvasElement).getByRole("combobox", { name: "Connection routing" }), "separate");
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
    await expect(updateSettings).toHaveBeenCalledWith(SCOPE, "workflow-1", 1, { connection_routing: "separate" });
  },
};

/** A save that fails shows the stored value again and says why. */
export const AFailedSaveShowsTheStoredValue: Story = {
  args: { client: fakeWorkflowApi({ updateSettings: fn(async () => { throw new Error("The server is offline."); }) }) },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Line names" }), "hidden");
    await expect(await within(document.body).findByText("The server is offline.")).toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Line names" })).toHaveValue("header");
    await expect(canvas.getByRole("combobox", { name: "Line names" })).toBeEnabled();
    await expect(args.onChanged).not.toHaveBeenCalled();
  },
};

/** Another person saved first: nothing is overwritten, and a Reload loads their change. */
export const AStaleSaveIsReported: Story = {
  args: { client: fakeWorkflowApi({ updateSettings: fn(async () => { throw new ApiError(409, "The workflow was changed by someone else."); }) }) },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Lane labels" }), "actor");
    const alert = await canvas.findByRole("alert");
    await expect(alert).toHaveTextContent("Another person changed this workflow first");
    await expect(canvas.getByRole("combobox", { name: "Lane labels" })).toHaveValue("name");
    await expect(args.onChanged).not.toHaveBeenCalled();
    await userEvent.click(within(alert).getByRole("button", { name: "Reload" }));
    await expect(args.onChanged).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(canvas.queryByRole("alert")).not.toBeInTheDocument());
  },
};

/** The default failure mode is typed freely and stored only by its one Save, which is unavailable until the text differs. */
export const TheFailureModeSavesOnRequest: Story = {
  args: { detail: { default_failure_description: "Stop the work." } },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "Save failure handling" })).toBeDisabled();
    await userEvent.type(canvas.getByRole("textbox", { name: "Default failure mode" }), " Tell the supervisor.");
    await expect(args.onChanged).not.toHaveBeenCalled();
    await expect(canvas.getByRole("button", { name: "Save failure handling" })).toBeEnabled();
    await userEvent.click(canvas.getByRole("button", { name: "Save failure handling" }));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalledTimes(1));
    await expect(await within(document.body).findByText("Default failure mode saved.")).toBeInTheDocument();
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save failure handling" })).toBeDisabled());
  },
};

/** A failure mode someone else changed while it was being edited is not overwritten: Save is unavailable until the draft is discarded. */
export const AFailureModeChangedElsewhereIsNotOverwritten: Story = {
  args: { detail: { default_failure_description: "Stop the work." }, elsewhere: { default_failure_description: "Evacuate." } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByRole("textbox", { name: "Default failure mode" }), " Tell the supervisor.");
    await expect(canvas.getByRole("button", { name: "Save failure handling" })).toBeEnabled();
    await userEvent.click(canvas.getByRole("button", { name: "Another person saves" }));
    const alert = await canvas.findByRole("alert");
    await expect(alert).toHaveTextContent("Another person changed the default failure mode");
    await expect(canvas.getByRole("button", { name: "Save failure handling" })).toBeDisabled();
    await userEvent.click(within(alert).getByRole("button", { name: "Discard my changes" }));
    await waitFor(() => expect(canvas.queryByRole("alert")).not.toBeInTheDocument());
    await expect(canvas.getByRole("textbox", { name: "Default failure mode" })).toHaveTextContent("Evacuate.");
  },
};

const failureUpdate = fn(async () => buildDetail());
/** Emptying the failure mode sends no handling step with it, since the server refuses a step with no description. */
export const AnEmptiedFailureModeClearsItsStep: Story = {
  args: {
    client: fakeWorkflowApi({ updateSettings: failureUpdate }),
    content: buildContent({ steps: [buildStep({ id: "step-1", name: "Stop", unique_code: "STP-001" })] }),
    detail: { default_failure_description: "Stop the work.", default_failure_step_id: "step-1" },
  },
  play: async ({ canvasElement }) => {
    failureUpdate.mockClear();
    const canvas = within(canvasElement);
    await userEvent.clear(canvas.getByRole("textbox", { name: "Default failure mode" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save failure handling" }));
    await waitFor(() => expect(failureUpdate).toHaveBeenCalledWith(
      SCOPE, "workflow-1", 1, { default_failure_description: "", default_failure_step_id: null },
    ));
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={960}
      render={(long) => {
        const base = buildStructureContent();
        const content = buildContent({
          lanes: base.lanes.map((lane) => ({
            ...lane, name: long ? `${STRESS_TEXT.word} ${lane.position}` : lane.name,
            actor: lane.actor ? buildActor({ ...lane.actor, name: long ? STRESS_TEXT.word : lane.actor.name }) : null,
          })),
          areas: base.areas.map((area) => ({
            ...area, name: long ? `${STRESS_TEXT.name} ${area.position}` : area.name, line_label: long ? STRESS_TEXT.name : area.line_label,
          })),
          stages: base.stages.map((stage) => ({ ...stage, name: long ? `${STRESS_TEXT.name} ${stage.position}` : stage.name })),
          steps: [buildStep({ name: long ? STRESS_TEXT.name : "Check", unique_code: "STP-001" })],
        });
        const detail = { default_failure_description: long ? `${STRESS_TEXT.name} ${STRESS_TEXT.name}` : "Stop the work." };
        return <Host {...args} content={content} detail={detail} context={long ? "of the long one" : "of the short one"} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

/** A real workflow's shape: a pool of two lanes with actors, areas and stages, and a default failure mode in Markdown. */
export const ARealisticWorkflow: Story = {
  args: {
    content: buildStructureContent(),
    detail: { default_failure_description: "Stop the work, make the aircraft safe and **plan the flight again**." },
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // The views have one help button between them.
    await expect(canvas.getAllByRole("button", { name: /Help: Visible views/ })).toHaveLength(1);
    await expect(canvas.queryByRole("button", { name: /Help: (Outline|BPMN|Service blueprint)/ })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Add" })).toBeInTheDocument();
    await expect(canvas.getAllByRole("textbox", { name: "Lane name" })).toHaveLength(2);
  },
};

/** The short settings share a row and the views are one group, so the settings take few lines. */
export const SettingsShareARow: Story = {
  args: { content: buildStructureContent() },
  decorators: [(Story) => <div style={{ width: 1000 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const top = (name: string) => canvas.getByText(name).getBoundingClientRect().top;
    await expect(Math.abs(top("Lane labels") - top("Line names"))).toBeLessThan(2);
    await expect(Math.abs(top("Line names") - top("Connection routing"))).toBeLessThan(2);
    await expect(canvas.getByRole("group", { name: "Visible views" })).toBeInTheDocument();
  },
};
