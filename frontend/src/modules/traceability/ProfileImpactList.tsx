/**
 * Module: modules/traceability/ProfileImpactList
 *
 * A governance profile's effect on the projects it reaches, as a list narrowed by a search (project name or code) and
 * by outcome, by whether the profile applies and by the project's stored choice.
 *
 * Responsibilities: own the search and filters, draw the sortable table, capped at a screenful with Show all, and say
 * when no project is reached or none matches.
 *
 * Design decisions: the search, filters and sort live in the address, so Back and a shared link keep them. The caller
 * holds the sort, because every table of the page shares the one `sort` parameter.
 *
 * Dependencies: `FilteredRows`, `DirectoryTable`, `CappedList`.
 */
import { Badge } from "../../components/Badge";
import { CappedList } from "../../components/CappedList";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import type { SortState } from "../../components/sortState";
import { useUrlChoice, useUrlText } from "../../hooks/useUrlFilter";
import { labelOptions } from "../../utils/labelOptions";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { PROFILE_OUTCOME_LABEL, PROFILE_OUTCOME_TONE, type ProfileOutcome, type ProfileProject } from "./types";

/** Whether an applying profile is in effect in a project, in the order the filter lists them. */
type Effect = "yes" | "partial" | "module_off" | "no";

const EFFECT_LABEL: Record<Effect, string> = {
  yes: "Yes",
  partial: "In part",
  module_off: "No: module off in the project",
  no: "No",
};

type Choice = "opted_in" | "opted_out" | "none";

const CHOICE_LABEL: Record<Choice, string> = { opted_in: "Opted in", opted_out: "Opted out", none: "Not set" };

/** A project the profile does not reach is never listed, so its outcome is not offered. */
const OUTCOMES = (Object.keys(PROFILE_OUTCOME_LABEL) as ProfileOutcome[]).filter((outcome) => outcome !== "not_targeted");
const OUTCOME_OPTIONS = OUTCOMES.map((value) => ({ value, label: PROFILE_OUTCOME_LABEL[value] }));

const OUTCOME_HELP = [
  "What the profile does for the project.",
  "Enforced: binds the project.",
  "Exempt: the project is exempt from an Enforced profile.",
  "Applies by default: in effect until the project opts out.",
  "Opted out: the project declined a Default profile.",
  "Opted in: the project chose an Opt-in profile.",
  "Available to opt in: offered and not chosen.",
].join("\n");

const APPLIES_HELP = [
  "Whether the policy is in effect in the project.",
  "Yes: all of it is in effect.",
  "In part: a part it holds policy for is switched off.",
  "No: module off in the project: the profile applies but has no effect.",
  "No: the profile does not apply.",
].join("\n");

const CHOICE_HELP = [
  "What the project has chosen for this profile.",
  "Opted in: the project chose it.",
  "Opted out: the project declined it.",
  "Not set: the project has recorded no choice.",
].join("\n");

export const IMPACT_SORT_KEYS = ["impact_project", "impact_outcome", "impact_applies", "impact_choice"] as const;

/** @param row One project the profile reaches. @returns Whether the policy is in effect there. */
function effectOf(row: ProfileProject): Effect {
  if (!row.applies) return "no";
  if (!row.module_on) return "module_off";
  return row.parts_off.length > 0 ? "partial" : "yes";
}

/** @param row One project. @returns The effect's wording in the table, naming the parts that are off. */
function appliesText(row: ProfileProject): string {
  const effect = effectOf(row);
  return effect === "partial" ? `In part: ${row.parts_off.join(", ")} off` : EFFECT_LABEL[effect];
}

/** @param row One project. @returns Its stored choice. */
function choiceOf(row: ProfileProject): Choice {
  if (row.choice === null) return "none";
  return row.choice ? "opted_in" : "opted_out";
}

const COLUMNS: DirectoryColumn<ProfileProject>[] = [
  {
    key: "impact_project", label: "Project", sortable: true, minWidth: "12rem",
    render: (row) => <CellText lines={2}>{row.project_name} <span className="text-muted">{row.project_code}</span></CellText>,
  },
  {
    key: "impact_outcome", label: "Outcome", sortable: true,
    render: (row) => <Badge tone={PROFILE_OUTCOME_TONE[row.outcome]}>{PROFILE_OUTCOME_LABEL[row.outcome]}</Badge>,
  },
  { key: "impact_applies", label: "Applies", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{appliesText(row)}</CellText> },
  { key: "impact_choice", label: "Project choice", sortable: true, render: (row) => CHOICE_LABEL[choiceOf(row)] },
];

const SORT_VALUES: Record<string, (row: ProfileProject) => SortValue> = {
  impact_project: (row) => row.project_name,
  impact_outcome: (row) => PROFILE_OUTCOME_LABEL[row.outcome],
  impact_applies: appliesText,
  impact_choice: (row) => CHOICE_LABEL[choiceOf(row)],
};

/**
 * @param projects Every project the profile reaches.
 * @param sort The page's sort, or `null` for the server's order (project name).
 * @param onSort Called with the column key of a header click.
 * @returns The list with its search and filters, or a note that no project is reached.
 */
export function ProfileImpactList({
  projects, sort, onSort,
}: { projects: ProfileProject[]; sort: SortState<string> | null; onSort: (key: string) => void }) {
  const [search, setSearch] = useUrlText("impact_search");
  const [outcome, setOutcome] = useUrlChoice("outcome", OUTCOMES);
  const [effect, setEffect] = useUrlChoice("applies", Object.keys(EFFECT_LABEL) as Effect[]);
  const [choice, setChoice] = useUrlChoice("choice", Object.keys(CHOICE_LABEL) as Choice[]);

  if (projects.length === 0) return <p className="text-muted">No project is reached by this profile.</p>;

  return (
    <FilteredRows
      sectionKey="traceability.profileImpact" rows={projects} noun="projects" search={search} onSearch={setSearch}
      searchPlaceholder="Search by project name or code" searchText={(row) => [row.project_name, row.project_code]}
      choices={[
        { key: "outcome", label: "Outcome", help: OUTCOME_HELP, allLabel: "All outcomes", value: outcome, onChange: setOutcome, options: OUTCOME_OPTIONS, of: (row) => row.outcome },
        { key: "applies", label: "Applies", help: APPLIES_HELP, allLabel: "Any", value: effect, onChange: setEffect, options: labelOptions(EFFECT_LABEL), of: effectOf },
        { key: "choice", label: "Project choice", help: CHOICE_HELP, allLabel: "Any", value: choice, onChange: setChoice, options: labelOptions(CHOICE_LABEL), of: choiceOf },
      ]}
    >
      {(matching) => (
        <CappedList
          items={sortRows(matching, sort, SORT_VALUES)} noun="projects" modalTitle="Effect on projects"
          renderList={(items) => (
            <DirectoryTable
              ariaLabel="Projects reached by this profile" columns={COLUMNS} rows={items} rowKey={(row) => row.project_id}
              sort={sort} onSort={onSort} emptyState={null}
            />
          )}
        />
      )}
    </FilteredRows>
  );
}
