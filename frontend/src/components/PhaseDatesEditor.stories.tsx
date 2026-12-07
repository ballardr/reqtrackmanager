import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { formatDay } from "../utils/deliveryPlan";
import { PhaseDatesEditor } from "./PhaseDatesEditor";

const STATUSES = [
  { phaseId: "scoping", name: "Scoping", current: false, closed: false, from: "2026-11-01", to: "2026-11-10" },
  { phaseId: "review", name: "Review", current: true, closed: false, from: "2020-01-01", to: "2020-02-01" },
  { phaseId: "done", name: "Completed", current: false, closed: true, from: null, to: null },
];

/** The dialog for the expected dates of every status of a stage or a component's track through it. */
const meta: Meta<typeof PhaseDatesEditor> = {
  title: "Components/PhaseDatesEditor",
  component: PhaseDatesEditor,
  args: { title: "Expected dates: Airframe, Detailed Design", statuses: STATUSES, onCancel: fn(), onSave: fn() },
};
export default meta;

type Story = StoryObj<typeof PhaseDatesEditor>;

const dialog = async () => within(await within(document.body).findByRole("dialog"));
const range = (from: string, to: string) => `${formatDay(from)} – ${formatDay(to)}`;

/** Every status is listed with its dates, the current one marked and overdue, and the whole range stated. */
export const ListsEveryStatus: Story = {
  play: async () => {
    const body = await dialog();
    await expect(body.getByLabelText("Expected start of Scoping")).toHaveValue("2026-11-01");
    await expect(body.getByLabelText("Expected end of Completed")).toHaveValue("");
    const review = within(body.getByRole("region", { name: "Review" }));
    await expect(review.getByText("Current")).toBeInTheDocument();
    await expect(review.getByText("Overdue")).toBeInTheDocument();
    await expect(body.getByText(range("2020-01-01", "2026-11-10"))).toBeInTheDocument();
  },
};

/** The whole range follows what is typed, and only the changed statuses are saved. */
export const SavesOnlyWhatChanged: Story = {
  play: async ({ args }) => {
    const body = await dialog();
    await userEvent.type(body.getByLabelText("Expected end of Completed"), "2027-01-15");
    await expect(body.getByText(range("2020-01-01", "2027-01-15"))).toBeInTheDocument();
    await userEvent.clear(body.getByLabelText("Expected start of Scoping"));
    await userEvent.clear(body.getByLabelText("Expected end of Scoping"));
    await userEvent.click(body.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith([
      { phase_id: "scoping", expected_from: null, expected_to: null },
      { phase_id: "done", expected_from: null, expected_to: "2027-01-15" },
    ]);
  },
};

/** An end before its start is named beside the status and cannot be saved. */
export const AnEndBeforeItsStartCannotBeSaved: Story = {
  args: { statuses: [{ ...STATUSES[0], from: "2026-11-10", to: "2026-11-01" }] },
  play: async () => {
    const body = await dialog();
    await expect(body.getByText("The expected end must not be before the expected start.")).toBeInTheDocument();
    await expect(body.getByRole("button", { name: "Save" })).toBeDisabled();
  },
};

/** A refusal from the server is shown in the dialog. */
export const ShowsTheServerError: Story = {
  args: { error: "This stage is not applicable to the component, so its statuses cannot be scheduled." },
  play: async () => {
    await expect((await dialog()).getByText(/not applicable to the component/)).toBeInTheDocument();
  },
};

/** A long status name does not push the dates out of the dialog. */
export const LongText: Story = {
  args: { statuses: [{ ...STATUSES[0], name: "Waiting for the external supplier to confirm the delivery schedule and the acceptance criteria" }] },
  play: async () => {
    const element = await within(document.body).findByRole("dialog");
    await expect(element.scrollWidth).toBeLessThanOrEqual(element.clientWidth + 1);
  },
};
