/**
 * Module: components/HandleRegenerateModal
 *
 * The administrator's before-and-after list for regenerating handles with the organisation's saved rule. It lists only
 * the people whose handle would change; a handle set manually is left unchecked until chosen. Applying regenerates
 * the checked people (a released handle is never given to anyone else), reports how many changed and closes.
 *
 * `api` is injectable for stories.
 */
import { useState } from "react";

import { handlesApi, type HandlesApi } from "../api/handles";
import type { HandlePreviewRow } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useTableSort } from "../hooks/useTableSort";
import type { SortValue } from "../utils/sortRows";
import { Badge } from "./Badge";
import { CellText } from "./CellText";
import { DEFAULT_LIST_CAP } from "./CappedList";
import { DirectoryTable, type DirectoryColumn } from "./DirectoryTable";
import { FilteredRows } from "./FilteredRows";
import { FormActions } from "./FormActions";
import { Modal } from "./Modal";
import { Spinner } from "./Spinner";

const EMPTY_ROWS: HandlePreviewRow[] = [];

/** Sortable value of each column of the list. */
const REGENERATE_SORT_VALUES: Record<string, (row: HandlePreviewRow) => SortValue> = {
  person: (r) => r.display_name,
  current: (r) => r.current ?? "",
  proposed: (r) => r.proposed,
};

/**
 * @param organizationId The organisation whose handles are regenerated.
 * @param api The calls (the live ones by default).
 * @param onClose Closes the dialog.
 * @param onDone Called after handles changed, so the list behind the dialog reloads.
 */
export function HandleRegenerateModal({
  organizationId, api = handlesApi, onClose, onDone,
}: { organizationId: string; api?: HandlesApi; onClose: () => void; onDone?: () => void }) {
  const strings = useStrings();
  const text = strings.handles;
  const { showToast } = useToast();
  const [rows, setRows] = useState<HandlePreviewRow[] | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState("");
  const table = useTableSort(rows ?? EMPTY_ROWS, REGENERATE_SORT_VALUES);

  useLoadOnChange(async () => {
    try {
      const everyone = await api.memberIds(organizationId);
      const plan = await api.previewRegeneration(organizationId, everyone);
      setRows(plan);
      setSelected(new Set(plan.filter((r) => !r.manual && r.user_id).map((r) => r.user_id as string)));
    } catch (err) {
      setError(toErrorMessage(err, text.loadFailed));
      setRows([]);
    }
  }, [api, organizationId]);

  async function apply() {
    if (busy || selected.size === 0) return;
    setBusy(true);
    setError(null);
    try {
      const changed = await api.regenerate(organizationId, [...selected]);
      showToast(text.regenerated(changed));
      onDone?.();
      onClose();
    } catch (err) {
      setError(toErrorMessage(err, text.regenerateFailed));
      setBusy(false);
    }
  }

  const columns: DirectoryColumn<HandlePreviewRow>[] = [
    { key: "person", label: text.previewPerson, sortable: true, render: (r) => <CellText lines={2}>{r.display_name}</CellText> },
    { key: "current", label: text.previewCurrent, sortable: true, render: (r) => <CellText lines={2}>{r.current ? `@${r.current}` : ""}</CellText> },
    {
      key: "proposed", label: text.previewNew, sortable: true,
      render: (r) => (
        <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap" }}>
          <CellText lines={2}>{`@${r.proposed}`}</CellText>
          {r.manual && <span style={{ flex: "none" }}><Badge tone="muted">{text.regenerateTyped}</Badge></span>}
        </span>
      ),
    },
  ];

  return (
    <Modal title={text.regenerateTitle} onClose={onClose} size="lg">
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void apply(); }}>
        <FormActions
          error={error} onCancel={onClose} onSave={() => void apply()} saveLabel={text.regenerateApply}
          saveDisabled={busy || selected.size === 0}
        />
        {rows === null ? (
          <Spinner />
        ) : (
          <>
            <p className="text-muted">{text.regenerateIntro}</p>
            <FilteredRows
              sectionKey="handles.regenerate" rows={table.rows} noun="people" search={search} onSearch={setSearch} searchAbove={DEFAULT_LIST_CAP}
              searchPlaceholder={text.regenerateSearch} searchText={(r) => [r.display_name, r.current ?? "", r.proposed]}
            >
              {(matching) => (
                <DirectoryTable
                  ariaLabel={text.regenerateTable} columns={columns} rows={matching} sort={table.sort} onSort={table.onSort} rowKey={(r) => r.user_id ?? r.proposed}
                  emptyState={text.regenerateNothing}
                  selection={{
                    selected, onChange: setSelected, label: (r) => text.regenerateSelect(r.display_name), allLabel: text.regenerateSelectAll,
                  }}
                />
              )}
            </FilteredRows>
          </>
        )}
      </form>
    </Modal>
  );
}
