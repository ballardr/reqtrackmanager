import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ItemRow } from "../../components/ItemRow";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { actorChoiceOf } from "./actorChoice";
import { ActorLink, ActorSelect } from "./ActorParts";
import type { LaneActor } from "./types";
import { buildActor, fakeWorkflowApi, LOCKED_ACTOR, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

/** Holds the choice the way a form does, so the select shows what was chosen. */
function Host({ actor, onChange, client = fakeWorkflowApi(), disabled }: {
  actor: LaneActor | null;
  onChange: (value: string, records: readonly LaneActor[]) => void;
  client?: ReturnType<typeof fakeWorkflowApi>;
  disabled?: boolean;
}) {
  const [value, setValue] = useState(actorChoiceOf(actor));
  return (
    <ActorSelect
      client={client} scope={SCOPE} workflowId={WORKFLOW_ID} current={actor} value={value} disabled={disabled}
      onChange={(chosen, records) => { setValue(chosen); onChange(chosen, records); }}
    />
  );
}

/** The field that chooses the record a lane stands for. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/ActorParts",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { actor: null, onChange: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Host>;

export const ChoosingARecord: Story = {
  play: async ({ args, canvasElement }) => {
    const actor = within(canvasElement).getByRole("combobox", { name: "Actor" });
    await waitFor(() => expect(actor).toBeEnabled());
    await userEvent.selectOptions(actor, "persona:persona-1");
    await expect(args.onChange).toHaveBeenCalledWith("persona:persona-1", expect.any(Array));
  },
};

export const ChoosingNoActor: Story = {
  args: { actor: buildActor() },
  play: async ({ args, canvasElement }) => {
    const actor = within(canvasElement).getByRole("combobox", { name: "Actor" });
    await waitFor(() => expect(actor).toBeEnabled());
    await userEvent.selectOptions(actor, "");
    await expect(args.onChange).toHaveBeenCalledWith("", expect.any(Array));
  },
};

export const AnActorThatCannotBeOpened: Story = {
  args: { actor: LOCKED_ACTOR, disabled: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Actor" })).toBeDisabled();
    await expect(canvas.getByRole("option", { name: "An actor that is not available to you" })).toBeInTheDocument();
  },
};

export const OptionsThatCannotBeLoaded: Story = {
  args: {
    client: fakeWorkflowApi({ actorOptions: fn(async () => { throw new Error("offline"); }) }),
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/offline|could not be loaded/)).toBeInTheDocument();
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
            <Host {...args} actor={actor} client={fakeWorkflowApi({ actorOptions: async () => ({ records: [actor] }) })} />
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
