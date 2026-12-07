import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { WorkflowVersionsCard } from "./WorkflowVersionsCard";
import { buildVersion, buildVersionDetail, fakeWorkflowApi, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";

const VERSIONS = [
  buildVersion({ id: "version-2", version_no: 2, event: "saved", comment: "", is_active: false }),
  buildVersion({ is_active: true }),
];

/** The kept versions of a workflow and their restore. */
const meta: Meta<typeof WorkflowVersionsCard> = {
  title: "Modules/WorkflowCapture/WorkflowVersionsCard",
  component: WorkflowVersionsCard,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: {
    client: fakeWorkflowApi({ versions: async () => VERSIONS }),
    scope: { kind: "project", projectId: PROJECT_ID },
    workflowId: WORKFLOW_ID,
    rowVersion: 3,
    canRestore: true,
    refreshKey: "1",
    onRestored: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof WorkflowVersionsCard>;

export const ListsAndShowsAVersion: Story = {
  args: { client: fakeWorkflowApi({ versions: async () => VERSIONS, version: fn(async () => buildVersionDetail()) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Versions" });
    await expect(within(table).getByText("Activated")).toBeInTheDocument();
    await expect(within(table).getByText("Active")).toBeInTheDocument();
    await userEvent.click(within(table).getByRole("button", { name: "Version 1 actions" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "View" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Version 1" }));
    await expect(dialog.getByRole("table", { name: "Steps of Outline" })).toBeInTheDocument();
  },
};

/** Where steps with links would be removed, the person chooses before the restore runs. */
export const RestoreAsksAboutLinkedSteps: Story = {
  args: {
    client: fakeWorkflowApi({
      versions: async () => VERSIONS,
      restoreVersion: fn(async (_scope, _workflow, _version, _row, linked) => {
        if (!linked) throw new ApiError(409, "These steps have links or comments.", { code: "steps_in_use", steps: ["STP-003"] });
        return undefined as never;
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const restore = async () => {
      const dialog = within(await within(document.body).findByRole("dialog", { name: "Restore version 1?" }));
      await userEvent.click(dialog.getByRole("button", { name: "Restore" }));
    };
    await userEvent.click(await canvas.findByRole("button", { name: "Version 1 actions" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Restore" }));
    await restore();
    await expect(await within(document.body).findByText(/STP-003/)).toBeInTheDocument();
    await userEvent.selectOptions(within(document.body).getByRole("combobox", { name: "These steps" }), "delete");
    await restore();
    await waitFor(() => expect(args.client.restoreVersion).toHaveBeenLastCalledWith(
      expect.anything(), WORKFLOW_ID, "version-1", 3, "delete",
    ));
    await waitFor(() => expect(args.onRestored).toHaveBeenCalled());
  },
};

export const ReaderCannotRestore: Story = {
  args: { canRestore: false },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Version 1 actions" }));
    await expect(within(document.body).getByRole("menuitem", { name: "View" })).toBeInTheDocument();
    await expect(within(document.body).queryByRole("menuitem", { name: "Restore" })).not.toBeInTheDocument();
  },
};

export const NoVersions: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/No versions are kept yet/)).toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={900}
      render={(long) => (
        <WorkflowVersionsCard
          {...args}
          client={fakeWorkflowApi({
            versions: async () => [1, 2].map((n) => buildVersion({
              id: `version-${n}`, version_no: n, is_active: n === 1,
              comment: long ? STRESS_TEXT.name : "Agreed",
              created_by: { type: "user", id: `user-${n}`, label: long ? STRESS_TEXT.word : "Avery", member_count: null, exists: true },
            })),
          })}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table", { name: "Versions" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
