import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { EditorHost } from "./EditorHost";
import type { WorkflowContent } from "./types";
import { WorkflowSettingsPanel } from "./WorkflowSettingsPanel";
import { buildActor, buildBlueprintContent, buildContent, buildDetail, buildLane, buildStep, fakeWorkflowApi, PROJECT_ID } from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

interface HostArgs {
  content: WorkflowContent;
  editable: boolean;
  client?: ReturnType<typeof fakeWorkflowApi>;
  onViewsChanged: () => void;
  context?: string;
}

/** The panel over a real editor. */
function Host({ content, editable, client = fakeWorkflowApi(), onViewsChanged, context }: HostArgs) {
  const workflow = buildDetail({ content });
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
        const content = buildContent({
          lanes: [buildLane({ name: long ? STRESS_TEXT.word : "Pilot", actor: buildActor({ name: long ? STRESS_TEXT.word : "Field pilot" }) })],
          steps: [buildStep({ name: long ? STRESS_TEXT.name : "Check", unique_code: "STP-001" })],
        });
        return <Host {...args} content={content} context={long ? "of the long one" : "of the short one"} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
