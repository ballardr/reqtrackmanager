import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { BpmnImportDialog } from "./BpmnImportDialog";
import { buildDetail, fakeWorkflowApi, PROJECT_ID } from "./workflowFixtures";

const FILE = () => new File(["<definitions/>"], "admit.bpmn", { type: "application/xml" });

/** Creates a draft workflow from a BPMN 2.0 file after a preview of what it would create and leave out. */
const meta: Meta<typeof BpmnImportDialog> = {
  title: "Modules/WorkflowCapture/BpmnImportDialog",
  component: BpmnImportDialog,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { client: fakeWorkflowApi(), scope: { kind: "project", projectId: PROJECT_ID }, onImported: fn(), onClose: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof BpmnImportDialog>;

const dialogOf = async () => within(await within(document.body).findByRole("dialog", { name: "Import BPMN file" }));

export const PreviewsThenImports: Story = {
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await expect(requiredCaptions(document.querySelector("[role=dialog]")!)).toEqual(["File", "Title"]);
    await expect(dialog.getByRole("button", { name: "Import" })).toBeDisabled();
    await userEvent.upload(dialog.getByLabelText("File"), FILE());
    const preview = within(await dialog.findByLabelText("What the import creates"));
    await expect(preview.getByText(/6 steps, 1 pool, 2 lanes and 5 connections \(2 more follow/)).toBeInTheDocument();
    await expect(preview.getByText(/positions in the file are not kept/)).toBeInTheDocument();
    await expect(preview.getByRole("list", { name: "Content not carried over" })).toHaveTextContent("data store: 1");
    await expect(dialog.getByRole("textbox", { name: "Workflow title" })).toHaveValue("Admit a patient");
    await userEvent.click(dialog.getByRole("button", { name: "Import" }));
    await waitFor(() => expect(args.client.importBpmn).toHaveBeenCalledWith(args.scope, "<definitions/>", "Admit a patient"));
    await waitFor(() => expect(args.onImported).toHaveBeenCalledWith(expect.objectContaining({ id: "workflow-9" })));
  },
};

export const ARefusedFileIsExplained: Story = {
  args: {
    client: fakeWorkflowApi({
      previewBpmnImport: fn(async () => { throw new ApiError(400, "The file is not a BPMN 2.0 document."); }),
    }),
  },
  play: async () => {
    const dialog = await dialogOf();
    await userEvent.upload(dialog.getByLabelText("File"), FILE());
    await expect(await dialog.findByText("The file is not a BPMN 2.0 document.")).toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Import" })).toBeDisabled();
  },
};

export const WarningsAreListed: Story = {
  args: {
    client: fakeWorkflowApi({
      previewBpmnImport: fn(async () => ({
        title: "Admit a patient", pools: 0, lanes: 0, steps: 1, connections: 0, implied_connections: 0, dropped: [],
        positions_discarded: false, warnings: ["A message flow has no target."],
      })),
    }),
  },
  play: async () => {
    const dialog = await dialogOf();
    await userEvent.upload(dialog.getByLabelText("File"), FILE());
    await expect(await dialog.findByRole("list", { name: "Warnings" })).toHaveTextContent("A message flow has no target.");
  },
};

export const ALongTitleStaysInTheDialog: Story = {
  args: {
    client: fakeWorkflowApi({
      previewBpmnImport: fn(async () => ({
        title: STRESS_TEXT.name, pools: 1, lanes: 0, steps: 1, connections: 0, implied_connections: 0,
        dropped: [{ kind: STRESS_TEXT.word, count: 1 }], positions_discarded: false, warnings: [STRESS_TEXT.name],
      })),
      importBpmn: fn(async () => buildDetail()),
    }),
  },
  play: async () => {
    const dialog = await dialogOf();
    await userEvent.upload(dialog.getByLabelText("File"), FILE());
    await dialog.findByLabelText("What the import creates");
    const frame = document.querySelector("[role=dialog]")!;
    await expect(frame.scrollWidth).toBeLessThanOrEqual(frame.clientWidth);
  },
};
