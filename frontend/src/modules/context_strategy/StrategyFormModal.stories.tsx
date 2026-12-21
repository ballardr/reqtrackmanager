import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { StrategyFormModal } from "./StrategyFormModal";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildFutureState, buildStrategy, STRATEGY_TYPE_CHOICES } from "./strategyFixtures";

/** `Modal` portals to `document.body`, so every assertion queries `within(document.body)`, as in `modules/decisions/DecisionFormModal.stories.tsx`. */
const meta: Meta<typeof StrategyFormModal> = {
  title: "Modules/ContextStrategy/StrategyFormModal",
  component: StrategyFormModal,
  args: { scopeLabel: "project", types: STRATEGY_TYPE_CHOICES, onCancel: fn(), onSave: fn() },
};
export default meta;

type Story = StoryObj<typeof StrategyFormModal>;

export const CreateNew: Story = {
  play: async () => {
    const body = within(document.body);
    await expect(body.getByRole("heading", { name: "New Strategy (project)" })).toBeInTheDocument();
  },
};

export const SubmitsNewStrategy: Story = {
  play: async ({ args }) => {
    const body = within(document.body);
    await userEvent.type(body.getByLabelText("Strategy title"), "Lead the regional market");
    await userEvent.type(body.getByLabelText("Objective / strategic theme"), "Become the top provider in our region.");
    await userEvent.click(body.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(
      expect.objectContaining({
        title: "Lead the regional market", objective: "Become the top provider in our region.", strategy_type_id: "type-strategy",
      }), [], []
    ));
  },
};

/** The Type field comes first and a new Strategy takes the type named Strategy until another is chosen. */
export const TypeIsFirstAndDefaultsToStrategy: Story = {
  play: async () => {
    const dialog = within(document.body).getByRole("dialog");
    const fields = within(dialog).getAllByRole("combobox");
    await expect(fields[0]).toHaveAccessibleName("Type");
    await expect(fields[0]).toHaveDisplayValue("Strategy");
  },
};

/** A Future state is chosen by its type, with a target date and without an objective. */
export const SubmitsAFutureStateWithoutAnObjective: Story = {
  play: async ({ args }) => {
    const body = within(document.body);
    await userEvent.selectOptions(body.getByRole("combobox", { name: "Type" }), "Future state");
    await userEvent.type(body.getByLabelText("Strategy title"), "Certified platform");
    await userEvent.type(body.getByLabelText("Target date"), "2027-06-30");
    await userEvent.click(body.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Certified platform", objective: "", strategy_type_id: "type-future-state", target_date: "2027-06-30" }), [], []
    ));
  },
};

export const SaveDisabledUntilTheTitleIsFilled: Story = {
  play: async () => {
    const body = within(document.body);
    await expect(body.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(body.getByLabelText("Strategy title"), "Lead the regional market");
    await expect(body.getByRole("button", { name: "Save" })).toBeEnabled();
  },
};

export const EditExisting: Story = {
  args: {
    initial: buildStrategy({
      current_state: "We are #3 in the region.", desired_future_state: "We are #1 in the region.",
      rationale: "Market analysis shows a clear opening.", expected_outcomes: "Revenue up 20%.", constraints: "Limited hiring budget.",
      measures_of_success: "Market share.", status: "draft", version_number: 1, is_locked: false,
    }),
  },
  play: async () => {
    const body = within(document.body);
    await expect(body.getByRole("heading", { name: "Edit Lead the regional market" })).toBeInTheDocument();
    await expect(body.getByDisplayValue("We are #3 in the region.")).toBeInTheDocument();
    await expect(body.getByLabelText("Change note")).toBeInTheDocument();
  },
};

/** An edit that leaves the type alone sends no type, so a record holding a type the project has since hidden keeps it. */
export const EditKeepsTheTypeUnlessItIsChanged: Story = {
  args: { initial: buildFutureState({ strategy_type_id: "type-hidden", strategy_type_name: "Vision" }) },
  play: async ({ args }) => {
    const body = within(document.body);
    await expect(body.getByRole("combobox", { name: "Type" })).toHaveDisplayValue("Vision");
    await userEvent.type(body.getByLabelText("Change note"), "Reworded");
    await userEvent.click(body.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(expect.objectContaining({ strategy_type_id: null, target_date: "2027-06-30" }), [], []));
  },
};

/** Worst case: a long save error and a long unbroken title. The error is shown, and the dialog neither scrolls
 * sideways nor pushes Save out of reach. */
export const LongErrorAndLongTitleKeepTheActionsReachable: Story = {
  args: { error: "Could not save: " + "the server rejected this request for a reason that takes a while to explain. ".repeat(4) },
  play: async () => {
    const body = within(document.body);
    // One paste, not 200 keystrokes: every keystroke re-renders the whole form, which timed out under load.
    await userEvent.click(body.getByLabelText("Strategy title"));
    await userEvent.paste("W".repeat(200));
    await expect(body.getByText(/Could not save:/)).toBeVisible();
    await expect(body.getByRole("button", { name: "Save" })).toBeVisible();
    const dialog = body.getByRole("dialog");
    await expect(dialog.scrollWidth).toBeLessThanOrEqual(dialog.clientWidth + 1);
  },
};

export const LightTheme: Story = { ...CreateNew };
export const DarkTheme: Story = { ...CreateNew, globals: { theme: "dark" } };

/** Only the title blocks saving, and it is the one marked field: the objective is optional for every type. */
export const OnlyTheTitleIsMarkedRequired: Story = {
  play: async () => {
    const root = within(document.body).getByRole("dialog");
    await expect(requiredCaptions(root)).toEqual(["Title"]);
    await expect(within(root).getByRole("button", { name: "Save" })).toBeDisabled();
  },
};
