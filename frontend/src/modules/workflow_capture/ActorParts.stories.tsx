import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { ItemRow } from "../../components/ItemRow";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { ActorLink, LaneActorField } from "./ActorParts";
import type { Lane } from "./types";
import { buildActor, fakeWorkflowApi, LOCKED_ACTOR, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };
const LANE: Lane = {
  id: "lane-1", name: "Pilot", kind: "lane", position: 0, diagram_element_id: null, area: null, actor: null,
};

/** A lane's actor beside a diagram editor, where choosing a record saves it. */
const meta: Meta<typeof LaneActorField> = {
  title: "Modules/WorkflowCapture/ActorParts",
  component: LaneActorField,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: {
    client: fakeWorkflowApi(), scope: SCOPE, workflowId: WORKFLOW_ID, diagramId: "diagram-1", lane: LANE,
    editable: true, pending: false, onSaved: fn(),
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof LaneActorField>;

export const ChoosingARecordSavesIt: Story = {
  play: async ({ args, canvasElement }) => {
    const actor = within(canvasElement).getByRole("combobox", { name: "Actor" });
    await waitFor(() => expect(actor).toBeEnabled());
    await userEvent.selectOptions(actor, "persona:persona-1");
    await waitFor(() => expect(args.client.setLaneActor).toHaveBeenCalledWith(
      SCOPE, WORKFLOW_ID, "diagram-1", "lane-1", { type: "persona", id: "persona-1" },
    ));
    await expect(args.onSaved).toHaveBeenCalled();
  },
};

export const ChoosingNoActorRemovesIt: Story = {
  args: { lane: { ...LANE, actor: buildActor() } },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const actor = canvas.getByRole("combobox", { name: "Actor" });
    await waitFor(() => expect(actor).toBeEnabled());
    await expect(canvas.getByRole("link", { name: /Field pilot/ })).toBeInTheDocument();
    await userEvent.selectOptions(actor, "");
    await waitFor(() => expect(args.client.setLaneActor).toHaveBeenCalledWith(SCOPE, WORKFLOW_ID, "diagram-1", "lane-1", null));
  },
};

export const ARefusalIsReported: Story = {
  args: {
    client: fakeWorkflowApi({
      setLaneActor: fn(async () => {
        throw new ApiError(400, "That record cannot be named as an actor here.");
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const actor = within(canvasElement).getByRole("combobox", { name: "Actor" });
    await waitFor(() => expect(actor).toBeEnabled());
    await userEvent.selectOptions(actor, "persona:persona-1");
    await expect(await within(document.body).findByText("That record cannot be named as an actor here.")).toBeInTheDocument();
    await expect(args.onSaved).not.toHaveBeenCalled();
  },
};

export const WaitsForUnsavedChanges: Story = {
  args: { pending: true, lane: { ...LANE, actor: buildActor() } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("combobox")).not.toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /Field pilot/ })).toBeInTheDocument();
    await expect(canvas.getByText("Save the diagram to change the actor.")).toBeInTheDocument();
  },
};

export const AnActorThatCannotBeOpened: Story = {
  args: { editable: false, lane: { ...LANE, actor: LOCKED_ACTOR } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("An actor that is not available to you")).toBeInTheDocument();
    await expect(canvas.queryByRole("link")).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={360}
      render={(long) => {
        const actor = buildActor({ name: long ? STRESS_TEXT.word : "Pilot", code: long ? STRESS_TEXT.code : "PER-001" });
        return (
          <div className="stack">
            <LaneActorField {...args} client={fakeWorkflowApi({ actorOptions: async () => ({ records: [actor] }) })} lane={{ ...LANE, actor }} />
            <ItemRow data-stress-row actions={<button type="button" className="btn btn-sm">Edit</button>}>
              <ActorLink actor={actor} scope={SCOPE} />
            </ItemRow>
          </div>
        );
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
