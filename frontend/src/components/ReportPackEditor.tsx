/**
 * Module: components/ReportPackEditor
 *
 * The editor of one report pack: its reports, its variables, its saved sets and its version history. One component
 * for an organisation's and a project's packs over `ReportPackApi`.
 *
 * - Loads a pack and edits its definition as structured parts (`ReportPackEntriesEditor`,
 *   `ReportPackVariablesEditor`) held as one draft; Save sends the whole definition with the version the author
 *   started from, so a concurrent save is reported (409) instead of overwritten, and the server's positioned
 *   problems are listed. Client-only draft ids are dropped on save. Save is held back while a JSON box is invalid,
 *   nothing has changed or a newer version is stored.
 * - Keeps unsaved changes as a browser draft (`useEditorDraft`) and puts them back when the pack is opened again; a draft
 *   made against an older version is restored with `EditorConflictNotice`. Cmd or Ctrl+S opens the note popover of Save
 *   new version. There is no Auto-save: every save is a new version with a note, so saving by itself would fill the
 *   history.
 * - Shows a pack shared from elsewhere read-only (with "make a copy"), while its saved sets can still be overridden
 *   for this project (`ReportPackSetsPanel`). Saved sets belong to the pack, not a version, so a new version leaves
 *   them untouched.
 *
 * The server is the only validator of a definition, so the client holds no rules beyond what the pickers offer.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { LAYOUT_ORIGIN_LABEL, reportLayoutApi, type ReportFieldCatalogue } from "../api/reportLayouts";
import {
  packProblems,
  reportPackPath,
  type ReportPackApi,
  type ReportPackDefinition,
  type ReportPackDetail,
  type ReportPackVersionSummary,
} from "../api/reportPacks";
import { reportDuplicateApi, type DuplicateResult, type ReportDuplicateApi } from "../api/reportDuplicate";
import { reportsApi } from "../api/reports";
import { conflictVersion } from "../api/reportLayouts";
import { useAuth } from "../context/AuthContext";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useEditorDraft } from "../hooks/useEditorDraft";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { readEditorDraft, removeEditorDraft } from "../utils/editorDrafts";
import { saveStatusLine } from "../utils/editorStatus";
import { canonicalJson, newUid, type LayoutChoice } from "../utils/reportPackDraft";
import { Badge } from "./Badge";
import { ConfirmDialog } from "./ConfirmDialog";
import { EditorConflictNotice } from "./EditorConflictNotice";
import { FileNameField } from "./FileNameField";
import { RecordHeader } from "./RecordHeader";
import { ReportDuplicateDialog } from "./ReportDuplicateDialog";
import { ReportPackEntriesEditor, type DraftEntry, type ReportChoice } from "./ReportPackEntriesEditor";
import { ReportPackFormModal } from "./ReportPackFormModal";
import { ReportPackSetsPanel } from "./ReportPackSetsPanel";
import { ReportPackVariablesEditor, type DraftVariable } from "./ReportPackVariablesEditor";
import { SaveVersionButton } from "./SaveVersionButton";
import { Spinner } from "./Spinner";
import { Tabs, tabPanelProps, type TabDef } from "./Tabs";

type Tab = "reports" | "variables" | "sets" | "history";
type Dialog = "details" | "delete" | "discard" | "leave" | "duplicate";

/** What the browser keeps of an unsaved pack. */
interface PackDraft {
  entries: DraftEntry[];
  variables: DraftVariable[];
  fileName: string;
}

/** @returns Whether `value` has the shape of a kept pack draft. */
function isPackDraft(value: unknown): value is PackDraft {
  const draft = value as Partial<PackDraft> | null;
  return typeof draft === "object" && draft !== null && Array.isArray(draft.entries) && Array.isArray(draft.variables) && typeof draft.fileName === "string";
}

/** The definition a draft stands for (client ids dropped, empty parts left out). */
function definitionOf(entries: DraftEntry[], variables: DraftVariable[], fileName: string): ReportPackDefinition {
  const out: ReportPackDefinition = { schema_version: 1, entries: entries.map((d) => d.entry) };
  if (variables.length > 0) out.variables = variables.map((d) => d.variable);
  if (fileName) out.file_name = fileName;
  return out;
}

/** The comparable form of a definition (so key order never makes a pack look changed). */
function signature(definition: ReportPackDefinition): string {
  return canonicalJson({ ...definition, variables: definition.variables ?? [], file_name: definition.file_name ?? "" });
}

/**
 * @param api The calls bound to the scope the pack belongs to.
 * @param packId The pack.
 * @param backTo Where Back leads (Report setup of Project Admin, Reports of Org Resources).
 */
export function ReportPackEditor({
  api, packId, backTo, duplicateApi: duplicateApiProp,
}: { api: ReportPackApi; packId: string; backTo: string; duplicateApi?: ReportDuplicateApi }) {
  const strings = useStrings();
  const text = strings.reportPacks;
  const userId = useAuth().user?.id ?? "";
  const { showToast } = useToast();
  const navigate = useNavigate();
  const duplicateApi = useMemo(() => duplicateApiProp ?? reportDuplicateApi(api.scope), [duplicateApiProp, api.scope]);
  const [detail, setDetail] = useState<ReportPackDetail | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [entries, setEntries] = useState<DraftEntry[]>([]);
  const [variables, setVariables] = useState<DraftVariable[]>([]);
  const [fileName, setFileName] = useState("");
  const [tab, setTab] = useState<Tab>("reports");
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [saving, setSaving] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  const [invalid, setInvalid] = useState<Set<string>>(new Set());
  const [layouts, setLayouts] = useState<LayoutChoice[]>([]);
  const [reports, setReports] = useState<ReportChoice[]>([]);
  const [catalogue, setCatalogue] = useState<ReportFieldCatalogue | null>(null);
  const [versions, setVersions] = useState<ReportPackVersionSummary[] | null>(null);
  const draftKey = `report-pack.${api.scope.kind}.${api.scope.id}.${packId}`;
  const inProject = api.scope.kind === "project";

  /** Reads the pack; `restore` puts back the browser draft of unsaved changes, if there is one. */
  const load = useCallback(async (restore: boolean) => {
    try {
      const loaded = await api.get(packId);
      const definition = loaded.current.definition;
      const draft = restore && loaded.editable ? readEditorDraft(userId, draftKey, isPackDraft) : null;
      setDetail(loaded);
      setEntries(draft?.value.entries ?? definition.entries.map((entry) => ({ uid: newUid(), entry })));
      setVariables(draft?.value.variables ?? (definition.variables ?? []).map((variable) => ({ uid: newUid(), variable })));
      setFileName(draft?.value.fileName ?? definition.file_name ?? "");
      setConflict(draft !== null && draft.baseVersion !== loaded.current_version);
      setProblems([]);
      setInvalid(new Set());
      setLoadFailed(null);
      setVersions(null);
    } catch (err) {
      setLoadFailed(toErrorMessage(err, strings.common.error));
    }
  }, [api, packId, userId, draftKey, strings.common.error]);

  const loadTools = useCallback(async () => {
    const layoutCalls = reportLayoutApi(api.scope);
    const catalogueLoad = api.scope.kind === "project" ? reportsApi.projectCatalogue(api.scope.id) : reportsApi.orgCatalogue(api.scope.id);
    const [layoutList, entriesList, fields] = await Promise.allSettled([layoutCalls.list(), catalogueLoad, layoutCalls.fields()]);
    if (layoutList.status === "fulfilled") {
      setLayouts(layoutList.value.filter((l) => !l.hidden).map((l) => ({ name: l.name, family: l.family })));
    }
    if (entriesList.status === "fulfilled") {
      setReports(entriesList.value.filter((e) => e.module_key !== "custom_reports").map((e) => ({
        module_key: e.module_key, report: e.key, title: `${e.module_name}: ${e.title}`,
      })));
    }
    if (fields.status === "fulfilled") setCatalogue(fields.value);
  }, [api.scope]);

  useLoadOnChange(() => load(true), [api.scope.kind, api.scope.id, packId]);
  useLoadOnChange(loadTools, [api.scope.kind, api.scope.id]);

  const definition = useMemo(() => definitionOf(entries, variables, fileName), [entries, variables, fileName]);
  const dirty = detail !== null && signature(definition) !== signature(detail.current.definition);

  const draftValue = useMemo<PackDraft>(() => ({ entries, variables, fileName }), [entries, variables, fileName]);
  const { draftKept } = useEditorDraft({
    draftKey: detail?.editable ? draftKey : null, value: draftValue, baseVersion: detail?.current_version ?? 0,
    signature: signature(definition), dirty,
  });
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const canSave = dirty && invalid.size === 0 && !conflict && !saving && detail?.editable === true;

  useEffect(() => {
    if (tab !== "history" || versions !== null) return;
    api.versions(packId).then(setVersions, () => setVersions([]));
  }, [tab, versions, api, packId]);

  if (loadFailed && !detail) return <p className="text-muted" role="alert">{loadFailed}</p>;
  if (!detail) return <Spinner />;

  const editable = detail.editable;
  const originLabel = LAYOUT_ORIGIN_LABEL[detail.origin];

  /** Saves the definition on screen as a new version with `note`; resolves to whether a version was stored. */
  async function save(note: string): Promise<boolean> {
    if (!detail) return false;
    setSaving(true);
    setProblems([]);
    try {
      const result = await api.save(packId, { definition, base_version: detail.current_version, comment: note });
      showToast(result.current_version === detail.current_version ? text.noChanges : text.saved(result.current_version));
      setDetail(result);
      setVersions(null);
      setSavedAt(new Date());
      return true;
    } catch (err) {
      const newer = conflictVersion(err);
      const found = packProblems(err);
      if (newer !== null) setConflict(true);
      else if (found.length > 0) setProblems(found.map((p) => text.problem(p.path, p.message)));
      else showToast(toErrorMessage(err, text.saveFailed), "error");
      return false;
    } finally {
      setSaving(false);
    }
  }

  /** Leaves for the list; asks first only when the browser could not keep the unsaved changes. */
  function leave() {
    if (dirty && !draftKept) setDialog("leave");
    else navigate(backTo);
  }

  /** Drops the unsaved changes and the browser draft and shows the stored pack. */
  function reload() {
    removeEditorDraft(userId, draftKey);
    void load(false);
  }

  /** Reads the pack's own details after an edit of its name or description, keeping unsaved changes. */
  async function refreshDetails() {
    try {
      setDetail(await api.get(packId));
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  /** Opens the copy the server made, in its editor at the tier it landed in. */
  function openDuplicate(done: DuplicateResult) {
    setDialog(null);
    if (!done.new_id) return;
    const landed = done.target === "organization" && api.scope.kind === "project" ? { kind: "organization" as const, id: done.organization_id } : api.scope;
    navigate(reportPackPath(landed, done.new_id));
  }

  function setValidity(key: string, valid: boolean) {
    setInvalid((current) => {
      const next = new Set(current);
      if (valid) next.delete(key);
      else next.add(key);
      return next.size === current.size && [...next].every((k) => current.has(k)) ? current : next;
    });
  }

  const tabs: TabDef<Tab>[] = [
    { key: "reports", label: text.reportsTab },
    { key: "variables", label: text.variablesTab },
    { key: "sets", label: text.setsTab },
    { key: "history", label: text.historyTab },
  ];

  return (
    <div className="stack">
      <RecordHeader
        recordLabel={text.recordLabel}
        title={detail.name}
        subtitle={detail.description || undefined}
        badges={
          <>
            {detail.origin !== "project" && inProject && <Badge>{originLabel}</Badge>}
            {dirty && <Badge tone="warning">{text.unsaved}</Badge>}
          </>
        }
        version={detail.current_version}
        back={{ onClick: leave, label: text.backToList }}
        onEdit={editable ? () => setDialog("details") : undefined}
        actions={[
          { key: "copy", label: text.makeCopy, onSelect: () => setDialog("duplicate") },
          editable && { key: "delete", label: text.delete, danger: true, onSelect: () => setDialog("delete") },
        ]}
      />

      <Tabs idPrefix="report-pack" tabs={tabs} active={tab} onChange={setTab} />

      {!editable && tab !== "sets" && (
        <div className="card" role="note"><span className="text-muted">{text.readOnlyNotice(originLabel.toLowerCase())}</span></div>
      )}
      {conflict && <EditorConflictNotice record="report pack" onReload={reload} />}
      {problems.length > 0 && (
        <div className="card stack" role="alert">
          <strong>{text.problemsHeading}</strong>
          <ul style={{ margin: 0 }}>{problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}

      {tab === "reports" && (
        <div {...tabPanelProps("report-pack", "reports")} className="stack">
          <FileNameField
            label={strings.reportFileName.packLabel} value={fileName} onChange={setFileName} disabled={!editable} kind="pack" extension="zip"
            variables={variables.map((d) => d.variable.name)} help={strings.help.reportFileNamePack}
          />
          <ReportPackEntriesEditor
            entries={entries} onChange={setEntries} layouts={layouts} reports={reports} inProject={inProject}
            disabled={!editable} onValidity={setValidity}
          />
        </div>
      )}
      {tab === "variables" && (
        <div {...tabPanelProps("report-pack", "variables")}>
          <ReportPackVariablesEditor variables={variables} onChange={setVariables} catalogue={catalogue} disabled={!editable} />
        </div>
      )}
      {tab === "sets" && (
        <div {...tabPanelProps("report-pack", "sets")}>
          <ReportPackSetsPanel api={api} packId={packId} />
        </div>
      )}
      {tab === "history" && (
        <div {...tabPanelProps("report-pack", "history")}>
          {versions === null ? <Spinner /> : versions.length === 0 ? <p className="text-muted">{text.historyEmpty}</p> : (
            <table aria-label={text.historyTab}>
              <thead>
                <tr><th>{text.historyVersion}</th><th>{text.historyNote}</th><th>{text.historySaved}</th></tr>
              </thead>
              <tbody>
                {versions.map((v) => (
                  <tr key={v.version}>
                    <td>{v.version}</td>
                    <td>{v.comment}</td>
                    <td>{new Date(v.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {editable && (tab === "reports" || tab === "variables") && (
        <div className="row" style={{ alignItems: "flex-end", flexWrap: "wrap" }}>
          <SaveVersionButton disabled={!canSave} saving={saving} onSave={save} shortcut />
          {dirty && (
            <button type="button" className="btn" disabled={saving} onClick={() => setDialog("discard")}>{text.discard}</button>
          )}
          {invalid.size > 0 && <span className="text-muted">{text.needsInvalidFix}</span>}
          {dirty && !draftKept && (
            <span role="status" aria-label={text.saveStatus} style={{ color: "var(--color-danger)" }}>
              {saveStatusLine({ notSaved: null, saving, autosave: false, dirty, draftKept, savedAt }).status}
            </span>
          )}
        </div>
      )}

      {dialog === "details" && (
        <ReportPackFormModal
          api={api}
          pack={detail}
          onClose={() => setDialog(null)}
          onSaved={() => {
            showToast(text.detailsSaved);
            void refreshDetails();
          }}
        />
      )}
      {dialog === "delete" && (
        <ConfirmDialog
          title={text.deleteTitle(detail.name)}
          message={text.deleteMessage(detail.current_version)}
          confirmLabel={text.delete}
          requireTypedText={detail.name}
          onCancel={() => setDialog(null)}
          onConfirm={() => {
            setDialog(null);
            void api.remove(packId).then(
              () => { showToast(text.deleted); navigate(backTo); },
              (err) => showToast(toErrorMessage(err, strings.common.error), "error"),
            );
          }}
        />
      )}
      {dialog === "duplicate" && detail && (
        <ReportDuplicateDialog
          api={duplicateApi} source={{ kind: "pack", id: detail.id, name: detail.name }}
          note={dirty ? strings.reportDuplicate.unsavedNote : undefined} onClose={() => setDialog(null)} onDuplicated={openDuplicate}
        />
      )}
      {dialog === "discard" && (
        <ConfirmDialog
          title={text.discardTitle}
          message={text.discardMessage}
          confirmLabel={text.discard}
          onCancel={() => setDialog(null)}
          onConfirm={() => { setDialog(null); reload(); }}
        />
      )}
      {dialog === "leave" && (
        <ConfirmDialog
          title={text.leaveTitle}
          message={text.leaveMessage}
          confirmLabel={text.leaveConfirm}
          onCancel={() => setDialog(null)}
          onConfirm={() => { setDialog(null); navigate(backTo); }}
        />
      )}
    </div>
  );
}
