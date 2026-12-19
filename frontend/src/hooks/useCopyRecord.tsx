/**
 * Module: hooks/useCopyRecord
 *
 * The **Copy** row of a record's actions menu (docs/ux-style-guide.md, "Pattern: record header and object actions"): it
 * makes a new draft record that starts as a copy of the page's record, through the generic record table route that every
 * copyable type shares (`recordTablesApi.copyRow`), so no record type needs copy code of its own.
 *
 * Responsibilities:
 * - Ask the server whether the type can be copied and whether the caller may create it (`can_copy`), so the row is
 *   absent, never unavailable, for a type or a person that cannot copy.
 * - Run the copy and report it: a toast names the copy by its code with an **Open** action, and a failure shows the
 *   server's message.
 *
 * Design decisions: Copy needs no confirmation (it adds a record and changes none); the person stays on the page they
 * copied from and opens the copy from the toast. A type whose copy can be pointed at another record (a change request's
 * requirement) opens a dialog for the target first. A copy of a record the organisation owns links through the
 * organisation's page for the type and shows no code, since the server answers the bare code.
 *
 * Dependencies: `api/recordTables`, `ToastContext`, `useRecordCode`, `modules/artefactPaths`.
 */
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { recordOwner, recordTablesApi, type RecordTablesApi } from "../api/recordTables";
import type { ActionMenuItem } from "../components/ActionMenu";
import { RecordCopyModal } from "../components/RecordCopyModal";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { t } from "../i18n/strings";
import { getArtefactPath, getOrgArtefactPath } from "../modules/artefactPaths";
import { useRecordCode } from "./useRecordCode";

const strings = t();

/** The record a page copies: its registered type, its code and the project or organisation that owns it. */
export interface CopyTarget {
  artefactType: string;
  code: string;
  projectId?: string;
  organizationId?: string;
}

/** The Copy row and the dialog it may open, which the header draws beside its other dialogs. */
export interface CopyAction {
  item: ActionMenuItem | null;
  dialog: ReactNode;
}

/**
 * @param target The page's record, or `undefined` for a page that offers no copy (no request is made then).
 * @param recordLabel The record's singular name, used in the confirmation and the failure message.
 * @param tables Injectable calls so stories stay off the network.
 * @returns The Copy menu row (`null` while the server has not said the caller may copy, or when it says they may not)
 *   and, for a type whose copy can be pointed at another record, the dialog the row opens.
 */
export function useCopyAction(
  target: CopyTarget | undefined, recordLabel: string, tables: RecordTablesApi = recordTablesApi,
): CopyAction {
  const { showToast } = useToast();
  const navigate = useNavigate();
  const { code: shownCode } = useRecordCode();
  const [allowed, setAllowed] = useState(false);
  const [targetColumn, setTargetColumn] = useState<{ key: string; label: string } | null>(null);
  const [open, setOpen] = useState(false);
  const { artefactType, code, projectId, organizationId } = target ?? { artefactType: "", code: "" };
  const owner = useMemo(
    () => (artefactType && code && (projectId || organizationId) ? recordOwner({ projectId, organizationId }) : null),
    [artefactType, code, projectId, organizationId],
  );

  useEffect(() => {
    if (!owner) return undefined;
    let active = true;
    tables.columns(owner, artefactType)
      .then((columns) => {
        if (!active) return;
        setAllowed(columns.can_copy);
        setTargetColumn(columns.copy_target);
      })
      .catch(() => active && setAllowed(false));
    return () => {
      active = false;
    };
  }, [owner, artefactType, tables]);

  const copy = useCallback(async (overrides?: Record<string, string>): Promise<boolean> => {
    if (!owner) return false;
    try {
      const made = overrides ? await tables.copyRow(owner, artefactType, code, { overrides }) : await tables.copyRow(owner, artefactType, code);
      const path = projectId ? getArtefactPath(artefactType, projectId, made.id) : getOrgArtefactPath(artefactType, organizationId ?? "", made.id);
      const shown = projectId ? shownCode(made.code) : "";
      showToast(
        strings.createdToast.text(recordLabel, shown, strings.recordCopy.copied), "success",
        path ? { action: { label: strings.createdToast.open(shown), onClick: () => navigate(path) } } : undefined,
      );
      return true;
    } catch (err) {
      showToast(toErrorMessage(err, strings.recordCopy.failed(recordLabel)), "error");
      return false;
    }
  }, [owner, tables, artefactType, code, projectId, organizationId, recordLabel, shownCode, showToast, navigate]);

  if (!allowed) return { item: null, dialog: null };
  return {
    item: { key: "copy", label: strings.recordCopy.label, onSelect: () => (targetColumn ? setOpen(true) : void copy()) },
    dialog: open && targetColumn ? (
      <RecordCopyModal
        recordLabel={recordLabel} targetLabel={targetColumn.label} onClose={() => setOpen(false)}
        onCopy={(value) => copy(value ? { [targetColumn.key]: value } : undefined)}
      />
    ) : null,
  };
}
