/**
 * Module: components/ProjectLinkTypesTable
 *
 * The link types a project uses but does not define: the organisation's and its parent projects', one line for each, with
 * the switch that offers the type in this project or not.
 *
 * Responsibilities: draw and sort the table, name where each type comes from and why one is not offered. The restrictions
 * are columns a person can add with the column chooser.
 *
 * Design decisions:
 * - The switch removes a type from the pickers of this project only; links that use it keep showing.
 * - A type whose name another type takes has no switch, because turning it on would not offer it: the row gives the reason.
 *   A type a parent project turned off keeps its switch, because a project may offer it again.
 *
 * Dependencies: `DirectoryTable`, `ToggleSwitch`, `useOptionalColumns`.
 */
import { LINK_FLOW_LABEL, LINK_NESTING_SCOPE_LABEL, type LinkTypeDefinition, type ProjectLinkType } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useOptionalColumns } from "../hooks/useOptionalColumns";
import { useSortState } from "../hooks/useTableSort";
import { sortRows, type SortValue } from "../utils/sortRows";
import { CellText } from "./CellText";
import { DirectoryTable, type DirectoryColumn } from "./DirectoryTable";
import { HeadingToolbar } from "./headingActions";
import { ToggleSwitch } from "./ToggleSwitch";

/**
 * @param items The types to draw.
 * @param empty Whether the project has no such type at all, whatever the search and filters.
 * @param narrowed Whether a search or filter is in use.
 * @param typeLabels The names of a restriction's record kinds, or `null` for any kind.
 * @param lockedReason Why no type can be changed here, or `null`.
 * @param onSetHidden Stops offering the type in this project (`true`) or offers it (`false`).
 */
export function ProjectLinkTypesTable({ items, empty, narrowed, typeLabels, lockedReason, onSetHidden }: {
  items: ProjectLinkType[];
  empty: boolean;
  narrowed: boolean;
  typeLabels: (types: string[] | null) => string | null;
  lockedReason: string | null;
  onSetHidden: (item: ProjectLinkType, hidden: boolean) => void;
}) {
  const text = useStrings().orgAdmin;
  const { sort, onSort, setSort } = useSortState();

  const sourceText = (item: ProjectLinkType) =>
    item.scope === "organization" ? text.linkTypeScopeOrganization
      : item.owner_project_name ? text.linkTypeInheritedFrom(item.owner_project_name) : text.linkTypeScopeInherited;
  /** A restriction's value: a type with an action of its own has none. */
  const restriction = (item: LinkTypeDefinition, value: string) => (item.dedicated_endpoint ? "—" : value);
  const from = (item: ProjectLinkType) => restriction(item, typeLabels(item.allowed_source_types) ?? text.anyArtefact);
  const to = (item: ProjectLinkType) => restriction(item, typeLabels(item.allowed_target_types) ?? text.anyArtefact);
  const nesting = (item: ProjectLinkType) => restriction(item, LINK_NESTING_SCOPE_LABEL[item.nesting_scope]);

  const values: Record<string, (item: ProjectLinkType) => SortValue> = {
    name: (item) => item.forward_name,
    reverse: (item) => item.reverse_name,
    source: sourceText,
    direction: (item) => LINK_FLOW_LABEL[item.flow],
    from, to, nesting,
    enabled: (item) => (item.shadowed_by_scope !== null ? 2 : item.hidden ? 1 : 0),
  };
  const columns: DirectoryColumn<ProjectLinkType>[] = [
    { key: "name", label: text.linkTypeName, sortable: true, minWidth: "10rem", render: (item) => <CellText lines={2}>{item.forward_name}</CellText> },
    { key: "reverse", label: text.reverseName, sortable: true, optional: true, render: (item) => <CellText lines={2}>{item.reverse_name}</CellText> },
    {
      key: "source", label: text.linkTypeSource, sortable: true, optional: true, help: text.linkTypeSourceHelp,
      render: (item) => <CellText lines={2}>{sourceText(item)}</CellText>,
    },
    { key: "direction", label: text.linkTypeDirection, sortable: true, optional: true, help: text.linkTypeFlowHint, render: (item) => <CellText lines={2}>{LINK_FLOW_LABEL[item.flow]}</CellText> },
    {
      key: "from", label: text.linkTypeCanLinkFrom, sortable: true, optional: true, defaultHidden: true, help: text.linkTypeCanLinkFromHelp,
      render: (item) => <CellText lines={2}>{from(item)}</CellText>,
    },
    {
      key: "to", label: text.linkTypeCanLinkTo, sortable: true, optional: true, defaultHidden: true, help: text.linkTypeCanLinkToHelp,
      render: (item) => <CellText lines={2}>{to(item)}</CellText>,
    },
    {
      key: "nesting", label: text.linkTypeNesting, sortable: true, optional: true, defaultHidden: true, help: text.linkTypeNestingHint,
      render: (item) => <CellText lines={2}>{nesting(item)}</CellText>,
    },
    {
      key: "enabled", label: text.linkTypeEnabled, sortable: true, help: text.linkTypeEnabledHelp,
      render: (item) => (item.shadowed_by_scope !== null
        ? <span className="text-muted"><CellText lines={2}>{text.linkTypeShadowed(item.shadowed_by_name ?? "")}</CellText></span>
        : (
          <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
            {/* acts-at-once: a property of one row of the list */}
            <ToggleSwitch
              checked={!item.hidden} label={text.linkTypeEnabledLabel(item.forward_name)} unavailableReason={lockedReason}
              onChange={(next) => onSetHidden(item, !next)}
            />
            {item.hidden && item.hidden_by_inherited && (
              <span className="text-muted" style={{ minWidth: 0 }}><CellText lines={2}>{text.linkTypeHiddenByParent}</CellText></span>
            )}
          </span>
        )),
    },
  ];
  const shown = useOptionalColumns("project_link_types", columns, { empty });

  return (
    <>
      <HeadingToolbar>{shown.chooser}</HeadingToolbar>
      {/* filter-not-needed: LinkTypesPanel draws one search and one set of filters over this table and the project's own types */}
      <DirectoryTable
        ariaLabel={text.projectLinkTypesAvailableHeading} columns={shown.columns} rows={sortRows(items, sort, values)} rowKey={(item) => item.id}
        sort={sort} onSort={onSort} stackedSort={{ onChange: setSort, defaultLabel: text.linkTypeOrder, defaultHelp: text.linkTypeOrderHelp }}
        emptyState={<p className="text-muted">{narrowed ? text.linkTypeNoMatch : text.projectLinkTypesNone}</p>}
      />
    </>
  );
}
