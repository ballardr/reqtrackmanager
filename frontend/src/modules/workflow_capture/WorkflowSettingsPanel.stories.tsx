import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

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
  client?: ReturnType<typeof fakeWorkflowApi>;
  onViewsChanged: () => void;
  context?: string;
}

/** The panel over a real editor. */
function Host({ content, detail, editable, client = fakeWorkflowApi(), onViewsChanged, context }: HostArgs) {
  const workflow = buildDetail({ content, ...detail });
  return (
    <EditorHost client={client} scope={SCOPE} workflow={workflow}>
      {(editor, edited) => (
        <>
          <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
          <WorkflowSettingsPanel
            content={edited} editor={editor} editable={editable} client={client} scope={SCOPE} workflow={workflow}
            onViewsChanged={onViewsChanged} onEditWorkflow={fn()} context={context}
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
  args: { content: buildBlueprintContent(), editable: true, onViewsChanged: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Host>;

export const HoldsEverySettingTheCanvasesDoNot: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("heading", { name: /Workflow settings/ })).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Edit workflow" })).toBeInTheDocument();
    await expect(canvas.getByRole("group", { name: "Visible views" })).toBeInTheDocument();
    await expect(canvas.getByRole("list", { name: "Pools and lanes" })).toBeInTheDocument();
    await expect(canvas.getByRole("list", { name: "Areas" })).toBeInTheDocument();
    await expect(canvas.getByRole("list", { name: "Stages" })).toBeInTheDocument();
  },
};

/** A view is hidden at once, and the last visible view cannot be hidden. */
export const HidingAView: Story = {
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("checkbox", { name: "Show the Service blueprint view" }));
    await waitFor(() => expect(args.onViewsChanged).toHaveBeenCalled());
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
    await expect(args.onViewsChanged).not.toHaveBeenCalled();
  },
};

export const ReadOnly: Story = {
  args: { editable: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: "Edit workflow" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Show the BPMN view" })).toBeDisabled();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={420}
      render={(long) => {
        const base = buildStructureContent();
        const content = buildContent({
          lanes: base.lanes.map((lane) => ({
            ...lane, name: long ? `${STRESS_TEXT.word} ${lane.position}` : lane.name,
            actor: lane.actor ? buildActor({ ...lane.actor, name: long ? STRESS_TEXT.word : lane.actor.name }) : null,
          })),
          areas: base.areas.map((area) => ({ ...area, name: long ? `${STRESS_TEXT.name} ${area.position}` : area.name })),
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
    // The failure mode is formatted text, never its marks, and the views have one help button between them.
    await expect(canvas.getByText("plan the flight again").tagName).toBe("STRONG");
    await expect(canvas.queryByText(/\*\*/)).not.toBeInTheDocument();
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
