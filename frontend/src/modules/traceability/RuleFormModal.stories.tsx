import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildEngagementRuleOptions, buildEvaluation, buildRule, buildRuleOptions } from "./ruleFixtures";
import { RuleFormModal } from "./RuleFormModal";

const meta: Meta<typeof RuleFormModal> = {
  title: "Modules/Traceability/RuleFormModal",
  component: RuleFormModal,
  args: { options: buildRuleOptions(), onClose: fn(), onSave: fn(async () => undefined) },
};
export default meta;

type Story = StoryObj<typeof RuleFormModal>;

/** A new rule opens filled in from a template's values, with its required fields marked, and saves them. */
export const StartsFromATemplate: Story = {
  args: {
    draft: {
      name: "Requirement has a verifying action", description: "", level: "informational", enabled: true, source_type: "requirement",
      source_subtype: null, applies_when: null, enforce_at: null,
      requires: { op: "link", link_types: { mode: "any" }, direction: "incoming", targets: [{ artefact_type: "requirement_action" }], min: 1 },
    },
  },
  play: async ({ args }) => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(requiredCaptions(document.body)).toEqual(expect.arrayContaining(["Name", "Record type", "2. What each one must have"]));
    await expect(dialog.getByRole("textbox", { name: "Name" })).toHaveValue("Requirement has a verifying action");
    await userEvent.click(dialog.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith({ ...args.draft, refuse_link: true, refuse_move: false, refuse_move_states: null }));
  },
};

/** A switched-off record type is offered only where the stored rule already names it. */
export const KeepsAStoredUnavailableType: Story = {
  args: {
    options: buildRuleOptions({ types: buildRuleOptions().types.map((type) => ({ ...type, available: false })) }),
    initial: buildRule(),
  },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    const types = Array.from((dialog.getByRole("combobox", { name: "Record type" }) as HTMLSelectElement).options);
    await expect(types.map((option) => option.value).filter(Boolean)).toEqual(["requirement"]);
  },
};

/** Editing starts from the stored rule. */
export const EditsAStoredRule: Story = {
  args: { initial: buildRule() },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(dialog.getByRole("textbox", { name: "Name" })).toHaveValue("Project requirements derive from stakeholders");
    await expect(dialog.getByRole("button", { name: "Save" })).toBeEnabled();
  },
};

/** A refusal keeps the dialog open with the server's reason. */
export const ShowsWhyTheRuleIsRefused: Story = {
  args: { initial: buildRule(), onSave: fn(async () => { throw new Error("A rule with this name already exists."); }) },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(await dialog.findByText("A rule with this name already exists.")).toBeInTheDocument();
  },
};

/** A rule is enforced at every point the policy enables until points are chosen, and the choice is saved. */
export const ChoosesWhereARuleIsEnforced: Story = {
  args: { draft: { ...buildRule(), level: "required", enforce_at: null } },
  play: async ({ args }) => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(dialog.getByRole("button", { name: "Enforced at" })).toHaveTextContent("Every point the policy enables");
    await userEvent.click(dialog.getByRole("button", { name: "Enforced at" }));
    await userEvent.click(await within(document.body).findByRole("checkbox", { name: "Manual approvals" }));
    await userEvent.keyboard("{Escape}");
    await userEvent.click(dialog.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(expect.objectContaining({ enforce_at: ["manual_approval"] })));
  },
};

/** A stored rule opens with the points it names. */
export const ShowsTheStoredPoints: Story = {
  args: { initial: buildRule({ level: "required", enforce_at: ["manual_approval", "automated_approval"] }) },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(dialog.getByRole("button", { name: "Enforced at" })).toHaveTextContent("Manual approvals, Automated approvals");
  },
};

/** A new rule refuses a link that exceeds a maximum unless the choice is cleared, and the choice is saved. */
export const ChoosesWhetherALinkIsRefused: Story = {
  args: { draft: { ...buildRule(), level: "required", refuse_link: undefined } },
  play: async ({ args }) => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    const box = dialog.getByRole("checkbox", { name: "Refuse a link that exceeds a maximum" });
    await expect(box).toBeChecked();
    await userEvent.click(box);
    await userEvent.click(dialog.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(expect.objectContaining({ refuse_link: false })));
  },
};

/** A rule stored before the option existed opens with it off. */
export const ShowsTheStoredRefusal: Story = {
  args: { initial: buildRule({ level: "required", refuse_link: false }) },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(dialog.getByRole("checkbox", { name: "Refuse a link that exceeds a maximum" })).not.toBeChecked();
  },
};

/** A Blocking rule may refuse a forward change of status: every one until statuses are chosen, and the summary says which. */
export const ChoosesWhichStatusChangesAreRefused: Story = {
  args: { draft: { ...buildRule(), level: "required" } },
  play: async ({ args }) => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(dialog.queryByRole("button", { name: "Statuses checked" })).not.toBeInTheDocument();
    await userEvent.click(dialog.getByRole("checkbox", { name: "Refuse a forward change of status" }));
    await expect(dialog.getByRole("button", { name: "Statuses checked" })).toHaveTextContent("Every forward change");
    await expect(dialog.getByRole("status")).toHaveTextContent("It is refused every forward change of status.");
    await userEvent.click(dialog.getByRole("button", { name: "Statuses checked" }));
    await userEvent.click(await within(document.body).findByRole("checkbox", { name: "Approved" }));
    await userEvent.keyboard("{Escape}");
    await expect(dialog.getByRole("status")).toHaveTextContent("It is refused a change to Approved.");
    await userEvent.click(dialog.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(expect.objectContaining({ refuse_move: true, refuse_move_states: ["approved"] })));
  },
};

/** A record type with no forward change of status offers no such choice. */
export const NoStatusChangeToRefuse: Story = {
  args: { draft: { ...buildRule(), level: "required", source_type: "requirement_action", source_subtype: null } },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(dialog.getByRole("checkbox", { name: "Refuse a link that exceeds a maximum" })).toBeInTheDocument();
    await expect(dialog.queryByRole("checkbox", { name: "Refuse a forward change of status" })).not.toBeInTheDocument();
  },
};

/** The effect on today's records is counted before the rule is saved, and the answer goes once the form changes. */
export const PreviewsTheEffectBeforeSaving: Story = {
  args: { initial: buildRule(), onPreview: fn(async () => buildEvaluation()) },
  play: async ({ args }) => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(dialog.queryByText("Records judged")).not.toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Preview results" }));
    await expect(await dialog.findByText("Records judged")).toBeInTheDocument();
    await expect(args.onPreview).toHaveBeenCalledWith(expect.objectContaining({ enabled: true, source_type: "requirement" }));
    await expect(args.onSave).not.toHaveBeenCalled();
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), " changed");
    await waitFor(() => expect(dialog.queryByText("Records judged")).not.toBeInTheDocument());
  },
};

/** A preview that fails says why and keeps the form. */
export const SaysWhyThePreviewFailed: Story = {
  args: { initial: buildRule(), onPreview: fn(async () => { throw new Error("The rule limit is reached."); }) },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await userEvent.click(dialog.getByRole("button", { name: "Preview results" }));
    await expect(await dialog.findByText("The rule limit is reached.")).toBeInTheDocument();
  },
};

/** A new rule names itself from what it requires and states the rule in one sentence; the choices of a Blocking rule follow the level. */
export const StatesTheRuleAndShowsOnlyWhatApplies: Story = {
  args: { draft: { ...buildRule(), name: "", level: "informational" } },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(dialog.getByRole("textbox", { name: "Name" })).not.toHaveValue("");
    await expect(dialog.getByRole("status")).toHaveTextContent(/^Every .* must have .*\. One that does not is reported\.$/);
    await expect(dialog.queryByRole("button", { name: "Enforced at" })).not.toBeInTheDocument();
    await userEvent.click(dialog.getByRole("radio", { name: "Blocking" }));
    await expect(dialog.getByRole("button", { name: "Enforced at" })).toBeInTheDocument();
    await expect(dialog.getByRole("status")).toHaveTextContent("can be refused a baseline or an approval");
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), " typed");
    await expect((dialog.getByRole("textbox", { name: "Name" }) as HTMLInputElement).value).toMatch(/ typed$/);
  },
};

/** The conditions on a linked engagement are stated in the rule's sentence and saved with the rule. */
export const StatesTheConditionsOnALinkedRecord: Story = {
  args: {
    options: buildEngagementRuleOptions({ project_id: null }),
    initial: buildRule({
      requires: {
        op: "link", link_types: { mode: "any" }, direction: "outgoing", min: 1, targets: [{
          artefact_type: "engagement", conditions: [
            { key: "engagement_covers_persona", references: [{ type: "persona", id: "pe-1", label: "Clinician", exists: true }] },
          ],
        }],
      },
    }),
  },
  play: async ({ args }) => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await userEvent.click(dialog.getByRole("checkbox", { name: "Requires 1: Engagement: has taken place" }));
    await expect(dialog.getByRole("status")).toHaveTextContent("with Engagement that covers persona Clinician and has taken place");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(expect.objectContaining({
      requires: expect.objectContaining({
        targets: [{
          artefact_type: "engagement", conditions: [
            { key: "engagement_covers_persona", references: [{ type: "persona", id: "pe-1", label: "Clinician", exists: true }] },
            { key: "engagement_has_taken_place" },
          ],
        }],
      }),
    })));
  },
};
