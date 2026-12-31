/**
 * Module: modules/traceability/DefinitionKindTable
 *
 * Which kinds of policy projects define for themselves, as a policy table (docs/ux-style-guide.md, "Pattern: policy
 * table"): the All kinds row first, then only the kinds with a setting of their own.
 *
 * Responsibilities: draw and edit the settings, add a kind's own row and remove it, and lock what the person does not manage.
 *
 * Design decisions:
 * - An added kind starts with the values of the All kinds row and is a setting from the start, stored on Save even while it
 *   equals that row, so it needs no "Not saved" mark: the kind keeps its value when the All kinds row changes.
 * - A removed kind takes the All kinds row's values at once, so the draft always shows what Save will put in force.
 * - The All kinds row decides kinds of both permission halves, so it is locked for a person who holds only one.
 *
 * Dependencies: `DirectoryTable`, `AddRecordType`, `HeadingToolbar`.
 */
import { ActionMenu } from "../../components/ActionMenu";
import { AddRecordType } from "../../components/AddRecordType";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { CheckboxField } from "../../components/FormFields";
import { HeadingToolbar } from "../../components/headingActions";
import { cycleSort } from "../../components/sortState";
import { useUrlSort } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { capitalised, type DefinitionControl, type DefinitionSetting } from "./definitionApi";
import { GOVERNANCE_HELP } from "./help";

const SORT_KEYS = ["kind", "allowed", "inherit"] as const;

/** The key of the All kinds row, which no kind has. */
const ALL_KINDS = "*";

type KindRow = Omit<DefinitionSetting, "own">;

/**
 * @param control The draft.
 * @param onChange Called with the changed draft.
 */
export function DefinitionKindTable({ control, onChange }: { control: DefinitionControl; onChange: (next: DefinitionControl) => void }) {
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const { general, settings } = control;

  const change = (kind: string, values: Partial<DefinitionSetting>) =>
    onChange({ ...control, settings: settings.map((setting) => (setting.kind === kind ? { ...setting, ...values } : setting)) });
  /** Changes the All kinds row, and with it every kind that has no row of its own. */
  const changeGeneral = (values: { allowed?: boolean; inherit?: boolean }) => {
    const next = { ...general, ...values };
    onChange({
      ...control, general: next,
      settings: settings.map((setting) => (setting.own ? setting : { ...setting, allowed: next.allowed, inherit: next.inherit && setting.inheritable })),
    });
  };
  const set = (row: KindRow, values: { allowed?: boolean; inherit?: boolean }) =>
    (row.kind === ALL_KINDS ? changeGeneral(values) : change(row.kind, values));

  const values: Record<string, (row: KindRow) => SortValue> = {
    kind: (row) => row.label,
    allowed: (row) => (row.allowed ? "Yes" : "No"),
    inherit: (row) => (row.inherit ? "Yes" : "No"),
  };
  const columns: DirectoryColumn<KindRow>[] = [
    {
      key: "kind", label: "Kind of policy", help: GOVERNANCE_HELP.definitionGeneralRow, sortable: true, minWidth: "10rem",
      render: (row) => <CellText lines={2}>{capitalised(row.label)}</CellText>,
    },
    {
      key: "allowed", label: "Projects define their own", sortable: true,
      render: (row) => (
        <CheckboxField
          helpNotNeeded label="Allowed" ariaLabel={`Allow projects to define their own ${row.label}`} checked={row.allowed}
          disabled={!row.can_change} onChange={(allowed) => set(row, { allowed, inherit: false })}
        />
      ),
    },
    {
      key: "inherit", label: "When not allowed", sortable: true,
      render: (row) => (row.allowed || !row.inheritable ? <span className="text-muted">—</span> : (
        <CheckboxField
          helpNotNeeded label="Takes a parent project's" ariaLabel={`Let projects take a parent project's ${row.label}`}
          checked={row.inherit} disabled={!row.can_change} onChange={(inherit) => set(row, { inherit })}
        />
      )),
    },
    {
      key: "actions", label: <span className="sr-only">Actions</span>, width: "3rem",
      render: (row) => (row.kind === ALL_KINDS || !row.can_change ? null : (
        <ActionMenu
          triggerLabel={`Actions for ${row.label}`}
          items={[{
            label: "Remove kind row", danger: true,
            onSelect: () => change(row.kind, { own: false, allowed: general.allowed, inherit: general.inherit && row.inheritable }),
          }]}
        />
      )),
    },
  ];

  const rows: KindRow[] = [
    { kind: ALL_KINDS, label: "all kinds", inheritable: true, ...general },
    ...sortRows(settings.filter((setting) => setting.own), sort, values),
  ];
  return (
    <>
      <HeadingToolbar>
        {/* policy-table-exempt: an added kind is a setting from the start, so no row is unsaved apart from the draft */}
        <AddRecordType
          options={settings.filter((setting) => !setting.own && setting.can_change).map((setting) => ({ value: setting.kind, label: capitalised(setting.label) }))}
          onAdd={(kind) => change(kind, { own: true })}
          copy={{ add: "Add kind", field: "Kind of policy", help: GOVERNANCE_HELP.definitionAddKind }}
        />
      </HeadingToolbar>
      {/* filter-not-needed: one row per kind of policy, a fixed set */}
      <DirectoryTable
        ariaLabel="Kinds of project policy" columns={columns} rows={rows} rowKey={(row) => row.kind} sort={sort}
        onSort={(key) => setSort((current) => cycleSort(current, key as (typeof SORT_KEYS)[number]))} emptyState={null}
      />
    </>
  );
}
