/** The dialogs of a comparison's parts in the states their tabs do not show: a new and a read-only option and criterion, a cell to confirm, and the scoring settings. */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, within } from "storybook/test";

import { api } from "../../../api/client";
import { fieldWidthViolations } from "../../../testing/fieldWidths";
import { withRouter, withToast } from "../../../testing/storybook-helpers";
import { CellDialog } from "./CellDialog";
import { CriterionDialog } from "./CriterionDialog";
import { usualSettings } from "./criterionSettings";
import { buildCell, buildComparison, buildCriterion, buildOption, COMPARISON_ID, mockComparisonReads, PROJECT_ID } from "./fixtures";
import { OptionDialog } from "./OptionDialog";
import { ScoringSettingsDialog } from "./ScoringSettingsDialog";
import type { PartReference } from "./types";

const SCALE = { min: 1, max: 5 };
const at = { projectId: PROJECT_ID, comparisonId: COMPARISON_ID };
const REQUIREMENT: PartReference = {
  is_readable: true, is_deleted: false, record_type: "requirement", record_type_label: "Requirement", record_id: "req-1", unique_code: "REQ-001",
  title: "Keep the order of events", status: "approved", is_ended: false, project_id: PROJECT_ID, project_code: "ALPHA", organization_id: "org-1",
  organization_code: "ORG",
};
const onSave = fn();
const onConfirm = fn();

const meta: Meta = {
  title: "Modules/Decisions/Comparisons/ComparisonPartDialogs",
  decorators: [withRouter("/"), withToast()],
  beforeEach: () => {
    mockComparisonReads();
    spyOn(api, "post").mockResolvedValue({});
  },
};
export default meta;

type Story = StoryObj;

const dialogNamed = async (name: string) => within(await screen.findByRole("dialog", { name }));

/** Either a name or a record is enough for a new option. */
export const NewOption: Story = {
  render: () => <OptionDialog {...at} option={null} scale={SCALE} editable onSave={onSave} onClose={fn()} />,
  play: async () => {
    const dialog = await dialogNamed("New option");
    await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Tender of Example Ltd");
    await userEvent.type(dialog.getByRole("textbox", { name: "Supplier" }), "Example Ltd");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(onSave).toHaveBeenCalledWith({
      label: "Tender of Example Ltd", supplier: "Example Ltd", description: null, external_reference: null, url: null, record: null,
    });
  },
};

/** An address that is not a web address is shown and never a link. */
export const ReadOnlyOption: Story = {
  render: () => <OptionDialog {...at} option={buildOption({ url: "javascript:alert(1)", record: REQUIREMENT, record_rating: "High" })} scale={SCALE} editable={false} onSave={onSave} onClose={fn()} />,
  play: async () => {
    const dialog = await dialogNamed("Managed queue");
    await expect(dialog.getByText("javascript:alert(1)").closest("a")).toBeNull();
    await expect(dialog.getByRole("link", { name: /REQ-001/ })).toBeInTheDocument();
    await expect(dialog.getByText("High")).toBeInTheDocument();
    await expect(dialog.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
  },
};

/** Each type offers only its own settings, and a mandatory Scale needs the score that meets it. */
export const NewCriterion: Story = {
  render: () => <CriterionDialog {...at} criterion={null} scale={SCALE} isIndependent editable onSave={onSave} onClose={fn()} />,
  play: async () => {
    const dialog = await dialogNamed("New evaluation criterion");
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Meets the security policy");
    await expect(dialog.getByRole("textbox", { name: "Meaning of the lowest score" })).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("checkbox", { name: "Every option has to meet it" }));
    await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(dialog.getByRole("spinbutton", { name: /^Minimum score/ }), "3");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(onSave).toHaveBeenLastCalledWith(expect.objectContaining({ criterion_type: "scale", is_mandatory: true, minimum_score: "3", is_weighted: true }));
    const type = dialog.getByRole("combobox", { name: "Type" });
    await userEvent.selectOptions(type, "number");
    await userEvent.type(dialog.getByRole("textbox", { name: "Unit" }), "EUR");
    await userEvent.click(dialog.getByRole("checkbox", { name: "Each evaluator separately" }));
    await expect(dialog.queryByRole("checkbox", { name: "Has a scale of its own" })).not.toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(onSave).toHaveBeenLastCalledWith(expect.objectContaining({
      criterion_type: "number", unit: "EUR", given_by_evaluators: true, is_mandatory: false, is_weighted: false, minimum_score: null,
    }));
    await userEvent.selectOptions(type, "pass_fail");
    await expect(dialog.queryByRole("textbox", { name: "Meaning of the lowest score" })).not.toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(onSave).toHaveBeenLastCalledWith(expect.objectContaining({ label: "Meets the security policy", criterion_type: "pass_fail", is_mandatory: true, unit: null, sources: [] }));
    // A name is long text by nature.
    await expect(fieldWidthViolations(document.body).filter((v) => !v.includes('"Name"'))).toEqual([]);
  },
};

const NUMBER = { ...buildCriterion({ ...usualSettings("number"), label: "Price", unit: "EUR" }) };

/** A number counts once its method is complete: by ranges that end above each other, in proportion, or by order. */
export const HowANumberIsScored: Story = {
  render: () => <CriterionDialog {...at} criterion={NUMBER} scale={SCALE} isIndependent={false} editable onSave={onSave} onClose={fn()} />,
  play: async () => {
    const dialog = await dialogNamed("Edit Price");
    const save = dialog.getByRole("button", { name: "Save" });
    const type = async (name: string, text: string) => {
      const field = dialog.getByRole("spinbutton", { name });
      await userEvent.clear(field);
      await userEvent.type(field, text);
    };
    await expect(save).toBeEnabled();
    await userEvent.click(dialog.getByRole("checkbox", { name: "Adds to the total" }));
    await expect(save).toBeDisabled();

    await userEvent.click(dialog.getByRole("radio", { name: "By ranges" }));
    await expect(dialog.getByRole("button", { name: "Remove range 1" })).toBeDisabled();
    await userEvent.click(dialog.getByRole("button", { name: "Add range" }));
    for (const [index, score] of ["4", "2", "1"].entries()) await type(`Score of range ${index + 1}`, score);
    await type("Upper limit of range 1", "10");
    await type("Upper limit of range 2", "5");
    await expect(dialog.getByText("Each range has to end above the one before it.")).toBeInTheDocument();
    await expect(save).toBeDisabled();
    await type("Upper limit of range 2", "100");
    await expect(fieldWidthViolations(document.body).filter((v) => !v.includes('"Name"'))).toEqual([]);
    await userEvent.click(save);
    await expect(onSave).toHaveBeenLastCalledWith(expect.objectContaining({
      is_weighted: true, number_scoring: { method: "ranges", ranges: [{ up_to: "10", score: "4" }, { up_to: "100", score: "2" }, { up_to: null, score: "1" }] },
    }));

    await userEvent.click(dialog.getByRole("radio", { name: "In proportion between two numbers" }));
    await type("Number that scores 1 (EUR)", "50000");
    await type("Number that scores 5 (EUR)", "10000");
    await userEvent.click(save);
    await expect(onSave).toHaveBeenLastCalledWith(expect.objectContaining({ number_scoring: { method: "proportion", lowest_at: "50000", highest_at: "10000" } }));

    await userEvent.click(dialog.getByRole("radio", { name: "By order among the options" }));
    await expect(save).toBeDisabled();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Best number" }), "The lowest number");
    await userEvent.click(save);
    await expect(onSave).toHaveBeenLastCalledWith(expect.objectContaining({
      number_scoring: { method: "order", best: "lowest", top: "5", middle: "3", bottom: "1" },
    }));
    await type("Score of the worst number", "9");
    await expect(dialog.getByText("Each score: between 1 and 5.")).toBeInTheDocument();
    await expect(save).toBeDisabled();
  },
};

/** What a pass and a fail count as can be set, on the criterion's own scale; a pass has to score more. */
export const WhatAPassCountsAs: Story = {
  render: () => (
    <CriterionDialog
      {...at} criterion={buildCriterion({ ...usualSettings("pass_fail"), is_weighted: true })} scale={SCALE} isIndependent={false} editable onSave={onSave} onClose={fn()}
    />
  ),
  play: async () => {
    const dialog = await dialogNamed("Edit Fit with the need");
    await userEvent.click(dialog.getByRole("checkbox", { name: "Has a scale of its own" }));
    const highest = dialog.getByRole("spinbutton", { name: "Highest score of the criterion" });
    await userEvent.clear(highest);
    await userEvent.type(highest, "10");
    await expect(dialog.getByRole("spinbutton", { name: "Score of a pass" })).toHaveAttribute("placeholder", "10");
    await userEvent.type(dialog.getByRole("spinbutton", { name: "Score of a pass" }), "2");
    await userEvent.type(dialog.getByRole("spinbutton", { name: "Score of a fail" }), "4");
    await expect(dialog.getByText("A pass must score more than a fail.")).toBeInTheDocument();
    await userEvent.clear(dialog.getByRole("spinbutton", { name: "Score of a pass" }));
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(onSave).toHaveBeenLastCalledWith(expect.objectContaining({ scale_min: 1, scale_max: 10, pass_score: null, fail_score: "4" }));
  },
};

/** A reader sees the scale and how the number is scored in words. */
export const ReadOnlyNumberThatCounts: Story = {
  render: () => (
    <CriterionDialog
      {...at} scale={SCALE} isIndependent={false} editable={false} onSave={onSave} onClose={fn()}
      criterion={{ ...NUMBER, is_weighted: true, number_scoring: { method: "ranges", ranges: [{ up_to: "10", score: "4" }, { up_to: null, score: "1" }] } }}
    />
  ),
  play: async () => {
    const dialog = await dialogNamed("Price");
    await expect(dialog.getByText("1 to 5")).toBeInTheDocument();
    await expect(dialog.getByText("Up to 10 EUR: 4; above: 1")).toBeInTheDocument();
  },
};

/** Records a reader may not view are a number and nothing else. */
export const ReadOnlyCriterion: Story = {
  render: () => <CriterionDialog {...at} scale={SCALE} isIndependent={false} criterion={buildCriterion({ sources: [REQUIREMENT], hidden_sources: 2 })} editable={false} onSave={onSave} onClose={fn()} />,
  play: async () => {
    const dialog = await dialogNamed("Fit with the need");
    await expect(dialog.getByText("2 more records you do not have access to")).toBeInTheDocument();
  },
};

/** A text is written in Markdown in the dialog of its cell. */
export const ATextCell: Story = {
  render: () => (
    <CellDialog
      {...at} option={{ id: "option-1", label: "Managed queue" }} criterion={buildCriterion({ ...usualSettings("text"), label: "Known limits" })} scale={SCALE} editable
      onSave={onSave} onClose={fn()} cell={buildCell({ text_value: "256 KB" })}
    />
  ),
  play: async () => {
    const dialog = await dialogNamed("Managed queue: Known limits");
    await userEvent.type(dialog.getByRole("textbox", { name: "Text" }), " in one message");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(onSave).toHaveBeenLastCalledWith({ option_id: "option-1", criterion_id: "criterion-1", text_value: "256 KB in one message" });
  },
};

/** A value whose record changed is confirmed as it is; its evidence can be removed. */
export const ACellToConfirm: Story = {
  render: () => (
    <CellDialog
      {...at} option={{ id: "option-1", label: "Managed queue" }} criterion={buildCriterion()} scale={{ min: 1, max: 5 }} editable onSave={onSave}
      onConfirm={onConfirm} onClose={fn()} cell={buildCell({ score: "4.000", evidence: [REQUIREMENT], hidden_evidence: 1, needs_reassessment_since: "2027-01-15T09:00:00Z" })}
    />
  ),
  play: async () => {
    const dialog = await dialogNamed("Managed queue: Fit with the need");
    await userEvent.click(dialog.getByRole("button", { name: "Confirm value" }));
    await expect(onConfirm).toHaveBeenCalled();
    await userEvent.click(dialog.getByRole("button", { name: /^Remove Keep the order of events/ }));
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(onSave).toHaveBeenLastCalledWith({ option_id: "option-1", criterion_id: "criterion-1", evidence: [] });
  },
};

/** The server's question is repeated before scores are withheld. */
export const ScoringSettings: Story = {
  render: () => (
    <ScoringSettingsDialog comparison={buildComparison()} question={{ field: "confirm_mode_change", text: "This comparison has scores." }} onSave={onSave} onDismiss={fn()} onClose={fn()} />
  ),
  play: async () => {
    const question = await dialogNamed("Change how the comparison is scored?");
    await expect(question.getByText("This comparison has scores.")).toBeInTheDocument();
    await userEvent.click(question.getByRole("button", { name: "Change scoring" }));
    await expect(onSave).toHaveBeenLastCalledWith(expect.objectContaining({ confirm_mode_change: true, scale_min: 1, scale_max: 5, spread_threshold: "2" }));
  },
};

/** Every score can be affected by a new scale, so the question is asked here too. */
export const ScoringSettingsAskAboutScores: Story = {
  render: () => (
    <ScoringSettingsDialog comparison={buildComparison()} question={{ field: "existing_scores", text: "Scores were given." }} onSave={onSave} onDismiss={fn()} onClose={fn()} />
  ),
  play: async () => {
    const question = await dialogNamed("Keep or convert the scores?");
    await userEvent.click(question.getByRole("radio", { name: "Keep the scores" }));
    await userEvent.click(question.getByRole("button", { name: "Save" }));
    await expect(onSave).toHaveBeenLastCalledWith(expect.objectContaining({ existing_scores: "keep" }));
  },
};

/** What the type enforces is shown and unavailable with the reason; the rest is edited and sent with it. */
export const AnEnforcedCriterion: Story = {
  render: () => (
    <CriterionDialog
      {...at} scale={SCALE} isIndependent={false} editable onSave={onSave} onClose={fn()}
      criterion={buildCriterion({ is_mandatory: true, minimum_score: "3.000", enforced_by_type: "Tender evaluation" })}
    />
  ),
  play: async () => {
    const dialog = await dialogNamed("Edit Fit with the need");
    const fixed = [
      dialog.getByRole("textbox", { name: "Name" }), dialog.getByRole("combobox", { name: "Type" }),
      dialog.getByRole("checkbox", { name: "Has a scale of its own" }), dialog.getByRole("checkbox", { name: "Every option has to meet it" }), dialog.getByRole("spinbutton", { name: /^Minimum score/ }),
    ];
    for (const field of fixed) await expect(field).toBeDisabled();
    // A locked text field is dimmed as a locked select is, so it does not look editable.
    for (const field of fixed.filter((f) => f.matches(".input"))) await expect(Number(getComputedStyle(field).opacity)).toBeLessThan(1);
    await expect(dialog.getAllByText("Enforced by Tender evaluation")).toHaveLength(fixed.length);
    await expect(dialog.getByRole("checkbox", { name: "Adds to the total" })).toBeEnabled();
    await userEvent.type(dialog.getByRole("textbox", { name: "Description" }), " Revised.");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(onSave).toHaveBeenLastCalledWith(expect.objectContaining({ label: "Fit with the need", is_mandatory: true, minimum_score: "3" }));
  },
};
