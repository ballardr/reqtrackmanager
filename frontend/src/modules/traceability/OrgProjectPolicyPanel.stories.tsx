import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { APPROVAL_STOPS, buildDefinitionControl, DEFINITION_EXEMPTION, NOTHING_CHANGES } from "./definitionFixtures";
import { OrgProjectPolicyPanel } from "./OrgProjectPolicyPanel";
import { ORG_PROJECTS } from "./profileFixtures";

const URL = "/api/v1/orgs/org-1/modules/traceability/definition-control";

const meta: Meta<typeof OrgProjectPolicyPanel> = {
  title: "Modules/Traceability/OrgProjectPolicyPanel",
  component: OrgProjectPolicyPanel,
  args: { orgId: "org-1" },
  decorators: [withToast(), withRouter("/orgs/org-1/admin/governance/governance-project-policies")],
};
export default meta;

type Story = StoryObj<typeof OrgProjectPolicyPanel>;

function serve(control = buildDefinitionControl(), preview = NOTHING_CHANGES) {
  spyOn(api, "get").mockImplementation(async (url: string) => (url === URL ? control : ORG_PROJECTS));
  spyOn(api, "post").mockResolvedValue(preview);
  spyOn(api, "put").mockResolvedValue(control);
}

const allowSwitch = (label: string) => `Allow projects to define their own ${label}`;

/** A change with no effect in any project saves without a confirmation. */
export const SavesAtOnceWhenNothingIsAffected: Story = {
  beforeEach: () => serve(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const approval = await canvas.findByRole("checkbox", { name: allowSwitch("approval policy") });
    await expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.click(approval);
    await userEvent.click(canvas.getByRole("checkbox", { name: "Let projects take a parent project's approval policy" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    const [, body] = (api.put as unknown as { mock: { calls: [string, { settings: unknown[] }][] } }).mock.calls[0];
    await expect(body.settings).toContainEqual({ kind: "approval", allowed: false, inherit: true });
  },
};

/** Where projects are affected, they are listed first; cancelling keeps the draft and saves nothing. */
export const ListsWhatStopsApplyingBeforeSaving: Story = {
  beforeEach: () => serve(buildDefinitionControl(), APPROVAL_STOPS),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("checkbox", { name: allowSwitch("approval policy") }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "What this change does" }));
    await expect(dialog.getByText("Approval policy (Requirement): its own stop applying")).toBeInTheDocument();
    await expect(dialog.getByText("Review policy (Requirement): those of Harbour programme stop applying")).toBeInTheDocument();
    await expect(dialog.getByText("Review policies is switched on and locked")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Close" }));
    await expect(api.put).not.toHaveBeenCalled();
    await expect(canvas.getByRole("button", { name: "Save" })).toBeEnabled();
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await userEvent.click(await within(document.body).findByRole("button", { name: "Save change" }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
  },
};

/** A person who manages one half changes only its kinds, and cannot remove an exemption that covers the other. */
export const LocksTheKindsThePersonDoesNotManage: Story = {
  beforeEach: () => {
    const control = buildDefinitionControl({ exemptions: [DEFINITION_EXEMPTION] });
    serve({ ...control, settings: control.settings.map((s) => ({ ...s, can_change: s.kind.startsWith("traceability") })) });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("checkbox", { name: allowSwitch("approval policy") })).toBeDisabled();
    await expect(canvas.getByRole("checkbox", { name: allowSwitch("traceability rules") })).toBeEnabled();
    await expect(canvas.getByText("Signalling upgrade and nested projects")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Actions for the exemption of Signalling upgrade" }));
    await expect(within(document.body).getByRole("menuitem", { name: "Edit exemption" })).toBeInTheDocument();
    await expect(within(document.body).queryByRole("menuitem", { name: "Remove exemption" })).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (url: string) => {
      const long = url.includes("org-long");
      return buildDefinitionControl({
        exemptions: [0, 1].map((n) => ({
          ...DEFINITION_EXEMPTION, project_id: `proj-${n}`,
          project_name: stressText(long, `Project ${n}`), reason: stressText(long, "Agreed", "word"),
        })),
      });
    });
  },
  render: () => <TextStress render={(long) => <OrgProjectPolicyPanel orgId={long ? "org-long" : "org-short"} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table", { name: "Exempt projects" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = {
  globals: { theme: "dark" },
  beforeEach: () => serve(buildDefinitionControl({ exemptions: [DEFINITION_EXEMPTION] })),
};
