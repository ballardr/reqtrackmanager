import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../api/client";
import { freshArgs } from "../testing/freshArgs";
import { buildHandlesApi, buildPreviewRow, HANDLE_ORG_ID } from "../testing/handleFixtures";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { requiredCaptions } from "../testing/requiredMarkers";
import { HandleSettingsPanel } from "./HandleSettingsPanel";

const fakes = freshArgs({ api: () => buildHandlesApi() });

/**
 * The administrator's handle settings: whether handles are shown, the rule new handles are generated from with a live
 * preview, and the regeneration of chosen people's handles.
 */
const meta: Meta<typeof HandleSettingsPanel> = {
  title: "Components/HandleSettingsPanel",
  component: HandleSettingsPanel,
  beforeEach: fakes.beforeEach,
  args: { organizationId: HANDLE_ORG_ID, ...fakes.args },
};
export default meta;

type Story = StoryObj<typeof HandleSettingsPanel>;

export const ShowsTheRuleAndAPreview: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("combobox", { name: /Rule for new handles/ })).toHaveValue("{family}{given:1}");
    const table = within(await canvas.findByRole("table", { name: "Handle rule preview" }));
    await expect(await table.findByText("@vanbergj")).toBeInTheDocument();
    await expect(table.getByText("Jane van Berg (Example)")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Save handle settings" })).toBeDisabled();
    // No field here is required: every control has a default.
    await expect(requiredCaptions(canvasElement)).toEqual([]);
  },
};

export const ChoosingAPresetPreviewsThenSaves: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: /Rule for new handles/ }), "{given}.{family}");
    await waitFor(() => expect(args.api!.previewRule).toHaveBeenLastCalledWith(HANDLE_ORG_ID, "{given}.{family}"));
    await userEvent.click(canvas.getByRole("button", { name: "Save handle settings" }));
    await waitFor(() => expect(args.api!.saveSettings).toHaveBeenCalledWith(HANDLE_ORG_ID, true, true, "{given}.{family}"));
  },
};

export const TurningHandlesOffSaves: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("switch", { name: "Show handles" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save handle settings" }));
    await waitFor(() => expect(args.api!.saveSettings).toHaveBeenCalledWith(HANDLE_ORG_ID, false, true, "{family}{given:1}"));
  },
};

export const LockingMembersOutOfTheirOwnHandleSaves: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("switch", { name: "Members may change their own handle" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save handle settings" }));
    await waitFor(() => expect(args.api!.saveSettings).toHaveBeenCalledWith(HANDLE_ORG_ID, true, false, "{family}{given:1}"));
  },
};

export const ACustomRuleTheServerRefusesIsShownAndCannotBeSaved: Story = {
  args: { api: buildHandlesApi({ previewRule: async () => { throw new ApiError(422, "The rule needs at least one name part."); } }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: /Rule for new handles/ }), "custom");
    const field = await canvas.findByRole("textbox", { name: "Custom rule" });
    await userEvent.clear(field);
    await userEvent.type(field, "..");
    await expect(await canvas.findByText("The rule needs at least one name part.")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Save handle settings" })).toBeDisabled();
  },
};

export const RegenerateOpensTheBeforeAndAfter: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Regenerate handles…" }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    await expect(await dialog.findByText("@ann.lee")).toBeInTheDocument();
    await expect(args.api!.previewRegeneration).toHaveBeenCalledWith(HANDLE_ORG_ID, ["u-1", "u-2"]);
  },
};

/** A long name and an unbroken word in the preview keep the table's columns and rows where they were. */
export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => (
        <HandleSettingsPanel
          organizationId={HANDLE_ORG_ID}
          api={buildHandlesApi({
            previewRule: async () => [
              buildPreviewRow({ display_name: stressText(long, "Jane van Berg"), proposed: stressText(long, "vanbergj", "word").toLowerCase() }),
              buildPreviewRow({ user_id: "u-1", display_name: stressText(long, "Ann Lee", "word"), current: stressText(long, "leea", "word").toLowerCase(), proposed: "leea" }),
              buildPreviewRow({ user_id: "u-2", display_name: stressText(long, "Bob Ray"), current: "bobby", proposed: stressText(long, "rayb", "word").toLowerCase() }),
            ],
          })}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table")).toHaveLength(2));
    await waitFor(() => expect(within(canvasElement).getAllByText("@vanbergj", { exact: false }).length).toBeGreaterThan(0));
    await expectStressStable(canvasElement);
  },
};
