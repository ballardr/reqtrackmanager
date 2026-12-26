/**
 * Module: components/StalePolicySection
 *
 * The "Inactive records" settings group of the Lifecycle settings of an organisation, a project and a governance profile:
 * the thresholds after which a draft or a record under review with no activity is reminded about and, optionally, abandoned
 * automatically, drawn as one table of rows per record type and, for an organisation or project, the thresholds in force
 * with the source of each.
 *
 * Responsibilities:
 * - Load the tier's thresholds through the injected `StalePolicyApi` and show them in a `PolicyTable`.
 * - Add, edit and remove a row through `StalePolicyModal` and a confirmation, with a toast for each outcome.
 * - Show the thresholds in force and the pill that names where each comes from (`showInForce`).
 * - Show a person who may not change the tier a table with no row menu and no Add control (`readOnly`).
 *
 * Design decisions: the same section serves every tier through one API shape, so a tier cannot drift from another. The
 * response of each call replaces the state, so the table always shows what the server stored.
 */
import { Plus } from "lucide-react";
import { useCallback, useState } from "react";

import type { StaleEffective, StalePolicy, StalePolicyApi, StaleRow, StaleRowInput } from "../api/stalePolicy";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { Badge } from "./Badge";
import { CellText } from "./CellText";
import { ConfirmDialog } from "./ConfirmDialog";
import { HeadedSection } from "./HeadedSection";
import { LoadFailed } from "./LoadFailed";
import { ALL_TYPES, PolicyTable, type PolicyColumn } from "./PolicyTable";
import { Spinner } from "./Spinner";
import { StalePolicyModal } from "./StalePolicyModal";

/** A stored row with its record type's name, the shape `PolicyTable` takes. */
interface Row extends StaleRow {
  label: string;
}

/**
 * @param api The tier's calls.
 * @param readOnly True for a person who may not change the tier: no Add control and no row menu.
 * @param showInForce Also lists the thresholds in force for each record type with the source of each.
 * @param level The heading level: 4 where the section sits inside another headed group.
 */
export function StalePolicySection({
  api, readOnly = false, showInForce = true, level = 3,
}: { api: StalePolicyApi; readOnly?: boolean; showInForce?: boolean; level?: 3 | 4 }) {
  const strings = useStrings();
  const copy = strings.stalePolicy;
  const { showToast } = useToast();
  const [policy, setPolicy] = useState<StalePolicy | null>(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<StaleRow | "new" | null>(null);
  const [removing, setRemoving] = useState<Row | null>(null);

  const load = useCallback(async () => {
    setFailed(false);
    try {
      setPolicy(await api.get());
    } catch {
      setFailed(true);
    }
  }, [api]);
  useLoadOnChange(load, [api]);

  if (failed && !policy) return <LoadFailed message={copy.loadFailed} onRetry={() => void load()} />;
  if (!policy) return <Spinner />;

  const labelOf = (artefactType: string) => policy.types.find((t) => t.artefact_type === artefactType)?.label ?? artefactType;
  const rows: Row[] = policy.rows.map((row) => ({ ...row, label: labelOf(row.artefact_type) }));
  const reasonName = (id: string | null) => policy.reasons.find((r) => r.id === id)?.name ?? copy.reasonDefault;
  const free = policy.types.some((t) => !policy.rows.some((r) => r.artefact_type === t.artefact_type));

  async function save(values: StaleRowInput) {
    setPolicy(await api.set(values));
    showToast(copy.saved);
    setEditing(null);
  }

  async function remove(row: Row) {
    setRemoving(null);
    try {
      setPolicy(await api.remove(row.artefact_type));
      showToast(copy.removed);
    } catch (err) {
      showToast(toErrorMessage(err, copy.removeFailed), "error");
    }
  }

  const columns: PolicyColumn<Row>[] = [
    {
      key: "remind", label: copy.remindAfter, sortValue: (row) => row.remind_after_days ?? 0, width: "10rem",
      render: (row) => row.remind_after_days ?? "",
    },
    {
      key: "abandon", label: copy.abandonAfter, sortValue: (row) => row.abandon_after_days ?? Number.MAX_SAFE_INTEGER,
      render: (row) => row.abandon_after_days === null ? <span className="text-muted">{copy.reminderOnly}</span> : (
        <div className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
          <span>{row.abandon_after_days}</span>
          {row.abandon_reason_id && <CellText lines={2} className="text-muted">{reasonName(row.abandon_reason_id)}</CellText>}
        </div>
      ),
    },
    {
      key: "comment", label: copy.postComment, sortValue: (row) => (row.post_comment ? 1 : 0),
      render: (row) => (row.post_comment ? copy.commentYes : copy.commentNo),
    },
  ];

  return (
    <HeadedSection
      title={copy.heading} help={copy.sectionHelp} level={level}
      actions={!readOnly && free ? (
        <button type="button" className="btn btn-primary btn--fit" aria-label={copy.add} onClick={() => setEditing("new")}>
          <Plus /> <CellText>{copy.add}</CellText>
        </button>
      ) : undefined}
    >
      {/* policy-table-exempt: the rows are the thresholds a person added */}
      <PolicyTable
        ariaLabel={copy.tableLabel} rows={rows} columns={columns}
        emptyText={showInForce ? copy.emptyRows : copy.emptyProfile}
        rowMenu={readOnly ? undefined : (row) => [
          { label: copy.edit, onSelect: () => setEditing(row) },
          { label: copy.remove, onSelect: () => setRemoving(row), tone: "danger" },
        ]}
        rowMenuLabel={(row) => copy.rowActions(row.label)}
      />
      {showInForce && <InForce effective={policy.effective} />}
      {editing && (
        <StalePolicyModal
          types={policy.types} reasons={policy.reasons} row={editing === "new" ? null : editing}
          taken={policy.rows.map((r) => r.artefact_type)} onSave={save} onClose={() => setEditing(null)}
        />
      )}
      {removing && (
        <ConfirmDialog
          title={copy.remove} confirmLabel={copy.remove} message={copy.removeConfirm(removing.label)}
          onCancel={() => setRemoving(null)} onConfirm={() => void remove(removing)}
        />
      )}
    </HeadedSection>
  );
}

/** @param effective The thresholds in force per record type. @returns The group of those that apply, with each source. */
function InForce({ effective }: { effective: StaleEffective[] }) {
  const strings = useStrings();
  const copy = strings.stalePolicy;
  const applying = effective.filter(
    (row) => row.remind_after_days !== null && (row.artefact_type === ALL_TYPES || row.specific),
  );
  const sourceName = (source: string | null, names: string[]) =>
    source === "profile" ? copy.sourceProfile(names) : source === "project" ? copy.sourceProject : copy.sourceOrganization;
  const rows = applying.map((row) => ({ ...row, label: row.label }));
  const columns: PolicyColumn<(typeof rows)[number]>[] = [
    { key: "remind", label: copy.remindAfter, sortValue: (row) => row.remind_after_days ?? 0, width: "10rem", render: (row) => row.remind_after_days ?? "" },
    {
      key: "abandon", label: copy.abandonAfter, sortValue: (row) => row.abandon_after_days ?? Number.MAX_SAFE_INTEGER,
      render: (row) => row.abandon_after_days ?? <span className="text-muted">{copy.reminderOnly}</span>,
    },
    {
      key: "source", label: copy.source, sortValue: (row) => sourceName(row.remind_source, row.profile_names),
      render: (row) => <Badge tone="accent">{sourceName(row.remind_source, row.profile_names)}</Badge>,
    },
  ];
  return (
    <HeadedSection title={copy.inForceHeading} level={4}>
      {/* policy-table-exempt: the rows are limited above to the general row and the types with thresholds */}
      <PolicyTable ariaLabel={copy.inForceLabel} rows={rows} columns={columns} emptyText={copy.inForceEmpty} />
    </HeadedSection>
  );
}
