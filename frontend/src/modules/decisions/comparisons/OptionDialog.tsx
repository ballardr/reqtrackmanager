/**
 * Module: modules/decisions/comparisons/OptionDialog
 *
 * One option of a comparison: its name and its optional details (supplier, reference, address, record, description, files).
 *
 * Responsibilities: create an option with its details, edit one, or show one to a reader who may not edit.
 *
 * Design decisions:
 * - Only the name is needed, and not even that for an option that stands for a record, whose code and title are then its name.
 * - Files are attached to an option that exists, so a new option offers none; they are stored as they are added, like the
 *   attachments of a record.
 *
 * External dependencies: `Modal`, `FileAttachmentList`, `PartReferences`, `partsApi`.
 */
import { useState } from "react";

import type { FileAsset } from "../../../api/types";
import { FieldCaption } from "../../../components/FieldHelp";
import { FileAttachmentList } from "../../../components/FileAttachmentList";
import { FormActions } from "../../../components/FormActions";
import { TextAreaField, TextField } from "../../../components/FormFields";
import { FormGrid, FormGridFull } from "../../../components/FormGrid";
import { MarkdownView } from "../../../components/MarkdownView";
import { Modal } from "../../../components/Modal";
import { RecordField, RecordFieldGroup } from "../../../components/RecordDetailParts";
import { toErrorMessage, useToast } from "../../../context/ToastContext";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { COMPARISONS_HELP } from "./help";
import type { AssessmentScale } from "../../../utils/assessment";
import { resultLine } from "./matrixModel";
import { PartReferenceList, ReferencesField } from "./PartReferences";
import { chosenFrom } from "./partText";
import type { ComparisonOption, OptionValues } from "./partTypes";
import { listOptionFiles, removeOptionFile, uploadOptionFile } from "./partsApi";
import { useShownNames } from "./useShownNames";
import { useStoredField } from "./useStoredField";

const SAFE_ADDRESS = /^https?:\/\//i;

/**
 * @param projectId / comparisonId The comparison.
 * @param option The option shown or edited; null for a new one.
 * @param scale The comparison's lowest and highest score, which its total is on.
 * @param editable Whether the person may change it.
 * @param filesShown Whether the option's files are read and shown; false for an option of a version, whose page lists the files.
 * @param error The message of the last refused save.
 * @param onSave Receives the values; `record` is left out while it was not changed.
 * @param onFilesChanged Called after a file was added or removed.
 * @param onClose Closes the dialog.
 */
export function OptionDialog({ projectId, comparisonId, option, scale, editable, filesShown = true, error, onSave, onFilesChanged, onClose }: {
  projectId: string;
  comparisonId: string;
  option: ComparisonOption | null;
  scale: AssessmentScale;
  editable: boolean;
  filesShown?: boolean;
  error?: string | null;
  onSave: (values: Omit<OptionValues, "record"> & Partial<Pick<OptionValues, "record">>) => void;
  onFilesChanged?: () => void;
  onClose: () => void;
}) {
  const { showToast } = useToast();
  const names = useShownNames();
  const [label, setLabel] = useStoredField(option?.label ?? "");
  const [description, setDescription] = useStoredField(option?.description ?? "");
  const [supplier, setSupplier] = useStoredField(option?.supplier ?? "");
  const [reference, setReference] = useStoredField(option?.external_reference ?? "");
  const [url, setUrl] = useStoredField(option?.url ?? "");
  const [records, setRecords] = useStoredField(chosenFrom(option?.record ? [option.record] : []));
  const [recordChanged, setRecordChanged] = useState(false);
  const [files, setFiles] = useState<FileAsset[]>([]);

  useLoadOnChange(async () => {
    if (!option || !filesShown) return;
    try {
      setFiles(await listOptionFiles(projectId, comparisonId, option.id));
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load the files of this option."), "error");
    }
  }, [projectId, comparisonId, option?.id]);

  const attachments = option && filesShown && (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <FieldCaption label="Files" help={COMPARISONS_HELP.optionFiles} />
      <FileAttachmentList
        files={files} disabled={!editable}
        onUpload={async (file) => {
          const added = await uploadOptionFile(projectId, comparisonId, option.id, file);
          setFiles((now) => [...now, added]);
          onFilesChanged?.();
        }}
        onRemove={async (fileId) => {
          await removeOptionFile(projectId, comparisonId, option.id, fileId);
          setFiles((now) => now.filter((file) => file.id !== fileId));
          onFilesChanged?.();
        }}
      />
    </div>
  );

  if (!editable && option) {
    return (
      <Modal title={option.label} onClose={onClose} size="lg">
        <div className="stack">
          <span>{resultLine(option.result ?? undefined, scale)}</span>
          {option.description && <MarkdownView math text={option.description} />}
          <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
            {option.supplier && <RecordField label="Supplier" value={option.supplier} />}
            {option.external_reference && <RecordField label="Reference" value={option.external_reference} />}
            {option.url && (
              <RecordFieldGroup label="Web address" help={COMPARISONS_HELP.optionUrl}>
                {SAFE_ADDRESS.test(option.url)
                  ? <a href={option.url} target="_blank" rel="noreferrer" style={{ overflowWrap: "anywhere" }}>{option.url}</a>
                  : <span>{option.url}</span>}
              </RecordFieldGroup>
            )}
            {option.record_rating && <RecordField label="Rating of the record" value={option.record_rating} />}
          </div>
          {option.record && (
            <RecordFieldGroup label="Record" help={COMPARISONS_HELP.optionRecord}>
              <PartReferenceList references={option.record.is_readable ? [option.record] : []} hidden={option.record.is_readable ? 0 : 1} projectId={projectId} />
            </RecordFieldGroup>
          )}
          {attachments}
        </div>
      </Modal>
    );
  }

  return (
    <Modal title={option ? `Edit ${option.label}` : "New option"} onClose={onClose} size="lg">
      <div className="stack">
        <FormGrid minColumn="14rem">
          <FormGridFull>
            <TextField
              required={records.length === 0} help={COMPARISONS_HELP.optionName} label="Name" value={label} onChange={setLabel}
              inputProps={{ maxLength: 500 }}
            />
          </FormGridFull>
          <TextField help={COMPARISONS_HELP.optionSupplier} label="Supplier" value={supplier} onChange={setSupplier} inputProps={{ maxLength: 200 }} />
          <TextField help={COMPARISONS_HELP.optionReference} label="Reference" value={reference} onChange={setReference} inputProps={{ maxLength: 200 }} />
          <FormGridFull>
            <TextField help={COMPARISONS_HELP.optionUrl} label="Web address" value={url} onChange={setUrl} inputProps={{ type: "url", maxLength: 900 }} />
          </FormGridFull>
          <FormGridFull>
            <ReferencesField
              label="Record" help={COMPARISONS_HELP.optionRecord} multiple={false} projectId={projectId} comparisonId={comparisonId}
              records={records} hidden={option?.record && !option.record.is_readable && !recordChanged ? 1 : 0}
              onChange={(next) => { setRecords(next); setRecordChanged(true); }}
            />
          </FormGridFull>
          <FormGridFull>
            <TextAreaField markdown="math" help={COMPARISONS_HELP.optionDescription} label="Description" value={description} onChange={setDescription} />
          </FormGridFull>
        </FormGrid>
        {attachments}
        <FormActions
          error={error} onCancel={onClose} saveDisabled={label.trim() === "" && records.length === 0}
          onSave={() => onSave({
            label: names.store(label.trim()) || null, description: description || null, supplier: supplier || null, external_reference: reference || null,
            url: url.trim() || null,
            ...(recordChanged || !option ? { record: records[0] ? { type: records[0].type, id: records[0].id } : null } : {}),
          })}
        />
      </div>
    </Modal>
  );
}
