/**
 * Module: modules/traceability/RulesTable
 *
 * The one list of traceability rules, as a table or as a diagram, drawn for a project's rules in effect and for a governance profile's rules: each
 * rule with its record type, level, what it requires and its state, a row menu for what the person may do and, for a
 * project, where the rule comes from and where it is enforced.
 *
 * Responsibilities:
 * - Order the rows from a header click, search and filter them (all in the address) and offer the column chooser.
 * - Switch between the table and the diagram of the same rules, under the same search and filters; the choice is the
 *   person's own.
 * - Show a rule's problems and whether it is switched off or hidden.
 *
 * Design decisions: the caller supplies the row menu, so the table owns no dialog and no right.
 *
 * Dependencies: `RulesDiagram`, `ViewSwitch`, `DirectoryTable`, `FilteredRows`, `HeadingToolbar`, `ActionMenu`, `ruleTree.describeNode`.
 */
import { List, Workflow } from "lucide-react";
import type { ReactNode } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { HeadingToolbar } from "../../components/headingActions";
import { ViewSwitch } from "../../components/ViewSwitch";
import { cycleSort } from "../../components/sortState";
import { useUiPreference } from "../../hooks/useUiPreference";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useUrlChoice, useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { labelOptions } from "../../utils/labelOptions";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { valueOptions } from "../../utils/valueOptions";
import { RULE_HELP } from "./help";
import { enforcementText, stateText, type RuleRow } from "./ruleFacts";
import { RulesDiagram } from "./RulesDiagram";
import { describeNode } from "./ruleTree";
import {
  RULE_LEVEL_LABEL,
  RULE_LEVEL_TONE,
  sourceText,
  type EditorOptions,
  type Rule,
} from "./ruleTypes";

const SORT_KEYS = ["name", "record_type", "level", "requires", "source", "enforcement", "state"] as const;

const recordTypeText = (rule: RuleRow) => (rule.source_subtype ? `${rule.source_type_label} (${rule.source_subtype})` : rule.source_type_label);

/**
 * @param rules The rules, in the order the API returned them.
 * @param options What a rule's parts are named from; `null` where they cannot be read, which leaves out the requirement column.
 * @param project Whether the rules are a project's rules in effect: adds the source and enforcement columns.
 * @param rowMenu The row's menu items, empty for a row with none.
 * @param onOpen Opens the rule chosen on the diagram.
 * @param actions The controls ahead of the column chooser in the heading row: the New rule button and the menu.
 * @param ariaLabel The table's accessible name.
 * @param emptyText The empty state.
 */
export function RulesTable({
  rules, options, project = false, rowMenu, onOpen, actions, ariaLabel, emptyText,
}: {
  rules: RuleRow[];
  options: EditorOptions | null;
  project?: boolean;
  rowMenu: (rule: RuleRow) => ActionMenuItem[];
  onOpen: (rule: Rule) => void;
  actions?: ReactNode;
  ariaLabel: string;
  emptyText: string;
}) {
  const [view, setView] = useUiPreference<string>("view_mode:traceability_rules", "list");
  const asDiagram = view === "diagram" && options !== null;
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [search, setSearch] = useUrlText("rule_search");
  const [recordType, setRecordType] = useUrlText("rule_type");
  const [level, setLevel] = useUrlChoice("rule_level", Object.keys(RULE_LEVEL_LABEL) as Rule["level"][]);
  const [state, setState] = useUrlText("rule_state");
  const requires = (rule: RuleRow) => (options ? describeNode(rule.requires, options, rule.source_type) : "");
  const values: Record<string, (rule: RuleRow) => SortValue> = {
    name: (rule) => rule.name,
    record_type: recordTypeText,
    level: (rule) => RULE_LEVEL_LABEL[rule.level],
    requires,
    source: (rule) => (rule.source ? sourceText(rule.source, rule.source_name ?? null) : null),
    enforcement: (rule) => enforcementText(rule) || null,
    state: stateText,
  };
  const hasMenu = rules.some((rule) => rowMenu(rule).length > 0);

  const columns: DirectoryColumn<RuleRow>[] = [
    { key: "name", label: "Rule", sortable: true, minWidth: "10rem", render: (rule) => <CellText lines={2}>{rule.name}</CellText> },
    {
      key: "record_type", label: "Record type", sortable: true, optional: true,
      render: (rule) => <CellText lines={2} style={{ minWidth: "7rem" }}>{recordTypeText(rule)}</CellText>,
    },
    {
      key: "level", label: "Level", sortable: true,
      render: (rule) => <Badge tone={RULE_LEVEL_TONE[rule.level]}>{RULE_LEVEL_LABEL[rule.level]}</Badge>,
    },
    ...(options
      ? [{ key: "requires", label: "Requires", sortable: true, optional: true, render: (rule: RuleRow) => <CellText lines={3}>{requires(rule)}</CellText> }]
      : []),
    ...(project
      ? [
          {
            key: "source", label: "Source", sortable: true, optional: true,
            render: (rule: RuleRow) => <CellText lines={2}>{rule.source ? sourceText(rule.source, rule.source_name ?? null) : ""}</CellText>,
          },
          {
            key: "enforcement", label: "Enforced at", sortable: true, optional: true,
            render: (rule: RuleRow) => <CellText lines={3}>{enforcementText(rule) || "—"}</CellText>,
          },
        ]
      : []),
    {
      key: "state", label: "State", sortable: true,
      render: (rule) => (
        <span className="stack" style={{ gap: "var(--space-1)" }}>
          <span className="row" style={{ gap: "var(--space-1)" }}>
            <Badge tone={rule.problems.length > 0 || rule.in_effect === false ? "warning" : rule.enabled && !rule.hidden ? "accent" : "muted"}>{stateText(rule)}</Badge>
            {rule.enforced && <Badge tone="info">Enforced profile</Badge>}
          </span>
          {rule.problems.length > 0 && <CellText lines={3} className="text-muted">{rule.problems.join(" ")}</CellText>}
        </span>
      ),
    },
    ...(hasMenu
      ? [{
          key: "actions", label: <span className="sr-only">Actions</span>,
          render: (rule: RuleRow) => {
            const items = rowMenu(rule);
            return items.length > 0 ? <ActionMenu triggerLabel={`Actions for ${rule.name}`} items={items} /> : null;
          },
        }]
      : []),
  ];
  const shown = useOptionalColumns(project ? "traceability_project_rules" : "traceability_profile_rules", columns, { empty: rules.length === 0 });

  return (
    <div className="stack">
      <HeadingToolbar>
        {actions}
        {!asDiagram && shown.chooser}
        {options && rules.length > 0 && (
          <ViewSwitch
            label="Rules view" active={asDiagram ? "diagram" : "list"} onChange={setView}
            options={[{ key: "list", label: "List", icon: List }, { key: "diagram", label: "Diagram", icon: Workflow }]}
          />
        )}
      </HeadingToolbar>
      <FilteredRows
        sectionKey={project ? "traceability.projectRules" : "traceability.profileRules"} rows={rules} noun="rules"
        search={search} onSearch={setSearch} searchPlaceholder="Search by rule or requirement"
        searchText={(rule) => [rule.name, requires(rule)]}
        choices={[
          {
            key: "type", label: "Record type", allLabel: "All record types", value: recordType, onChange: setRecordType,
            options: valueOptions(rules.map((rule) => rule.source_type_label)), of: (rule) => rule.source_type_label,
          },
          {
            key: "level", label: "Level", help: RULE_HELP.level, allLabel: "All levels", value: level, onChange: setLevel,
            options: labelOptions(RULE_LEVEL_LABEL), of: (rule) => rule.level,
          },
          {
            key: "state", label: "State", allLabel: "All states", value: state, onChange: setState,
            options: valueOptions(rules.map(stateText)), of: stateText,
          },
        ]}
      >
        {(matching) => asDiagram ? (
          <RulesDiagram rules={matching} options={options} ariaLabel={`${ariaLabel} diagram`} onOpen={onOpen} emptyText={emptyText} />
        ) : (
          <DirectoryTable
            ariaLabel={ariaLabel} columns={shown.columns} rows={sortRows(matching, sort, values)} rowKey={(rule) => rule.id}
            sort={sort} onSort={(key) => setSort(cycleSort(sort, key as (typeof SORT_KEYS)[number]))}
            emptyState={<p className="text-muted">{emptyText}</p>}
          />
        )}
      </FilteredRows>
    </div>
  );
}
