/**
 * Stories for `ModuleSettingsList` and `ModuleAvailabilitySelect`, the shared Modules settings list that Org Admin
 * and Project Admin both render.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { ModuleAvailabilitySelect, ModuleSettingsList } from "./ModuleSettingsList";
import { ToggleSwitch } from "./ToggleSwitch";

const meta: Meta<typeof ModuleSettingsList> = {
  title: "Components/ModuleSettingsList",
  component: ModuleSettingsList,
};
export default meta;

type Story = StoryObj<typeof ModuleSettingsList>;

const LONG_DESCRIPTION =
  "Record organisation and project Strategy — objective, current/desired future state, rationale, expected " +
  "outcomes, constraints, and measures of success, with a configurable Strategy type list (a Future state is a " +
  "Strategy of that type) — plus project-scoped Pain Points, Guiding Principles and Open Questions, each with its own review lifecycle and version history. " +
  "Open Questions follow a branching investigation lifecycle and can later be resolved by a Decision, and every " +
  "artefact can be linked to requirements, change requests and other artefacts across the organisation.";

/** Org-style list: one availability select per module, sub-components
 * collapsed until the disclosure is opened, long descriptions clamped. */
export const OrgStyle: Story = {
  args: {
    items: [
      {
        key: "compliance", name: "Compliance", version: "0.1.0",
        description: "Manage compliance standards and assess projects against them.",
        control: <ModuleAvailabilitySelect value="default_on" label="Compliance availability" onChange={fn()} />,
      },
      {
        key: "context_strategy", name: "Context & Strategy", version: "0.1.0", description: LONG_DESCRIPTION,
        control: <ModuleAvailabilitySelect value="opt_in" label="Context & Strategy availability" onChange={fn()} />,
        subSummary: "2 components · all on",
        subItems: [
          { key: "strategy", name: "Strategy", control: <ModuleAvailabilitySelect value="default_on" label="Strategy availability" onChange={fn()} /> },
          { key: "pain_point", name: "Pain Points", control: <ModuleAvailabilitySelect value="opt_in" label="Pain Points availability" onChange={fn()} /> },
        ],
      },
      {
        key: "decisions", name: "Decision Management", version: "0.1.0",
        hint: "Not available on this organisation's current plan.", muted: true,
        control: <ModuleAvailabilitySelect value="off" unavailableReason="Not available on this organisation's current plan." label="Decision Management availability" onChange={fn()} />,
      },
    ],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByText("Strategy")).not.toBeInTheDocument();
    const disclosure = canvas.getByRole("button", { name: "2 components · all on" });
    await userEvent.click(disclosure);
    await expect(disclosure).toHaveAttribute("aria-expanded", "true");
    await expect(canvas.getByRole("combobox", { name: "Strategy availability" })).toHaveValue("default_on");
    const unavailable = canvas.getByRole("combobox", { name: "Decision Management availability" });
    await expect(unavailable).toHaveAttribute("aria-disabled", "true");
    await expect(within(unavailable).getAllByRole("option")).toHaveLength(1);
    await userEvent.click(unavailable);
    await expect(unavailable).toHaveFocus();
    await expect(unavailable).toHaveAccessibleDescription("Not available on this organisation's current plan.");
    await userEvent.click(canvas.getByRole("button", { name: "More" }));
    await expect(canvas.getByRole("button", { name: "Less" })).toBeInTheDocument();
  },
};

/** A sub-component that has no effect says why under its name, and several requirements are listed together. */
export const BlockedSubComponent: Story = {
  args: {
    items: [
      {
        key: "traceability", name: "Traceability & Governance",
        control: <ToggleSwitch checked label="Enable Traceability & Governance for this project" onChange={fn()} />,
        subSummary: "3 components · 1 on",
        subItems: [
          { key: "rules", name: "Traceability rules", control: <ToggleSwitch checked={false} label="Enable Traceability rules" onChange={fn()} /> },
          {
            key: "exceptions", name: "Traceability exceptions", hint: "Inactive until Traceability rules is on.",
            control: <ToggleSwitch checked={false} label="Enable Traceability exceptions" onChange={fn()} />,
          },
          {
            key: "cross", name: "Cross-project traceability", hint: "Inactive until Traceability rules and Traceability matrices are on.",
            control: <ToggleSwitch checked={false} label="Enable Cross-project traceability" onChange={fn()} />,
          },
        ],
      },
    ],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "3 components · 1 on" }));
    await expect(canvas.getByText("Inactive until Traceability rules is on.")).toBeInTheDocument();
    await expect(canvas.getByText("Inactive until Traceability rules and Traceability matrices are on.")).toBeInTheDocument();
    await expect(canvas.getByRole("switch", { name: "Enable Traceability exceptions" })).not.toBeChecked();
  },
};

/** Project-style list: a plain on/off switch per module. */
export const ProjectStyle: Story = {
  args: {
    items: [
      {
        key: "compliance", name: "Compliance",
        control: <ToggleSwitch checked label="Enable Compliance for this project" onChange={fn()} />,
      },
      {
        key: "decisions", name: "Decision Management", hint: "Organisation default for new projects: on",
        control: <ToggleSwitch checked={false} label="Enable Decision Management for this project" onChange={fn()} />,
      },
    ],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("switch", { name: "Enable Compliance for this project" })).toBeChecked();
    await expect(canvas.queryByRole("button", { name: /component/ })).not.toBeInTheDocument();
  },
};

/** The availability select reports the chosen value. */
export const AvailabilitySelect: StoryObj<typeof ModuleAvailabilitySelect> = {
  render: (args) => <ModuleAvailabilitySelect {...args} />,
  args: { value: "default_on", label: "Compliance availability", onChange: fn() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Compliance availability" }), "off");
    await expect(args.onChange).toHaveBeenCalledWith("off");
  },
};

export const LightTheme: Story = { ...OrgStyle, globals: { theme: "light" } };
export const DarkTheme: Story = { ...OrgStyle, globals: { theme: "dark" } };

/** A long module name, an unbroken word and a long hint beside the availability select: the select stays at the end of every row. */
export const LongText: Story = {
  render: () => (
    <TextStress
      width={640}
      render={(long) => (
        <ModuleSettingsList
          items={[
            {
              key: "a", name: stressText(long, "Compliance"), version: "0.1.0", description: stressText(long, "Manage standards.", "summary"),
              control: <ModuleAvailabilitySelect value="default_on" label="A availability" onChange={fn()} />,
              subSummary: "1 component · all on",
              subItems: [{
                key: "a1", name: stressText(long, "Rules"), hint: stressText(long, "Inactive until Standards is on.", "summary"),
                control: <ModuleAvailabilitySelect value="off" label="A1 availability" onChange={fn()} />,
              }],
            },
            { key: "b", name: stressText(long, "Decisions", "word"), version: "0.1.0", hint: stressText(long, "Not on this plan.", "name"), control: <ModuleAvailabilitySelect value="opt_in" label="B availability" onChange={fn()} /> },
            { key: "c", name: "Risks", version: "0.1.0", control: <ModuleAvailabilitySelect value="off" label="C availability" onChange={fn()} /> },
          ]}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    // Both renders (short and long text) start collapsed; open each so the sub-component rows are measured.
    for (const disclosure of within(canvasElement).getAllByRole("button", { name: "1 component · all on" })) {
      await userEvent.click(disclosure);
    }
    await expectStressStable(canvasElement);
  },
};
