/**
 * Stories for `ProjectCreationModulesStep`, the Modules step of the New project dialog: switches that start from the
 * project's starting state, a module a governance profile keeps on, parts that follow their module, and the payload
 * that holds only what differs from the start.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, waitFor, within } from "storybook/test";

import type { ProjectCreationModule, ProjectModuleSubComponent } from "../api/types";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { modulesPayload, type ModuleChoices } from "../utils/creationModuleChoices";
import { ProjectCreationModulesStep } from "./ProjectCreationModulesStep";

const meta: Meta<typeof ProjectCreationModulesStep> = {
  title: "Components/ProjectCreationModulesStep",
  component: ProjectCreationModulesStep,
};
export default meta;

type Story = StoryObj<typeof ProjectCreationModulesStep>;

function part(overrides: Partial<ProjectModuleSubComponent>): ProjectModuleSubComponent {
  return {
    module_key: "risk_management", subcomponent_key: "risk", name: "Risks", effective_enabled: true, org_default_enabled: true,
    org_hard_enabled: true, has_project_override: true, project_override_enabled: true, blocked_by: [], ...overrides,
  };
}

function module(overrides: Partial<ProjectCreationModule>): ProjectCreationModule {
  return {
    module_key: "risk_management", name: "Risk Management", effective_enabled: false, org_default_enabled: false,
    org_hard_enabled: true, has_project_override: true, project_override_enabled: false, sub_components: [], ...overrides,
  };
}

const MODULES: ProjectCreationModule[] = [
  module({ module_key: "compliance", name: "Compliance", effective_enabled: true, org_default_enabled: true, project_override_enabled: true }),
  module({
    sub_components: [
      part({ subcomponent_key: "risk", name: "Risks", effective_enabled: false, project_override_enabled: true }),
      part({ subcomponent_key: "register", name: "Risk register", effective_enabled: false, project_override_enabled: false, org_default_enabled: false }),
    ],
  }),
  module({
    module_key: "traceability", name: "Traceability & Governance", effective_enabled: true, kept_on_by: ["Regulated delivery"],
    kept_on_label: "Enforced governance profile",
  }),
];

/** Holds the choices as the dialog does and prints the request's `modules`, so a story reads what would be sent. */
function Harness({ modules }: { modules: ProjectCreationModule[] }) {
  const [choices, setChoices] = useState<ModuleChoices>({});
  return (
    <div className="stack">
      <ProjectCreationModulesStep modules={modules} choices={choices} onChange={(key, choice) => setChoices((c) => ({ ...c, [key]: choice }))} />
      <pre data-testid="payload">{JSON.stringify(modulesPayload(modules, choices))}</pre>
    </div>
  );
}

/** The starting state is shown as is, and nothing is sent until a switch changes. */
export const StartsFromTheStartingState: Story = {
  render: () => <Harness modules={MODULES} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("switch", { name: "Enable Compliance for this project" })).toBeChecked();
    await expect(canvas.getByRole("switch", { name: "Enable Risk Management for this project" })).not.toBeChecked();
    await expect(canvas.getByTestId("payload")).toHaveTextContent("{}");
  },
};

/** A module a profile keeps on cannot be switched off and says which profile holds it. */
export const KeptOnByAProfile: Story = {
  render: () => <Harness modules={MODULES} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const held = canvas.getByRole("switch", { name: "Enable Traceability & Governance for this project" });
    await expect(held).toBeChecked();
    await expect(canvas.getByText("Kept on by 1 Enforced governance profile")).toBeInTheDocument();
    held.focus();
    await waitFor(() => expect(held).toHaveAccessibleDescription(/Regulated delivery[\s\S]*An organisation administrator can change it\./));
    await userEvent.click(held);
    await expect(held).toBeChecked();
  },
};

/** Many rules: the row stays one line and the switch names the first ten, then how many more there are. */
export const KeptOnByManyRules: Story = {
  render: () => (
    <Harness
      modules={MODULES.map((module) => (module.kept_on_by?.length
        ? { ...module, kept_on_label: "traceability rule", kept_on_by: Array.from({ length: 12 }, (_, i) => `Rule ${i + 1}`) }
        : module))}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Kept on by 12 traceability rules")).toBeInTheDocument();
    const held = canvas.getByRole("switch", { name: "Enable Traceability & Governance for this project" });
    held.focus();
    await waitFor(() => expect(held).toHaveAccessibleDescription(/• Rule 1\s[\s\S]*• Rule 10\s+and 2 more/));
  },
};

/** Switching a module on, and then a part of it, sends exactly those two switches. */
export const SendsOnlyWhatChanged: Story = {
  render: () => <Harness modules={MODULES} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("switch", { name: "Enable Risk Management for this project" }));
    await expect(JSON.parse(canvas.getByTestId("payload").textContent ?? "")).toEqual({
      risk_management: { enabled: true, sub_components: {} },
    });
    await userEvent.click(canvas.getByRole("button", { name: /components?/ }));
    await expect(canvas.getByRole("switch", { name: "Enable Risks (Risk Management) for this project" })).toBeChecked();
    await userEvent.click(canvas.getByRole("switch", { name: "Enable Risk register (Risk Management) for this project" }));
    await expect(JSON.parse(canvas.getByTestId("payload").textContent ?? "")).toEqual({
      risk_management: { enabled: true, sub_components: { register: true } },
    });
  },
};

/** Switching a switch back to where it started sends nothing. */
export const ReturningToTheStartSendsNothing: Story = {
  render: () => <Harness modules={MODULES} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const compliance = canvas.getByRole("switch", { name: "Enable Compliance for this project" });
    await userEvent.click(compliance);
    await expect(JSON.parse(canvas.getByTestId("payload").textContent ?? "")).toEqual({ compliance: { enabled: false, sub_components: {} } });
    await userEvent.click(compliance);
    await expect(canvas.getByTestId("payload")).toHaveTextContent("{}");
  },
};

/** A part cannot be switched while its module is off. */
export const PartsFollowTheirModule: Story = {
  render: () => <Harness modules={MODULES} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: /components?/ }));
    await expect(canvas.getByRole("switch", { name: "Enable Risks (Risk Management) for this project" })).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(canvas.getByRole("switch", { name: "Enable Risk Management for this project" }));
    await expect(canvas.getByRole("switch", { name: "Enable Risks (Risk Management) for this project" })).not.toHaveAttribute("aria-disabled");
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      width={640}
      render={(long) => (
        <Harness
          modules={[
            module({
              name: stressText(long, "Risk Management"), effective_enabled: true, kept_on_by: [stressText(long, "Regulated delivery", "name")],
              kept_on_label: "Enforced governance profile",
              sub_components: [part({ name: stressText(long, "Risks"), blocked_by: [stressText(long, "Register", "name")] })],
            }),
            module({ module_key: "decisions", name: stressText(long, "Decisions", "word") }),
          ]}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    for (const disclosure of within(canvasElement).getAllByRole("button", { name: /component/ })) await userEvent.click(disclosure);
    await expectStressStable(canvasElement);
  },
};
