/**
 * Module: modules/traceability/RulesTable
 *
 * The one table of traceability rules, drawn for a project's rules in effect and for a governance profile's rules: each
 * rule with its record type, level, what it requires and its state, a row menu for what the person may do and, for a
 * project, where the rule comes from and where it is enforced.
 *
 * Responsibilities:
 * - Order the rows from a header click, search and filter them (all in the address) and offer the column chooser.
 * - Show a rule's problems and whether it is switched off or hidden.
 *
 * Design decisions: the caller supplies the row menu, so the table owns no dialog and no right.
 *
 * Dependencies: `DirectoryTable`, `FilteredRows`, `HeadingToolbar`, `ActionMenu`, `ruleTree.describeNode`.
 */
import { labelOptions } from "../../utils/labelOptions";
import type { ReactNode } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { HeadingToolbar } from "../../components/headingActions";
import { cycleSort } from "../../components/sortState";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useUrlChoice, useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { valueOptions } from "../../utils/valueOptions";
import { RULE_HELP } from "./help";
import { describeNode } from "./ruleTree";
import {
  ENFORCEMENT_POINT_LABEL,
  NOT_ENFORCED_LABEL,
  RULE_LEVEL_LABEL,
  RULE_LEVEL_TONE,
  sourceText,
  type EditorOptions,
  type EffectiveRule,
  type Rule,
} from "./ruleTypes";

type Row = Rule & Partial<EffectiveRule>;

const SORT_KEYS = ["name", "record_type", "level", "requires", "source", "enforcement", "state"] as const;

/** Where a Required rule refuses something, or why it does not; empty for a lower level. */
function enforcementText(rule: Row): string {
  if (rule.level !== "required") return "";
  if (rule.enforced_at && rule.enforced_at.length > 0) return rule.enforced_at.map((point) => ENFORCEMENT_POINT_LABEL[point]).join(", ");
  return rule.not_enforced_reason ? `Not enforced: ${NOT_ENFORCED_LABEL[rule.not_enforced_reason]}` : "";
}

function stateText(rule: Row): string {
  if (rule.in_effect === false) return "Not in effect";
  if (rule.hidden) return "Hidden";
  if (rule.problems.length > 0) return "Not evaluated";
  return rule.enabled ? "On" : "Off";
}

const recordTypeText = (rule: Row) => (rule.source_subtype ? `${rule.source_type_label} (${rule.source_subtype})` : rule.source_type_label);

/**
 * @param rules The rules, in the order the API returned them.
 * @param options What a rule's parts are named from; `null` where they cannot be read, which leaves out the requirement column.
 * @param project Whether the rules are a project's rules in effect: adds the source and enforcement columns.
 * @param rowMenu The row's menu items, empty for a row with none.
 * @param actions The controls ahead of the column chooser in the heading row: the New rule button and the menu.
 * @param ariaLabel The table's accessible name.
 * @param emptyText The empty state.
 */
export function RulesTable({
  rules, options, project = false, rowMenu, actions, ariaLabel, emptyText,
}: {
  rules: Row[];
  options: EditorOptions | null;
  project?: boolean;
  rowMenu: (rule: Row) => ActionMenuItem[];
  actions?: ReactNode;
  ariaLabel: string;
  emptyText: string;
}) {
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [search, setSearch] = useUrlText("rule_search");
  const [recordType, setRecordType] = useUrlText("rule_type");
  const [level, setLevel] = useUrlChoice("rule_level", Object.keys(RULE_LEVEL_LABEL) as Rule["level"][]);
  const [state, setState] = useUrlText("rule_state");
  const requires = (rule: Row) => (options ? describeNode(rule.requires, options, rule.source_type) : "");
  const values: Record<string, (rule: Row) => SortValue> = {
    name: (rule) => rule.name,
    record_type: recordTypeText,
    level: (rule) => RULE_LEVEL_LABEL[rule.level],
    requires,
    source: (rule) => (rule.source ? sourceText(rule.source, rule.source_name ?? null) : null),
    enforcement: (rule) => enforcementText(rule) || null,
    state: stateText,
  };
  const hasMenu = rules.some((rule) => rowMenu(rule).length > 0);

  const columns: DirectoryColumn<Row>[] = [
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
      ? [{ key: "requires", label: "Requires", sortable: true, optional: true, render: (rule: Row) => <CellText lines={3}>{requires(rule)}</CellText> }]
      : []),
    ...(project
      ? [
          {
            key: "source", label: "Source", sortable: true, optional: true,
            render: (rule: Row) => <CellText lines={2}>{rule.source ? sourceText(rule.source, rule.source_name ?? null) : ""}</CellText>,
          },
          {
            key: "enforcement", label: "Enforced at", sortable: true, optional: true,
            render: (rule: Row) => <CellText lines={3}>{enforcementText(rule) || "—"}</CellText>,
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
          render: (rule: Row) => {
            const items = rowMenu(rule);
            return items.length > 0 ? <ActionMenu triggerLabel={`Actions for ${rule.name}`} items={items} /> : null;
          },
        }]
      : []),
  ];
  const shown = useOptionalColumns(project ? "traceability_project_rules" : "traceability_profile_rules", columns, { empty: rules.length === 0 });

  return (
    <div className="stack">
      <HeadingToolbar>{actions}{shown.chooser}</HeadingToolbar>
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
        {(matching) => (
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
