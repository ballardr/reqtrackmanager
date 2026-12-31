/**
 * Module: modules/traceability/policyText
 *
 * Pure helpers shared by the review and baseline policy screens: the wording of where a setting comes from, the
 * conversion between a review policy row as the API returns it and as the form edits it, and the rules a form checks
 * before it offers Save.
 *
 * Responsibilities:
 * - Name a policy source (`project`, `parent_project` or a profile's name) in formal words.
 * - Convert `ReviewSettings` (a resolved principal) to `ReviewSettingsValues` (a principal reference) and back to text.
 * - State why review or baseline settings cannot be saved yet.
 *
 * Design decisions: kept apart from the components so each component file exports only components. The limits match
 * the backend schema (`ReviewSettingsIn`: interval 1 to 3650 days, lead 0 to 365 days).
 */
import type {
  BaselineSettings, ConfigurationApply, ConfigurationCheck, ConfigurationModule, ConfigurationRequirement, ConfigurationSetting, ConfigurationType, LinkReviewRule, ReviewSettings, ReviewSettingsValues,
} from "./types";

/** The longest review interval the API accepts, in days. */
export const REVIEW_INTERVAL_MAX_DAYS = 3650;
/** The longest reminder lead the API accepts, in days. */
export const REVIEW_LEAD_MAX_DAYS = 365;

/** Review settings with nothing set. */
export const EMPTY_REVIEW_VALUES: ReviewSettingsValues = { interval_days: null, lead_days: null, default_owner: null };

/** The baseline policy a project or profile that has set nothing starts its form from. */
export const DEFAULT_BASELINE_SETTINGS: BaselineSettings = {
  applies_to_stage: true, applies_to_manual: false, applies_to_moves: false, approval_checks: "off", notify_managers: true,
  checks: [], required_fields: [],
};

/**
 * @param source A source as the API names it: a profile's name, `project`, `parent_project` or nothing.
 * @returns The words shown for it ("This project", "Parent project", the profile's name, or an empty string).
 */
export function sourceLabel(source: string | null | undefined): string {
  if (!source) return "";
  if (source === "project") return "This project";
  if (source === "parent_project") return "Parent project";
  return source;
}

/**
 * @param sources The sources that give one setting.
 * @returns The sources as one sentence fragment ("Profile A, This project"), or an empty string.
 */
export function sourcesLabel(sources: readonly string[]): string {
  return sources.map(sourceLabel).join(", ");
}

/**
 * @param settings A policy row as the API returns it, or `null` for none.
 * @returns The same settings as a form edits them (the default owner reduced to a reference).
 */
export function reviewValuesOf(settings: ReviewSettings | null): ReviewSettingsValues {
  if (!settings) return EMPTY_REVIEW_VALUES;
  const owner = settings.default_owner;
  return {
    interval_days: settings.interval_days,
    lead_days: settings.lead_days,
    default_owner: owner ? { type: owner.type, id: owner.id } : null,
  };
}

/**
 * @param values The review settings a form holds.
 * @returns Why they cannot be saved, or `null` when they can.
 */
export function reviewProblem(values: ReviewSettingsValues): string | null {
  const { interval_days: interval, lead_days: lead } = values;
  if (interval !== null && (!Number.isInteger(interval) || interval < 1 || interval > REVIEW_INTERVAL_MAX_DAYS)) {
    return `The review interval is a whole number of days from 1 to ${REVIEW_INTERVAL_MAX_DAYS}.`;
  }
  if (lead !== null && (!Number.isInteger(lead) || lead < 0 || lead > REVIEW_LEAD_MAX_DAYS)) {
    return `The reminder lead is a whole number of days from 0 to ${REVIEW_LEAD_MAX_DAYS}.`;
  }
  return null;
}

/**
 * @param text The text of a number input.
 * @returns The number it holds, or `null` when it is empty or not a number.
 */
export function numberOrNull(text: string): number | null {
  if (text.trim() === "") return null;
  const parsed = Number(text);
  return Number.isNaN(parsed) ? null : parsed;
}

/** The key suffix of the baseline check that uses a policy's required fields. */
const REQUIRED_FIELDS_CHECK_SUFFIX = ":required_fields";

/**
 * @param checks The namespaced keys of the checks a policy enables.
 * @returns Whether the Required fields check is among them.
 */
export function usesRequiredFields(checks: readonly string[]): boolean {
  return checks.some((key) => key.endsWith(REQUIRED_FIELDS_CHECK_SUFFIX));
}

/**
 * @param settings The baseline policy a form holds.
 * @returns Why it cannot be saved, or `null` when it can.
 */
export function baselineProblem(settings: BaselineSettings): string | null {
  if (!settings.applies_to_stage && !settings.applies_to_manual && !settings.applies_to_moves && settings.approval_checks === "off") {
    return "Select at least one kind of baseline, approval or record move for the checks to run before.";
  }
  return null;
}

/**
 * @param left A baseline policy.
 * @param right Another baseline policy.
 * @returns Whether both hold the same values, ignoring the order of checks and fields.
 */
export function sameBaseline(left: BaselineSettings, right: BaselineSettings): boolean {
  const fields = (s: BaselineSettings) => s.required_fields.map((f) => `${f.artefact_type}/${f.subtype ?? ""}/${f.field_key}`).sort().join("|");
  return left.applies_to_stage === right.applies_to_stage
    && left.applies_to_manual === right.applies_to_manual
    && left.applies_to_moves === right.applies_to_moves
    && left.approval_checks === right.approval_checks
    && left.notify_managers === right.notify_managers
    && [...left.checks].sort().join("|") === [...right.checks].sort().join("|")
    && fields(left) === fields(right);
}

/**
 * @param row Whether a check or required field runs before stage baselines, manual baselines, manual approvals,
 * automated approvals and forward status changes.
 * @returns What it runs before, in words ("Stage baselines, manual approvals"), or "Nothing".
 */
export function runsBeforeLabel(
  row: { stage: boolean; manual: boolean; manual_approval: boolean; automated_approval: boolean; move: boolean },
): string {
  const parts = [
    row.stage && "stage baselines",
    row.manual && "manual baselines",
    row.manual_approval && "manual approvals",
    row.automated_approval && "automated approvals",
    row.move && "status changes",
  ].filter((part): part is string => Boolean(part));
  const text = parts.join(", ");
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : "Nothing";
}

/**
 * @param rule One link review row.
 * @returns A key that is the same for two rows of the same record type and link type, which a policy holds at most once.
 */
export function linkReviewKey(rule: LinkReviewRule): string {
  return `${rule.artefact_type ?? ""}/${rule.link_type_id ?? ""}`;
}

/**
 * @param left One list of link review rows.
 * @param right Another.
 * @returns Whether both hold the same rows, ignoring order.
 */
export function sameLinkReview(left: LinkReviewRule[], right: LinkReviewRule[]): boolean {
  const text = (rules: LinkReviewRule[]) =>
    rules.map((r) => `${linkReviewKey(r)}/${r.review_required}/${r.not_valid}/${r.notify}`).sort().join("|");
  return text(left) === text(right);
}

/**
 * @param row One configuration requirement.
 * @returns A key that is the same for two rows of the same kind, key and part, which a policy holds at most once. Two type
 * names that differ only in capital letters are one name.
 */
export function configurationKey(row: Pick<ConfigurationRequirement, "kind" | "key" | "sub_component">): string {
  const part = row.sub_component ?? "";
  return `${row.kind}/${row.key}/${row.kind === "type" ? part.trim().toLowerCase() : part}`;
}

/**
 * @param left One list of configuration requirements.
 * @param right Another.
 * @returns Whether both hold the same rows, ignoring order.
 */
export function sameConfiguration(left: ConfigurationRequirement[], right: ConfigurationRequirement[]): boolean {
  const text = (rows: ConfigurationRequirement[]) =>
    rows.map((r) => `${configurationKey(r)}/${r.sub_component ?? ""}/${r.level}/${r.enforcement}/${JSON.stringify(r.value ?? null)}`).sort().join("|");
  return text(left) === text(right);
}

/**
 * @param row One requirement.
 * @param modules The modules a row may name.
 * @param checks The checks a row may name.
 * @param settings The settings a row may name.
 * @param types The record types a row may name.
 * @returns What the requirement asks, as a person reads it ("Workflow Capture: Workflows", "Every workflow has a diagram",
 * "Requirement: Safety Requirement").
 */
export function requirementName(
  row: ConfigurationRequirement, modules: ConfigurationModule[], checks: ConfigurationCheck[], settings: ConfigurationSetting[] = [],
  types: ConfigurationType[] = [],
): string {
  if (row.kind === "type") return `${types.find((t) => t.key === row.key)?.name ?? "A record type that is not available"}: ${row.sub_component ?? ""}`;
  if (row.kind === "check") return checks.find((c) => c.key === row.key)?.name ?? "A check that is no longer available";
  if (row.kind === "setting") return settings.find((s) => s.key === row.key)?.name ?? "A setting that is no longer available";
  const module = modules.find((m) => m.key === row.key);
  if (!module) return "A module that is not available";
  const part = row.sub_component ? module.parts.find((p) => p.key === row.sub_component)?.name ?? row.sub_component : null;
  return part ? `${module.name}: ${part}` : module.name;
}

/**
 * @param row One requirement.
 * @param settings The settings a row may name.
 * @returns The value a setting row asks for in words (the labels the setting gives its values), empty for a module and a check.
 */
export function requirementValueText(row: ConfigurationRequirement, settings: ConfigurationSetting[]): string {
  const setting = settings.find((s) => s.key === row.key);
  if (row.kind !== "setting" || !setting || row.value === undefined || row.value === null) return "";
  const labels = new Map<string, string>([
    ...setting.choices.map((c) => [c.value, c.label] as const),
    ...setting.entries.flatMap((e) => [[e.key, e.label] as const, ...e.choices.map((c) => [c.value, c.label] as const)]),
  ]);
  const named = (value: string) => labels.get(value) ?? value;
  if (typeof row.value === "string") return named(row.value);
  if (Array.isArray(row.value)) return row.value.map(named).join(", ");
  return Object.entries(row.value).map(([key, text]) => `${named(key)}: ${named(text)}`).join(", ");
}

const LEVEL_SENTENCE: Record<ConfigurationRequirement["level"], string> = {
  informational: "A gap is noted in governance health.",
  warning: "A gap is highlighted as a warning.",
  required: "A gap also refuses a stage or manual baseline.",
};

/**
 * @param row One complete requirement.
 * @param modules The modules a row may name.
 * @param checks The checks a row may name.
 * @param settings The settings a row may name.
 * @param types The record types a row may name.
 * @param ownedByProfile Whether the requirement is a profile's rather than one project's own.
 * @returns What the requirement does, in sentences: what must hold, what is done about it and how serious a gap is.
 */
export function requirementSummary(
  row: ConfigurationRequirement, modules: ConfigurationModule[], checks: ConfigurationCheck[], settings: ConfigurationSetting[],
  types: ConfigurationType[], ownedByProfile: boolean,
): string {
  const subject = ownedByProfile ? "Every project this profile reaches" : "This project";
  const name = requirementName(row, modules, checks, settings, types);
  const setting = settings.find((s) => s.key === row.key);
  const sentences: string[] = [];
  if (row.kind === "module") sentences.push(`${subject} must have ${name} switched on.`);
  else if (row.kind === "type") sentences.push(`${subject} must offer the type ${name}.`);
  else if (row.kind === "check") sentences.push(`${subject} must pass the check "${name}".`);
  else sentences.push(`${subject} must hold ${name} at: ${requirementValueText(row, settings)}.`);
  if (row.kind === "module" && row.enforcement === "apply") sentences.push("It is switched on once.");
  if (row.kind === "module" && row.enforcement === "lock") sentences.push("It is switched on and cannot be switched off.");
  if (row.kind === "type" && row.enforcement === "apply") sentences.push("It is added once where it is missing.");
  if (row.kind === "type" && row.enforcement === "lock") sentences.push("It is added where it is missing and cannot be renamed, hidden or deleted.");
  if (row.kind === "setting" && row.enforcement === "apply") sentences.push("The value is written once.");
  if (row.kind === "setting" && row.enforcement === "lock") sentences.push("The value is written and locked.");
  if (row.kind === "setting" && setting?.check_only_reason) sentences.push(`It is reported only: ${setting.check_only_reason}`);
  sentences.push(LEVEL_SENTENCE[row.level]);
  return sentences.join(" ");
}

/**
 * @param apply What re-applying requirements did.
 * @returns One sentence counting what was applied, left as it was, skipped and refused.
 */
export function applySummary(apply: ConfigurationApply): string {
  const count = (outcome: string) => apply.results.filter((r) => r.outcome === outcome).length;
  const projects = new Set(apply.results.map((r) => r.project_id)).size;
  if (apply.results.length === 0) return "No requirement writes a value.";
  return `Applied ${count("applied")}, unchanged ${count("unchanged")}, skipped ${count("skipped")}, refused ${count("failed")} across ${projects} ${projects === 1 ? "project" : "projects"}.`;
}
