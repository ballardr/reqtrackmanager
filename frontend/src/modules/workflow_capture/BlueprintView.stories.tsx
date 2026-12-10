import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { BlueprintView } from "./BlueprintView";
import { EditorHost } from "./EditorHost";
import type { WorkflowContent } from "./types";
import type { ViewSelection } from "./ViewPanel";
import {
  BLUEPRINT_MARKERS, buildBlueprintContent, buildDetail, fakeWorkflowApi, mockSharedReads, PROJECT_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

interface HostArgs {
  content: WorkflowContent;
  editable: boolean;
  dirty: boolean;
  client?: ReturnType<typeof fakeWorkflowApi>;
  onExport: (format: "bpmn" | "svg" | "png") => void;
  selection: ViewSelection | null;
  context?: string;
}

/** The view over a real editor, keeping its own selection as the workflow page does. */
function Host({ content, editable, dirty, client = fakeWorkflowApi(), onExport, selection: first, context }: HostArgs) {
  const [selection, setSelection] = useState<ViewSelection | null>(first);
  const workflow = buildDetail({ content });
  return (
    <EditorHost client={client} scope={SCOPE} workflow={workflow} editable={editable}>
      {(editor, edited) => (
        <>
          <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
          <BlueprintView
            content={edited} editor={editor} editable={editable} client={client} scope={SCOPE} workflow={workflow}
            codeOf={(code) => code} selection={selection} onSelect={setSelection} dirty={dirty} downloading={false}
            onExport={onExport} onViewsChanged={fn()} context={context}
          />
        </>
      )}
    </EditorHost>
  );
}

/** The Service blueprint tab: the grid of stages and lanes with the panel beside it. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/BlueprintView",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  beforeEach: mockSharedReads,
  args: { content: buildBlueprintContent(), editable: true, dirty: false, onExport: fn(), selection: null },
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
    await expect(canvas.getByRole("heading", { name: /Workflow settings/ })).toBeInTheDocument();
  },
};

/** The grid zooms from the view: zooming out keeps the selection and the panel, and Fit shows the whole grid. */
export const ZoomsTheGridWithoutLosingTheSelection: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const grid = within(await canvas.findByRole("group", { name: "Service blueprint" }));
    await userEvent.click(grid.getByRole("button", { name: /Take the order/ }));
    await userEvent.click(canvas.getByRole("button", { name: "Zoom out" }));
    await expect(canvas.getByRole("button", { name: "Zoom 80%, reset to 100%" })).toBeInTheDocument();
    await expect(grid.getByRole("button", { name: /Take the order/ })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(canvas.getByRole("button", { name: "Fit to view" }));
    await expect(grid.getByRole("button", { name: /Take the order/ })).toHaveAttribute("aria-pressed", "true");
  },
};

/** A step the order leaves off the grid is listed and placed with a button. */
export const PlacesAStepNotOnTheGrid: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const list = within(await canvas.findByRole("list", { name: "Steps not on the grid" }));
    await expect(list.getByText(/Print a receipt/)).toBeInTheDocument();
    await userEvent.click(list.getByRole("button", { name: "Place Print a receipt" }));
    await waitFor(() => expect(canvas.queryByRole("list", { name: "Steps not on the grid" })).not.toBeInTheDocument());
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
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
    await userEvent.keyboard("{ArrowRight}");
    await expect(canvas.getByRole("button", { name: /Walk in.*Order stage/ })).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

export const ConnectsFromTheSelectedStep: Story = {
  args: { selection: { kind: "step", id: "step-1" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Connect from this step" }));
    const form = within(await within(document.body).findByRole("dialog", { name: "New connection" }));
    await userEvent.selectOptions(form.getByRole("combobox", { name: /^To step/ }), "step-3");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(await canvas.findByRole("heading", { name: /Connection/ })).toBeInTheDocument();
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
    await expect(canvas.queryByRole("button", { name: /^Place / })).not.toBeInTheDocument();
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
        return <Host {...args} content={content} context={long ? "of the long one" : "of the short one"} client={fakeWorkflowApi({ markers: async () => BLUEPRINT_MARKERS })} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
