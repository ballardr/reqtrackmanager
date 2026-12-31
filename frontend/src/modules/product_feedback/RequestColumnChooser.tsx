/**
 * Module: modules/product_feedback/RequestColumnChooser
 *
 * The Columns control of the request lists (project list and organisation inbox): the shared `ColumnChooser` over the
 * optional columns (status, demand and Pain Points on the project tier, owner, created, last updated and one score
 * column per scoring model), bound to the choice `useRequestListFilters` keeps per person. Code and title are always on.
 * The project list also offers the columns modules add to every record list (`useContributedColumns`).
 */
import type { ScoringScheme } from "../../api/scoring";
import { ColumnChooser, type ChooserColumn } from "../../components/ColumnChooser";
import { modelShortName } from "./requestLevels";
import { scoreColumnId, type RequestListFilters } from "./requestListState";

/**
 * @param filters The list state, which holds the column choice.
 * @param scheme The scoring scheme in effect (the names of the score columns).
 * @param empty Whether the list holds no request at all, which leaves nothing to choose a column for.
 * @param contributed The columns modules add to the list, chosen beside the list's own.
 */
export function RequestColumnChooser({
  filters, scheme, empty, contributed,
}: {
  filters: RequestListFilters;
  scheme: ScoringScheme | null;
  empty: boolean;
  contributed?: {
    all: ChooserColumn[];
    visible: string[];
    toggle: (id: string, shown: boolean) => void;
    reset: () => void;
    isDefault: boolean;
  };
}) {
  if (empty) return null;
  const modelLabel = (id: string) => {
    const model = scheme?.models.find((m) => scoreColumnId(m.key) === id);
    return model ? `Score (${modelShortName(model.label)})` : id;
  };
  const names: Record<string, string> = { status: "Status", demand: "Demand", pain_points: "Pain Points", owner: "Owner", created: "Created", updated: "Last updated" };
  return (
    <ColumnChooser
      columns={[
        ...filters.columnIds.map((id) => ({ id, label: names[id] ?? modelLabel(id) })),
        ...(contributed?.all ?? []).map(({ id, label }) => ({ id, label })),
      ]}
      visible={[...filters.columns.visible, ...(contributed?.visible ?? [])]}
      onToggle={(id, shown) => (filters.columnIds.includes(id) ? filters.columns.toggle(id, shown) : contributed?.toggle(id, shown))}
      onReset={() => { filters.columns.reset(); contributed?.reset(); }}
      isDefault={filters.columns.isDefault && (contributed?.isDefault ?? true)} alwaysOn="Code and title"
    />
  );
}
