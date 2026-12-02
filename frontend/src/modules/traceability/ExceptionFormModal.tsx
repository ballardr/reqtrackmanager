/**
 * Module: modules/traceability/ExceptionFormModal
 *
 * The dialogs that request a traceability exception and change one. Both use `ExceptionFields`.
 *
 * Responsibilities:
 * - Request: for a record given by the page it opened from, or one chosen here (record type, then record), against a
 *   rule that applies to it; then apply the chosen tags, components and references.
 * - Edit: send only the fields the person changed.
 *
 * Design decisions:
 * - The rules offered are the ones that apply to the record, met or not, each with how the record stands against it, so an
 *   exception can be raised before the link is removed.
 * - There is no quick-link field: an exception takes no links, and names its record and rule itself.
 *
 * Dependencies: `exceptionApi`, `statusApi`, `ruleApi`, `TagField`, `useCommitTags`.
 */
import { useState } from "react";

import { api } from "../../api/client";
import type { OrgUser, Project } from "../../api/types";
import { principalRef, userPrincipal } from "../../api/types";
import { FormActions } from "../../components/FormActions";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { InlineMessage } from "../../components/InlineMessage";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { Spinner } from "../../components/Spinner";
import { TagField } from "../../components/TagField";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useCommitTags } from "../../hooks/useCommitTags";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useCreatedToast } from "../../hooks/useCreatedToast";
import { useRecordCode } from "../../hooks/useRecordCode";
import { exceptionApi, type ExceptionValues } from "./exceptionApi";
import { ExceptionFields, type ExceptionPeople } from "./ExceptionFields";
import { EXCEPTION_HELP } from "./help";
import { RECORD_STATUS_LABEL, TRACEABILITY_STATE_LABEL, type EffectiveRule, type RecordStatus, type RecordStatusSummary } from "./ruleTypes";
import { ruleApi, statusApi } from "./traceabilityApi";
import type { ExceptionDetail } from "./types";

/** The project's organisation and its people, for the pickers. */
function useExceptionPeople(projectId: string): ExceptionPeople | null {
  const [people, setPeople] = useState<ExceptionPeople | null>(null);
  useLoadOnChange(async () => {
    try {
      const project = await api.get<Project>(`/api/v1/projects/${projectId}`);
      const organizationId = project.organization_id;
      const orgUsers = await api.get<OrgUser[]>(`/api/v1/orgs/${organizationId}/users`).catch(() => [] as OrgUser[]);
      setPeople({ organizationId, projectId, orgUsers });
    } catch {
      setPeople({ organizationId: "", projectId, orgUsers: [] });
    }
  }, [projectId]);
  return people;
}

const STATUS_ORDER = ["incomplete", "inherited", "excepted", "complete", "not_applicable"];

/** The record type and record choice of a request raised from the exception list. */
function RecordChoice({
  projectId, artefactType, recordId, onChange,
}: { projectId: string; artefactType: string; recordId: string; onChange: (artefactType: string, recordId: string) => void }) {
  const [rules, setRules] = useState<EffectiveRule[] | null>(null);
  const [records, setRecords] = useState<{ type: string; rows: RecordStatusSummary[] } | null>(null);
  const recordCode = useRecordCode();
  useLoadOnChange(async () => {
    setRules((await ruleApi.list(projectId).catch(() => ({ rules: [] as EffectiveRule[] }))).rules);
  }, [projectId]);
  useLoadOnChange(async () => {
    if (!artefactType) return;
    const found = await statusApi.type(projectId, artefactType).catch(() => null);
    const rows = (found?.records ?? []).filter((row) => row.applicable > 0);
    rows.sort((a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status) || a.code.localeCompare(b.code));
    setRecords({ type: artefactType, rows });
  }, [projectId, artefactType]);

  const types = [...new Map((rules ?? []).filter((r) => r.enabled && !r.hidden).map((r) => [r.source_type, r.source_type_label])).entries()];
  const rows = records && records.type === artefactType ? records.rows : null;
  return (
    <>
      <LabeledSelect
        required label="Record type" help={EXCEPTION_HELP.recordType} value={artefactType}
        options={types.map(([value, label]) => ({ value, label }))} onChange={(next) => onChange(next, "")}
      />
      <LabeledSelect
        required label="Record" help={EXCEPTION_HELP.recordChoice} value={recordId} disabled={!rows}
        options={(rows ?? []).map((row) => ({
          value: row.record_id, label: `${recordCode.code(row.code)} ${row.title} (${RECORD_STATUS_LABEL[row.status]})`.trim(),
        }))}
        onChange={(next) => onChange(artefactType, next)}
      />
    </>
  );
}

const BLANK = { title: "", reason: "", approver: null, expires_on: null, review_date: null };

/**
 * @param projectId The project.
 * @param record The record to except, when the dialog opens from its page; omit to choose one here.
 * @param ruleId A rule to start with.
 * @param onCreated Called with the new exception.
 * @param onClose Closes the dialog.
 */
export function ExceptionRequestModal({
  projectId, record, ruleId, onCreated, onClose,
}: {
  projectId: string;
  record?: { artefactType: string; artefactId: string };
  ruleId?: string;
  onCreated: (exception: ExceptionDetail) => void;
  onClose: () => void;
}) {
  const { user } = useAuth();
  const showCreated = useCreatedToast(projectId, "traceability_exception");
  const people = useExceptionPeople(projectId);
  const commitTags = useCommitTags(projectId, "traceability_exception");
  const [artefactType, setArtefactType] = useState(record?.artefactType ?? "");
  const [artefactId, setArtefactId] = useState(record?.artefactId ?? "");
  const [rule, setRule] = useState(ruleId ?? "");
  const [status, setStatus] = useState<RecordStatus | null>(null);
  const [values, setValues] = useState<ExceptionValues>(() => ({ ...BLANK, requester: userPrincipal(user?.id) }));
  const [tags, setTags] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useLoadOnChange(async () => {
    setStatus(null);
    if (!artefactType || !artefactId) return;
    try {
      setStatus(await statusApi.record(projectId, artefactType, artefactId));
    } catch (err) {
      setError(toErrorMessage(err, "The rules of this record could not be loaded."));
    }
  }, [projectId, artefactType, artefactId]);

  const applying = status?.record_id === artefactId ? status.rules : null;
  const ready = !!artefactId && !!applying?.some((r) => r.rule_id === rule) && values.reason.trim() !== "" && !busy;

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const created = await exceptionApi.create(projectId, {
        ...values, title: values.title.trim() || null, artefact_type: artefactType, artefact_id: artefactId, rule_id: rule,
      });
      await commitTags(created.id, tags);
      showCreated("Exception", created, "requested");
      onCreated(created);
    } catch (err) {
      setError(toErrorMessage(err, "The exception could not be requested."));
      setBusy(false);
    }
  }

  return (
    <Modal title="Request an exception" onClose={onClose} size="lg">
      <div className="stack">
        {!people ? <Spinner /> : (
          <FormGrid minColumn="18rem">
            {!record && (
              <RecordChoice
                projectId={projectId} artefactType={artefactType} recordId={artefactId}
                onChange={(type, id) => { setArtefactType(type); setArtefactId(id); setRule(""); }}
              />
            )}
            <FormGridFull>
              <LabeledSelect
                required label="Rule" help={EXCEPTION_HELP.ruleChoice} value={rule} disabled={!applying} onChange={setRule}
                options={(applying ?? []).map((r) => ({ value: r.rule_id, label: `${r.name} (${TRACEABILITY_STATE_LABEL[r.state]})` }))}
              />
            </FormGridFull>
            {applying && applying.length === 0 && (
              <FormGridFull>
                <InlineMessage tone="warning">No rule applies to this record, so there is nothing to except it from.</InlineMessage>
              </FormGridFull>
            )}
            <ExceptionFields values={values} onChange={setValues} people={people} />
            <FormGridFull>
              <TagField projectId={projectId} artefactType="traceability_exception" value={tags} onChange={setTags} />
            </FormGridFull>
          </FormGrid>
        )}
        <FormActions error={error} onCancel={onClose} onSave={() => void save()} saveLabel="Request" saveDisabled={!ready} cancelDisabled={busy} />
      </div>
    </Modal>
  );
}

/** The editable fields of a stored exception. */
function valuesOf(exception: ExceptionDetail): ExceptionValues {
  return {
    title: exception.title, reason: exception.reason, requester: principalRef(exception.requester),
    approver: principalRef(exception.approver), expires_on: exception.expires_on, review_date: exception.review_date,
  };
}

/**
 * @param projectId The project.
 * @param exception The exception being changed.
 * @param onSaved Called with the saved exception.
 * @param onClose Closes the dialog.
 */
export function ExceptionEditModal({
  projectId, exception, onSaved, onClose,
}: { projectId: string; exception: ExceptionDetail; onSaved: (exception: ExceptionDetail) => void; onClose: () => void }) {
  const { showToast } = useToast();
  const recordCode = useRecordCode();
  const people = useExceptionPeople(projectId);
  const [original] = useState(() => valuesOf(exception));
  const [values, setValues] = useState(original);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const locked = exception.status === "approved";

  async function save() {
    setBusy(true);
    setError(null);
    // Only what changed is sent, so a locked or unchanged field is never refused or rewritten.
    const changes = Object.fromEntries(
      (Object.keys(values) as (keyof ExceptionValues)[])
        .filter((key) => JSON.stringify(values[key]) !== JSON.stringify(original[key]))
        .map((key) => [key, values[key]]),
    ) as Partial<ExceptionValues>;
    try {
      const saved = Object.keys(changes).length > 0 ? await exceptionApi.update(projectId, exception.id, changes) : exception;
      showToast("Exception saved.");
      onSaved(saved);
    } catch (err) {
      setError(toErrorMessage(err, "The exception could not be saved."));
      setBusy(false);
    }
  }

  return (
    <Modal title={`Edit ${recordCode.code(exception.unique_code)}`} onClose={onClose} size="lg">
      <div className="stack">
        {!people ? <Spinner /> : (
          <FormGrid minColumn="18rem">
            {locked && (
              <FormGridFull>
                <InlineMessage tone="warning">An approved exception is locked: only the nominated approver and the review date can change.</InlineMessage>
              </FormGridFull>
            )}
            <ExceptionFields
              values={values} onChange={setValues} people={people} locked={locked}
              saved={{ requester: exception.requester, approver: exception.approver }}
            />
          </FormGrid>
        )}
        <FormActions
          error={error} onCancel={onClose} onSave={() => void save()}
          saveDisabled={busy || values.reason.trim() === ""} cancelDisabled={busy}
        />
      </div>
    </Modal>
  );
}
