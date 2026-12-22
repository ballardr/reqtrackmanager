import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { freshArgs } from "../testing/freshArgs";
import {
  buildStaleEffective, buildStalePolicy, buildStalePolicyApi, buildStaleRow, STALE_TYPES,
} from "../testing/stalePolicyFixtures";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { withRouter, withToast } from "../testing/storybook-helpers";
import { TextStress } from "../testing/TextStress";
import { StalePolicySection } from "./StalePolicySection";

const fakes = freshArgs({ api: () => buildStalePolicyApi() });

/**
 * The "Inactive records" group of the Lifecycle settings: thresholds per record type, the thresholds in force with the source
 * of each, and an Add control that opens the dialog.
 */
const meta: Meta<typeof StalePolicySection> = {
  title: "Components/StalePolicySection",
  component: StalePolicySection,
  decorators: [withRouter("/"), withToast()],
  beforeEach: fakes.beforeEach,
  args: { ...fakes.args },
};
export default meta;

type Story = StoryObj<typeof StalePolicySection>;

/** A tier with no row says so and lists nothing in force. */
export const NothingSet: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("No threshold is set here.")).toBeInTheDocument();
    await expect(canvas.getByText("No inactivity threshold applies to any record type.")).toBeInTheDocument();
  },
};

/** Adding a row sends its values, shows it in the table and says so. */
export const AddingAThreshold: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add threshold" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add threshold" }));
    await userEvent.selectOptions(dialog.getByLabelText(/^Record type/), "requirement");
    await userEvent.type(dialog.getByLabelText(/^Remind after/), "14");
    await userEvent.type(dialog.getByLabelText(/^Abandon after/), "60");
    await userEvent.selectOptions(await dialog.findByLabelText(/^Reason recorded/), "reason-1");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.api!.set).toHaveBeenCalledWith({
      artefact_type: "requirement", remind_after_days: 14, abandon_after_days: 60, post_comment: false, abandon_reason_id: "reason-1",
    }));
    const table = within(await canvas.findByRole("table", { name: "Inactivity thresholds by record type" }));
    await expect(table.getByText("Requirement")).toBeInTheDocument();
    await expect(table.getByText("Lapsed")).toBeInTheDocument();
  },
};

/** An abandon threshold that is not later than the reminder is refused before anything is sent. */
export const AbandonMustBeLaterThanTheReminder: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add threshold" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add threshold" }));
    await userEvent.type(dialog.getByLabelText(/^Remind after/), "30");
    await userEvent.type(dialog.getByLabelText(/^Abandon after/), "30");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(await dialog.findByText(/must be a whole number later than the reminder/)).toBeInTheDocument();
    await expect(args.api!.set).not.toHaveBeenCalled();
  },
};

/** A record type that cannot be abandoned offers a reminder only. */
export const ATypeThatCannotBeAbandonedTakesAReminderOnly: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add threshold" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add threshold" }));
    await userEvent.selectOptions(dialog.getByLabelText(/^Record type/), "compliance_assessment");
    await expect(dialog.queryByLabelText(/^Abandon after/)).not.toBeInTheDocument();
    await expect(dialog.getByText(/cannot be abandoned/)).toBeInTheDocument();
  },
};

/** A row is edited from its menu, and its record type stays fixed. */
export const EditingAThreshold: Story = {
  args: { api: buildStalePolicyApi(buildStalePolicy({ rows: [buildStaleRow()] })) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Actions for Requirement inactivity threshold" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Edit threshold" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Edit threshold" }));
    await expect(dialog.getByLabelText(/^Record type/)).toBeDisabled();
    await userEvent.clear(dialog.getByLabelText(/^Remind after/));
    await userEvent.type(dialog.getByLabelText(/^Remind after/), "7");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.api!.set).toHaveBeenCalledWith(expect.objectContaining({ artefact_type: "requirement", remind_after_days: 7 })));
  },
};

/** Removing a row asks first, then takes it from the table. */
export const RemovingAThreshold: Story = {
  args: { api: buildStalePolicyApi(buildStalePolicy({ rows: [buildStaleRow()] })) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Actions for Requirement inactivity threshold" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Remove threshold" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Remove threshold" }));
    await userEvent.click(dialog.getByRole("button", { name: "Remove threshold" }));
    await waitFor(() => expect(args.api!.remove).toHaveBeenCalledWith("requirement"));
    await expect(await canvas.findByText("No threshold is set here.")).toBeInTheDocument();
  },
};

/** The thresholds in force name the source that decided each, and a profile names itself. */
export const InForceShowsTheSource: Story = {
  args: {
    api: buildStalePolicyApi(buildStalePolicy({
      effective: [
        buildStaleEffective(),
        buildStaleEffective({
          artefact_type: "decision", label: "Decision", remind_after_days: 7, abandon_after_days: null,
          remind_source: "profile", profile_names: ["Regulated"],
        }),
      ],
    })),
  },
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Inactivity thresholds in force by record type" }));
    await expect(table.getByText("Governance profile: Regulated")).toBeInTheDocument();
    await expect(table.getByText("Organisation")).toBeInTheDocument();
    await expect(table.getByText("Reminder only")).toBeInTheDocument();
  },
};

/** A person who may not change the tier sees the table with no Add control and no row menu. */
export const ReadOnly: Story = {
  args: { readOnly: true, api: buildStalePolicyApi(buildStalePolicy({ rows: [buildStaleRow()] })) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("table", { name: "Inactivity thresholds by record type" })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Add threshold" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /^Actions for/ })).not.toBeInTheDocument();
  },
};

/** A governance profile's group lists only its own rows. */
export const ProfileTier: Story = {
  args: { showInForce: false, api: buildStalePolicyApi(buildStalePolicy({ rows: [buildStaleRow({ artefact_type: "*" })] })) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Every record type")).toBeInTheDocument();
    await expect(canvas.queryByRole("table", { name: "Inactivity thresholds in force by record type" })).not.toBeInTheDocument();
  },
};

/** The same rows with a short and with a very long record type name, each answered by its own fake. */
function stressApi(long: boolean) {
  const types = [
    ...STALE_TYPES,
    { artefact_type: "long_a", label: stressText(long, "Pain Point"), can_abandon: true },
    { artefact_type: "long_b", label: stressText(long, "Strategy", "name"), can_abandon: true },
  ];
  return buildStalePolicyApi(buildStalePolicy({
    types, rows: [buildStaleRow({ artefact_type: "long_a" }), buildStaleRow({ artefact_type: "long_b", abandon_after_days: null }), buildStaleRow()],
  }));
}
const STRESS_APIS = { short: stressApi(false), long: stressApi(true) };

/** Long unbroken text in a record type name never changes the shape of the table. */
export const LongText: Story = {
  render: (args) => (
    <TextStress render={(long) => <StalePolicySection {...args} api={long ? STRESS_APIS.long : STRESS_APIS.short} />} />
  ),
  play: async ({ canvasElement }) => {
    await within(canvasElement).findAllByRole("table", { name: "Inactivity thresholds by record type" });
    await expectStressStable(canvasElement);
  },
};
