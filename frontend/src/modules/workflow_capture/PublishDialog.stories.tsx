import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { PublishDialog } from "./PublishDialog";
import {
  buildActor, buildCall, buildPublishPreview, fakeWorkflowApi, LOCKED_ACTOR, LOCKED_CALL, ORG_ID, PROJECT_ID, WORKFLOW_ID,
} from "./workflowFixtures";

/** The preview and choices before a project's workflow is published to the organisation. */
const meta: Meta<typeof PublishDialog> = {
  title: "Modules/WorkflowCapture/PublishDialog",
  component: PublishDialog,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: {
    client: fakeWorkflowApi(), projectId: PROJECT_ID, workflow: { id: WORKFLOW_ID, unique_code: "WFL-001" },
    onClose: fn(), onPublished: fn(),
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof PublishDialog>;

const dialogOf = async () => within(await within(document.body).findByRole("dialog", { name: /^Publish / }));

/** A call with no organisation copy needs no choice: it is said that the call is left out. */
export const LeavesOutACallWithNoCopy: Story = {
  args: {
    client: fakeWorkflowApi({
      publishPreview: fn(async () => buildPublishPreview({
        calls: [{
          step_id: "step-2", step_code: "STP-002", step_name: "Fly the pattern", diagram_name: "Outline",
          call: LOCKED_CALL, organization_copy: null, organization_diagram_name: null,
        }],
      })),
    }),
  },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await expect(await dialog.findByText(/calls a diagram that is not available to you/)).toHaveTextContent(
      "published without the call",
    );
    await expect(requiredCaptions(document.querySelector("[role=dialog]")!)).toEqual([]);
    await userEvent.click(dialog.getByRole("button", { name: "Publish" }));
    await waitFor(() => expect(args.client.publish).toHaveBeenCalledWith(
      PROJECT_ID, WORKFLOW_ID, expect.objectContaining({ calls: { "step-2": "task" } }),
    ));
    await expect(args.onPublished).toHaveBeenCalled();
  },
};

/** An archived copy cannot be replaced, so a separate one is made. */
export const BesideAnArchivedCopy: Story = {
  args: {
    client: fakeWorkflowApi({
      publishPreview: fn(async () => buildPublishPreview({
        calls: [],
        target: {
          id: "org-workflow-1", organization_id: ORG_ID, unique_code: "WFL-100", title: "Inspect a turbine", status: "archived", row_version: 7,
          changed_since_publish: false, versions_since_publish: 0, removed_linked_steps: [],
        },
      })),
    }),
  },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await expect(await dialog.findByText(/is archived, so a separate copy is made/)).toBeInTheDocument();
    await expect(dialog.queryByRole("combobox", { name: "Publish as" })).not.toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Publish" }));
    await waitFor(() => expect(args.client.publish).toHaveBeenCalledWith(
      PROJECT_ID, WORKFLOW_ID, expect.objectContaining({ mode: "new", target_row_version: null }),
    ));
  },
};

export const ARefusalKeepsTheDialogOpen: Story = {
  args: {
    client: fakeWorkflowApi({
      publishPreview: fn(async () => buildPublishPreview({ calls: [] })),
      publish: fn(async () => {
        throw new ApiError(409, "This record was changed by someone else.");
      }),
    }),
  },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    const publish = await dialog.findByRole("button", { name: "Publish" });
    await waitFor(() => expect(publish).toBeEnabled());
    await userEvent.click(publish);
    await expect(await dialog.findByText("This record was changed by someone else.")).toBeInTheDocument();
    // The preview is read again, in case it is what was out of date.
    await waitFor(() => expect(args.client.publishPreview).toHaveBeenCalledTimes(2));
    await expect(args.onPublished).not.toHaveBeenCalled();
  },
};

export const LongText: Story = {
  args: {
    client: fakeWorkflowApi({
      publishPreview: fn(async () => buildPublishPreview({
        pictures: [`${STRESS_TEXT.word}.png`],
        calls: [{
          step_id: "step-2", step_code: "STP-002", step_name: STRESS_TEXT.name, diagram_name: "Outline",
          call: buildCall({ title: STRESS_TEXT.word, diagram_name: STRESS_TEXT.name }),
          organization_copy: {
            id: "org-workflow-1", locked: false, unique_code: "WFL-100", title: STRESS_TEXT.word, project_id: null,
            organization_id: "org-1",
          },
          organization_diagram_name: STRESS_TEXT.name,
        }],
        target: {
          id: "org-workflow-1", organization_id: ORG_ID, unique_code: "WFL-100", title: STRESS_TEXT.word, status: "draft", row_version: 7,
          changed_since_publish: true, versions_since_publish: 1, removed_linked_steps: ["STP-040", "STP-041"],
        },
      })),
    }),
  },
  play: async () => {
    const dialog = await dialogOf();
    await expect(await dialog.findByText(/Pictures copied/)).toBeInTheDocument();
    const frame = document.querySelector("[role=dialog]")!;
    await expect(frame.scrollWidth).toBeLessThanOrEqual(frame.clientWidth);
  },
};

/** A lane naming a record of the project is listed: the copy keeps its name and has no actor. */
export const ListsTheActorsLeftOut: Story = {
  args: {
    client: fakeWorkflowApi({
      publishPreview: fn(async () => buildPublishPreview({
        calls: [],
        cleared_actors: [
          { diagram_name: "Outline", lane_name: "Pilot", actor: buildActor() },
          { diagram_name: "Outline", lane_name: STRESS_TEXT.word, actor: LOCKED_ACTOR },
        ],
      })),
    }),
  },
  play: async () => {
    const dialog = await dialogOf();
    const list = await dialog.findByRole("list", { name: "Actors left out" });
    const rows = within(list).getAllByRole("listitem");
    await expect(rows[0]).toHaveTextContent(/Outline · Pilot: Persona .*PER-001 Field pilot/);
    await expect(rows[1]).toHaveTextContent("an actor that is not available to you");
    await expect(list.scrollWidth).toBeLessThanOrEqual(list.clientWidth);
  },
};
