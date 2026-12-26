import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { withToast } from "../../testing/storybook-helpers";
import { DefinitionExemptionModal } from "./DefinitionExemptionModal";
import { buildDefinitionControl, DEFINITION_EXEMPTION } from "./definitionFixtures";
import { ORG_PROJECTS } from "./profileFixtures";

const CONTROL = buildDefinitionControl();

const meta: Meta<typeof DefinitionExemptionModal> = {
  title: "Modules/Traceability/DefinitionExemptionModal",
  component: DefinitionExemptionModal,
  args: { orgId: "org-1", settings: CONTROL.settings, exemptions: [], onSave: fn(), onClose: fn() },
  decorators: [withToast()],
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(ORG_PROJECTS);
  },
};
export default meta;

type Story = StoryObj<typeof DefinitionExemptionModal>;

const dialog = async (name = "Add exemption") => within(await within(document.body).findByRole("dialog", { name }));

export const AddsAnExemption: Story = {
  play: async ({ args }) => {
    const form = await dialog();
    await waitFor(() => expect(form.getByRole("option", { name: "DEP Depot refit" })).toBeInTheDocument());
    await expect(requiredCaptions(document.body.querySelector('[role="dialog"]')!)).toEqual(["Project", "Kinds", "Reason"]);
    const add = form.getByRole("button", { name: "Add exemption" });
    await expect(add).toBeDisabled();
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Project" }), "proj-3");
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Defining their own" }), "disallows");
    await userEvent.click(form.getByRole("checkbox", { name: "Review policy" }));
    await userEvent.click(form.getByRole("checkbox", { name: "Takes a parent project's" }));
    await userEvent.type(form.getByRole("textbox", { name: "Reason" }), "Programme policy applies.");
    await userEvent.click(add);
    await expect(args.onSave).toHaveBeenCalledWith({
      project_id: "proj-3", project_name: "Depot refit", project_code: "DEP", allows: false, include_children: false, inherit: true,
      kinds: ["review"], reason: "Programme policy applies.",
    });
  },
};

/** Governance profiles reach child projects by their own targets, so a refusal of only that kind has no "takes a parent" choice. */
export const OffersNoInheritanceForProfilesAlone: Story = {
  play: async () => {
    const form = await dialog();
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Defining their own" }), "disallows");
    await expect(form.getByRole("checkbox", { name: "Takes a parent project's" })).toBeInTheDocument();
    await userEvent.click(form.getByRole("checkbox", { name: "Governance profiles" }));
    await expect(form.queryByRole("checkbox", { name: "Takes a parent project's" })).toBeNull();
    await userEvent.click(form.getByRole("checkbox", { name: "Review policy" }));
    await expect(form.getByRole("checkbox", { name: "Takes a parent project's" })).toBeInTheDocument();
  },
};

export const RefusesASecondExemptionOfTheSameEffect: Story = {
  args: { exemptions: [DEFINITION_EXEMPTION] },
  play: async () => {
    const form = await dialog();
    await waitFor(() => expect(form.getByRole("option", { name: "SIG Signalling upgrade" })).toBeInTheDocument());
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Project" }), "proj-2");
    await expect(await form.findByText(/already has an exemption with this effect/)).toBeInTheDocument();
    await expect(form.getByRole("button", { name: "Add exemption" })).toBeDisabled();
  },
};

/** An exemption that also covers kinds the person does not manage keeps its shared choices. */
export const KeepsWhatTheOtherHalfShares: Story = {
  args: {
    initial: DEFINITION_EXEMPTION, exemptions: [DEFINITION_EXEMPTION],
    settings: CONTROL.settings.map((s) => ({ ...s, can_change: s.kind.startsWith("traceability") })),
  },
  play: async () => {
    const form = await dialog("Edit exemption");
    await expect(form.getByRole("combobox", { name: "Project" })).toBeDisabled();
    await expect(form.getByRole("combobox", { name: "Defining their own" })).toBeDisabled();
    await expect(form.getByRole("checkbox", { name: "Approval policy" })).toBeDisabled();
    await expect(form.getByRole("checkbox", { name: "Traceability matrices" })).toBeEnabled();
  },
};
