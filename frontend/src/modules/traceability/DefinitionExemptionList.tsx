/**
 * Module: modules/traceability/DefinitionExemptionList
 *
 * The projects exempt from the organisation's control of project policy, narrowed by a search over the project's name and
 * code and the reason, by whether the project is allowed to define its own and by the kinds covered.
 *
 * Responsibilities: own the search, filters and sort, draw the table with its row actions, capped at a screenful with
 * Show all, and say when no project is exempt.
 *
 * Design decisions: the search, filters and sort live in the address. The caller holds the draft and decides which rows
 * the person may edit or remove.
 *
 * Dependencies: `FilteredRows`, `DirectoryTable`, `CappedList`, `ActionMenu`.
 */
import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { CappedList } from "../../components/CappedList";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { cycleSort } from "../../components/sortState";
import { useUrlChoice, useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { labelOptions } from "../../utils/labelOptions";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { capitalised, DEFINITION_EFFECT_LABEL, type DefinitionExemption, type DefinitionSetting } from "./definitionApi";
import { GOVERNANCE_HELP } from "./help";

const SORT_KEYS = ["exemption_project", "exemption_effect", "exemption_kinds", "exemption_reason"] as const;

type Effect = keyof typeof DEFINITION_EFFECT_LABEL;

const effectOf = (exemption: DefinitionExemption): Effect => (exemption.allows ? "allows" : "disallows");

const effectText = (exemption: DefinitionExemption) => {
  const effect = DEFINITION_EFFECT_LABEL[effectOf(exemption)];
  return !exemption.allows && exemption.inherit ? `${effect}, takes a parent project's` : effect;
};

/**
 * @param exemptions Every exemption of the draft.
 * @param settings The kinds of policy, for their names.
 * @param rowMenu The row's actions; empty for a row the person may not change.
 */
export function DefinitionExemptionList({
  exemptions, settings, rowMenu,
}: {
  exemptions: DefinitionExemption[];
  settings: DefinitionSetting[];
  rowMenu: (exemption: DefinitionExemption) => ActionMenuItem[];
}) {
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [search, setSearch] = useUrlText("exemption_search");
  const [effect, setEffect] = useUrlChoice("exemption_allows", Object.keys(DEFINITION_EFFECT_LABEL) as Effect[]);
  const [kind, setKind] = useUrlChoice("exemption_kind", settings.map((setting) => setting.kind));

  if (exemptions.length === 0) return <p className="text-muted">No project is exempt: the settings above apply to every project.</p>;

  const labels = new Map(settings.map((setting) => [setting.kind, setting.label]));
  const kindsText = (row: DefinitionExemption) => capitalised(row.kinds.map((key) => labels.get(key) ?? key).join(", "));
  const values: Record<string, (row: DefinitionExemption) => SortValue> = {
    exemption_project: (row) => row.project_name,
    exemption_effect: effectText,
    exemption_kinds: kindsText,
    exemption_reason: (row) => row.reason,
  };
  const columns: DirectoryColumn<DefinitionExemption>[] = [
    {
      key: "exemption_project", label: "Project", sortable: true, minWidth: "10rem",
      render: (row) => (
        <CellText lines={2}>
          {row.include_children ? `${row.project_name} and nested projects` : row.project_name} <span className="text-muted">{row.project_code}</span>
        </CellText>
      ),
    },
    { key: "exemption_effect", label: "Defining their own", sortable: true, render: (row) => <CellText lines={2}>{effectText(row)}</CellText> },
    { key: "exemption_kinds", label: "Kinds", sortable: true, render: (row) => <CellText lines={3}>{kindsText(row)}</CellText> },
    { key: "exemption_reason", label: "Reason", sortable: true, render: (row) => <CellText lines={2}>{row.reason}</CellText> },
    {
      key: "actions", label: <span className="sr-only">Actions</span>, width: "3rem",
      render: (row) => {
        const items = rowMenu(row);
        return items.length > 0 ? <ActionMenu triggerLabel={`Actions for the exemption of ${row.project_name}`} items={items} /> : null;
      },
    },
  ];

  return (
    <FilteredRows
      sectionKey="traceability.definitionExemptions" rows={exemptions} noun="exemptions" search={search} onSearch={setSearch}
      searchPlaceholder="Search by project, code or reason" searchText={(row) => [row.project_name, row.project_code, row.reason]}
      choices={[
        {
          key: "effect", label: "Defining their own", help: GOVERNANCE_HELP.definitionExemptionEffect, allLabel: "Any", value: effect,
          onChange: setEffect, options: labelOptions(DEFINITION_EFFECT_LABEL), of: effectOf,
        },
        {
          key: "kind", label: "Kind", allLabel: "All kinds", value: kind, onChange: setKind,
          options: settings.map((setting) => ({ value: setting.kind, label: capitalised(setting.label) })), of: (row) => row.kinds,
        },
      ]}
    >
      {(matching) => (
        <CappedList
          items={sortRows(matching, sort, values)} noun="exemptions" modalTitle="Exempt projects"
          renderList={(items) => (
            <DirectoryTable
              ariaLabel="Exempt projects" columns={columns} rows={items} rowKey={(row) => `${row.project_id}-${row.allows}`}
              sort={sort} onSort={(key) => setSort((current) => cycleSort(current, key as (typeof SORT_KEYS)[number]))} emptyState={null}
            />
          )}
        />
      )}
    </FilteredRows>
  );
}
