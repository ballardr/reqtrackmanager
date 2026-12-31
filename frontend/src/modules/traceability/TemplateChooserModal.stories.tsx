import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildMatrixTemplateOptions, buildTemplateOptions } from "./ruleFixtures";
import { TemplateChooserModal } from "./TemplateChooserModal";
import { matrixTemplates, ruleTemplates, type Template } from "./templates";

const meta: Meta = {
  title: "Modules/Traceability/TemplateChooserModal",
  component: TemplateChooserModal,
};
export default meta;

type Story = StoryObj;

const dialog = () => within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
const select = (name: string) => dialog().getByRole("combobox", { name });
const continueButton = () => dialog().getByRole("button", { name: "Continue" });
const offered = () => Array.from((select("Template") as HTMLSelectElement).options).map((option) => option.label);

function chooser<T>(templates: Template<T>[], onChoose: (values: T) => void, title = "New rule from template") {
  return <TemplateChooserModal title={title} templates={templates} onChoose={onChoose} onClose={fn()} />;
}

/** The default requirement and link types are preselected, and the chosen names make the rule. */
export const DerivationRule: StoryObj<{ onChoose: (values: unknown) => void }> = {
  args: { onChoose: fn() },
  render: ({ onChoose }) => chooser(ruleTemplates(buildTemplateOptions()), onChoose),
  play: async ({ args }) => {
    await expect(offered()).toEqual([
      "Choose a template",
      "Requirement has a verifying action",
      "Project requirement derives from a Stakeholder requirement",
      "Stakeholder requirement derives from a Business requirement",
      "Decision addresses a Pain Point",
      "Approved records link only to approved records",
      "Uses organisation Strategy only",
      "Generic: link to one record type",
      "Generic: link to either of two record types",
    ]);
    await expect(continueButton()).toBeDisabled();
    await userEvent.selectOptions(select("Template"), "project_derives");
    await expect(requiredCaptions(document.body)).toEqual(
      expect.arrayContaining(["Template", "Project requirement type", "Stakeholder requirement type", "Links counted"]),
    );
    await expect(select("Project requirement type")).toHaveValue("requirement|Project Requirement");
    await expect(select("Stakeholder requirement type")).toHaveValue("requirement|Stakeholder Requirement");
    await expect(select("Links counted")).toHaveValue("lt-1");
    await userEvent.click(continueButton());
    await expect(args.onChoose).toHaveBeenCalledWith({
      name: "Project Requirement derives from Stakeholder Requirement", description: "", level: "informational", enabled: true,
      source_type: "requirement", source_subtype: "Project Requirement", applies_when: null,
      requires: {
        op: "link", link_types: { mode: "types", ids: ["lt-1"] }, direction: "outgoing", min: 1,
        targets: [{ artefact_type: "requirement", subtype: "Stakeholder Requirement" }],
      },
    });
  },
};

/** Renamed vocabularies: one keyword match is preselected, otherwise the person chooses, and a missing link type counts any link. */
export const RenamedVocabulary: StoryObj<{ onChoose: (values: unknown) => void }> = {
  args: { onChoose: fn() },
  render: ({ onChoose }) =>
    chooser(ruleTemplates(buildTemplateOptions({ requirementTypes: ["Stakeholder need", "System"], linkNames: [] })), onChoose),
  play: async ({ args }) => {
    await userEvent.selectOptions(select("Template"), "project_derives");
    await expect(select("Stakeholder requirement type")).toHaveValue("requirement|Stakeholder need");
    await expect(select("Project requirement type")).toHaveValue("");
    await expect(select("Links counted")).toHaveValue("any");
    await expect(continueButton()).toBeDisabled();
    await userEvent.selectOptions(select("Project requirement type"), "requirement|System");
    await userEvent.click(continueButton());
    await expect(args.onChoose).toHaveBeenCalledWith(expect.objectContaining({
      name: "System derives from Stakeholder need",
      requires: expect.objectContaining({ link_types: { mode: "any" } }),
    }));
  },
};

/** A project's own word for a requirement names the templates that speak of the record type. */
export const ProjectTerminology: StoryObj<{ onChoose: (values: unknown) => void }> = {
  args: { onChoose: fn() },
  render: ({ onChoose }) => chooser(ruleTemplates(buildTemplateOptions({ requirementLabel: "Spec" })), onChoose),
  play: async ({ args }) => {
    await expect(offered()).toContain("Spec has a verifying action");
    await userEvent.selectOptions(select("Template"), "verifying_action");
    await userEvent.click(continueButton());
    await expect(args.onChoose).toHaveBeenCalledWith(expect.objectContaining({ name: "Spec has a verifying action" }));
  },
};

/** With no requirement types, any requirement is preselected. */
export const NoRequirementTypes: Story = {
  render: () => chooser(ruleTemplates(buildTemplateOptions({ requirementTypes: [] })), fn()),
  play: async () => {
    await userEvent.selectOptions(select("Template"), "stakeholder_derives");
    await expect(select("Stakeholder requirement type")).toHaveValue("requirement|");
    await expect(select("Business requirement type")).toHaveValue("requirement|");
  },
};

/** A requirement of an action reads links into the judged record; of either of two types, each in its usual direction. */
export const EitherOfTwoTypes: StoryObj<{ onChoose: (values: unknown) => void }> = {
  args: { onChoose: fn() },
  render: ({ onChoose }) => chooser(ruleTemplates(buildTemplateOptions()), onChoose),
  play: async ({ args }) => {
    await userEvent.selectOptions(select("Template"), "either_type");
    await userEvent.selectOptions(select("Record type"), "requirement|");
    await userEvent.selectOptions(select("Linked record type"), "requirement_action|");
    await expect(continueButton()).toBeDisabled();
    await userEvent.selectOptions(select("Alternative record type"), "decision|");
    await userEvent.click(continueButton());
    await expect(args.onChoose).toHaveBeenCalledWith(expect.objectContaining({
      name: "Requirement links to Action or Decision",
      requires: {
        op: "any",
        children: [
          expect.objectContaining({ direction: "incoming", targets: [{ artefact_type: "requirement_action", subtype: null }] }),
          expect.objectContaining({ direction: "outgoing", targets: [{ artefact_type: "decision", subtype: null }] }),
        ],
      },
    }));
  },
};

/** The approval template is a Required rule enforced at approvals only; the strategy template forbids a project Strategy. */
export const FarEndTemplates: StoryObj<{ onChoose: (values: unknown) => void }> = {
  args: { onChoose: fn() },
  render: ({ onChoose }) => chooser(ruleTemplates(buildTemplateOptions()), onChoose),
  play: async ({ args }) => {
    await userEvent.selectOptions(select("Template"), "approved_links");
    await userEvent.selectOptions(select("Record type"), "requirement|");
    await userEvent.selectOptions(select("Linked record type"), "requirement|");
    await userEvent.click(continueButton());
    await expect(args.onChoose).toHaveBeenLastCalledWith(expect.objectContaining({
      name: "Requirement links only to approved Requirement", level: "required", enforce_at: ["manual_approval", "automated_approval"],
      requires: expect.objectContaining({
        min: 0, max: 0, targets: [{ artefact_type: "requirement", subtype: null, approval: "not_approved" }],
      }),
    }));
  },
};

/** The strategy template is offered only while the Strategy record type is available. */
export const OrganisationStrategyTemplate: StoryObj<{ onChoose: (values: unknown) => void }> = {
  args: { onChoose: fn() },
  render: ({ onChoose }) => chooser(ruleTemplates(buildTemplateOptions()), onChoose),
  play: async ({ args }) => {
    await userEvent.selectOptions(select("Template"), "organisation_strategy_only");
    await userEvent.selectOptions(select("Record type"), "requirement|");
    await userEvent.click(continueButton());
    await expect(args.onChoose).toHaveBeenLastCalledWith(expect.objectContaining({
      name: "Requirement uses organisation Strategy only", level: "required",
      requires: expect.objectContaining({ min: 0, max: 0, targets: [{ artefact_type: "strategy", owner_scope: "project" }] }),
    }));
  },
};

/** Without the Strategy record type the strategy template is not offered. */
export const StrategyTemplateNeedsStrategy: Story = {
  render: () => chooser(ruleTemplates(buildTemplateOptions({ unavailable: ["strategy"] })), fn()),
  play: async () => {
    await expect(offered()).not.toContain("Uses organisation Strategy only");
    await expect(offered()).toContain("Approved records link only to approved records");
  },
};

/** A template whose record types are switched off is not offered. */
export const UnavailableTypesAreNotOffered: Story = {
  render: () => chooser(ruleTemplates(buildTemplateOptions({ unavailable: ["decision", "requirement_action"] })), fn()),
  play: async () => {
    await expect(offered()).not.toContain("Decision addresses a Pain Point");
    await expect(offered()).not.toContain("Requirement has a verifying action");
    await userEvent.selectOptions(select("Template"), "one_type");
    const targets = Array.from((select("Linked record type") as HTMLSelectElement).options).map((option) => option.label);
    await expect(targets).not.toContain("Decision");
    await expect(targets).toContain("Pain Point");
  },
};

/** The three-column matrix takes each requirement type and reads the links the derived requirements authored. */
export const BusinessChainMatrix: StoryObj<{ onChoose: (values: unknown) => void }> = {
  args: { onChoose: fn() },
  render: ({ onChoose }) => chooser(matrixTemplates(buildMatrixTemplateOptions()), onChoose, "New matrix from template"),
  play: async ({ args }) => {
    await expect(offered()).toEqual([
      "Choose a template",
      "Requirements to verifying actions",
      "Business to Stakeholder to Project requirements",
      "Stakeholder requirements to Project requirements",
      "Pain Points to Decisions",
      "Generic: one record type to another",
    ]);
    await userEvent.selectOptions(select("Template"), "business_chain");
    await userEvent.click(continueButton());
    const column = (subtype: string) => ({
      label: "", direction: "incoming", link_types: { mode: "types", ids: ["lt-1"] }, targets: [{ artefact_type: "requirement", subtype }],
    });
    await expect(args.onChoose).toHaveBeenCalledWith({
      name: "Business Requirement to Stakeholder Requirement to Project Requirement", description: "",
      definition: {
        rows: { artefact_type: "requirement", subtype: "Business Requirement", applies_when: null },
        levels: [column("Stakeholder Requirement"), column("Project Requirement")],
      },
    });
  },
};

/** Pain points lead to the decisions that author an "Addresses" link to them. */
export const PainPointMatrix: StoryObj<{ onChoose: (values: unknown) => void }> = {
  args: { onChoose: fn() },
  render: ({ onChoose }) => chooser(matrixTemplates(buildMatrixTemplateOptions()), onChoose, "New matrix from template"),
  play: async ({ args }) => {
    await userEvent.selectOptions(select("Template"), "pain_points_to_decisions");
    await expect(select("Links counted")).toHaveValue("lt-2");
    await userEvent.click(continueButton());
    await expect(args.onChoose).toHaveBeenCalledWith(expect.objectContaining({
      name: "Pain Points to Decisions",
      definition: {
        rows: { artefact_type: "pain_point", subtype: null, applies_when: null },
        levels: [expect.objectContaining({ direction: "incoming", link_types: { mode: "types", ids: ["lt-2"] } })],
      },
    }));
  },
};
