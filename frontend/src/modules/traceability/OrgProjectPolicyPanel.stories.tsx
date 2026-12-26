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

/** Gives a kind a row of its own through Add kind. */
async function addKind(canvasElement: HTMLElement, kind: string) {
  await userEvent.click(await within(canvasElement).findByRole("button", { name: "Add kind" }));
  const dialog = within(await within(document.body).findByRole("dialog", { name: "Add kind" }));
  await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Kind of policy/ }), kind);
  await userEvent.click(dialog.getByRole("button", { name: "Add" }));
}

type SentBody = { general: unknown; settings: unknown[] };
const sentBody = () => (api.put as unknown as { mock: { calls: [string, SentBody][] } }).mock.calls[0][1];

/** The control of an organisation whose All kinds row allows nothing. */
const NOTHING_ALLOWED = {
  general: { allowed: false, inherit: false, can_change: true },
  settings: buildDefinitionControl().settings.map((setting) => ({ ...setting, allowed: false })),
};

/** The All kinds row is the only row until a kind is added, and changing it is saved without a row per kind. */
export const AllKindsRowApplies: Story = {
  beforeEach: () => serve(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = within(await canvas.findByRole("table", { name: "Kinds of project policy" }));
    await expect(table.getAllByRole("row")).toHaveLength(2);
    await userEvent.click(table.getByRole("checkbox", { name: allowSwitch("all kinds") }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    await expect(sentBody()).toMatchObject({ general: { allowed: false, inherit: false }, settings: [] });
  },
};

/** An added kind starts with the values of the All kinds row, keeps them when that row changes, and can be removed. */
export const AddsAndRemovesAKind: Story = {
  beforeEach: () => serve(buildDefinitionControl(NOTHING_ALLOWED)),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await addKind(canvasElement, "approval");
    const own = await canvas.findByRole("checkbox", { name: allowSwitch("approval policy") });
    await expect(own).not.toBeChecked();
    await userEvent.click(canvas.getByRole("checkbox", { name: allowSwitch("all kinds") }));
    await expect(own).not.toBeChecked();
    await userEvent.click(canvas.getByRole("button", { name: "Actions for approval policy" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Remove kind row" }));
    await expect(canvas.queryByRole("checkbox", { name: allowSwitch("approval policy") })).not.toBeInTheDocument();
  },
};

/** The exempt projects are found by code and narrowed by the kinds they cover. */
export const FindsAnExemptProject: Story = {
  beforeEach: () => serve(buildDefinitionControl({
    exemptions: [
      DEFINITION_EXEMPTION,
      { ...DEFINITION_EXEMPTION, project_id: "proj-3", project_name: "Depot refit", project_code: "DEP", kinds: ["review"], reason: "Pilot." },
    ],
  })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const search = await canvas.findByPlaceholderText("Search by project, code or reason");
    await userEvent.type(search, "dep");
    await expect(canvas.queryByText(/Signalling upgrade/)).not.toBeInTheDocument();
    await expect(canvas.getByText(/Depot refit/)).toBeInTheDocument();
    await userEvent.clear(search);
    await userEvent.type(search, "none of these");
    await expect(canvas.getByText("No exemptions match the search and filters.")).toBeInTheDocument();
  },
};

/** A change with no effect in any project saves without a confirmation. */
export const SavesAtOnceWhenNothingIsAffected: Story = {
  beforeEach: () => serve(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Save" })).toBeDisabled();
    await addKind(canvasElement, "approval");
    const approval = await canvas.findByRole("checkbox", { name: allowSwitch("approval policy") });
    await userEvent.click(approval);
    await userEvent.click(canvas.getByRole("checkbox", { name: "Let projects take a parent project's approval policy" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    await expect(sentBody().settings).toContainEqual({ kind: "approval", allowed: false, inherit: true });
  },
};

/** Where projects are affected, they are listed first; cancelling keeps the draft and saves nothing. */
export const ListsWhatStopsApplyingBeforeSaving: Story = {
  beforeEach: () => serve(buildDefinitionControl(), APPROVAL_STOPS),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("checkbox", { name: allowSwitch("all kinds") }));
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
    serve({
      ...control, general: { ...control.general, can_change: false },
      settings: control.settings.map((s) => ({
        ...s, own: ["approval", "traceability_rule"].includes(s.kind), can_change: s.kind.startsWith("traceability"),
      })),
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("checkbox", { name: allowSwitch("approval policy") })).toBeDisabled();
    await expect(canvas.getByRole("checkbox", { name: allowSwitch("all kinds") })).toBeDisabled();
    await expect(canvas.queryByRole("button", { name: "Actions for approval policy" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: allowSwitch("traceability rules") })).toBeEnabled();
    await expect(canvas.getByText(/Signalling upgrade and nested projects/)).toBeInTheDocument();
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
          project_name: stressText(long, `Project ${n}`), project_code: stressText(long, `P${n}`, "code"), reason: stressText(long, "Agreed", "word"),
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
