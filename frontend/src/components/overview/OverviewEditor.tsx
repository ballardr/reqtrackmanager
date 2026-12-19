/**
 * Module: components/overview/OverviewEditor
 *
 * Edits an overview layout on the page itself: the widgets are the grid the viewers see, with a handle, a corner and
 * buttons on each, and a sticky bar above it holds what is not a single widget's (add a widget, the overview's project
 * scope, restore the default, cancel, save). One component serves a project's overview, an organisation's dashboard page
 * (live figures, no project scope) and, with labelled blocks in place of data, the organisation's default project layout.
 *
 * Responsibilities: load the layout in force and the server's catalogue, keep a draft and save the whole layout in one
 * request; show the draft with live figures (a project); open a widget's settings in a side panel (the draft changes as the
 * settings do; "Done" closes it); restore the default (remove the project's or organisation's own layout) after a
 * confirmation, offered once the layout is the project's own, and ask before discarding changes.
 *
 * Design decisions: Save and Cancel are always on screen (the bar is sticky), as a form's actions sit in its header. With
 * Auto-save on (the person's one `editor-autosave` choice) the layout is stored once editing pauses and Done leaves; the
 * viewers then see each stored change, so the choice is shown beside the editing controls and can be turned off. Unsaved
 * changes are kept as a browser draft (`useEditorDraft` through `useEditorAutoSave`); the layout has no version, so a draft
 * restored against a layout that differs from the one it was made against is held back with `EditorConflictNotice`. A
 * widget the person hides stays in the grid, dimmed, so it can be shown again; it requests no data.
 *
 * Dependencies: `hooks/useEditorAutoSave`, `AutoSaveStatus`, `EditorConflictNotice`, `useSaveShortcut`.
 */
import { useCallback, useLayoutEffect, useMemo, useState } from "react";

import { api } from "../../api/client";
import { availableScopes, projectScopeApi, PROJECT_SCOPES } from "../../api/projectScope";
import type {
  OrgDashboardLayout, OverviewCatalogue, OverviewLayout, OverviewLayoutBody, OverviewScope, OverviewWidget,
} from "../../api/types";
import { useAuth } from "../../context/AuthContext";
import { useStrings } from "../../context/TerminologyContext";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useEditorAutoSave } from "../../hooks/useEditorAutoSave";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMutation } from "../../hooks/useMutation";
import { useOverviewMetrics } from "../../hooks/useOverviewMetrics";
import { useSaveShortcut } from "../../hooks/useSaveShortcut";
import { draftFingerprint, readEditorDraft, removeEditorDraft } from "../../utils/editorDrafts";
import { saveStatusLine } from "../../utils/editorStatus";
import { cleanedForSave, defaultWidget } from "../../utils/overviewWidgets";
import { AutoSaveStatus } from "../AutoSaveStatus";
import { ConfirmDialog } from "../ConfirmDialog";
import { EditorConflictNotice } from "../EditorConflictNotice";
import { FieldHelp } from "../FieldHelp";
import { FormActions } from "../FormActions";
import { SidePanel } from "../SidePanel";
import { Spinner } from "../Spinner";
import { titleOf } from "./overviewTitles";
import { OverviewWidgetGrid } from "./OverviewWidgetGrid";
import { OverviewWidgetSettings } from "./OverviewWidgetSettings";
import { InlineSelect } from "../LabeledSelect";

/** Where the editor reads and writes: one project's own layout, the organisation's default project layout, or one of
 * the organisation's dashboard pages. */
export type OverviewEditTarget =
  | { kind: "project"; projectId: string }
  | { kind: "organisation"; organizationId: string }
  | { kind: "dashboard"; organizationId: string; dashboardId: string };

/** The endpoints of a target: its layout (read, written, restored), the editor's catalogue and the figures. */
function endpoints(target: OverviewEditTarget) {
  if (target.kind === "dashboard") {
    const base = `/api/v1/orgs/${target.organizationId}`;
    const page = `${base}/dashboards/${target.dashboardId}`;
    return { layout: page, write: `${page}/layout`, catalogue: `${base}/dashboard-catalogue`, metrics: `${page}/metrics` };
  }
  const base = target.kind === "project" ? `/api/v1/projects/${target.projectId}` : `/api/v1/orgs/${target.organizationId}`;
  return {
    layout: `${base}/overview-layout`, write: `${base}/overview-layout`, catalogue: `${base}/overview-catalogue`,
    metrics: target.kind === "project" ? `${base}/overview-metrics` : undefined,
  };
}

/** The key of the browser draft of the layout a target edits. */
function draftKeyOf(target: OverviewEditTarget): string {
  if (target.kind === "dashboard") return `overview.dashboard.${target.dashboardId}`;
  return `overview.${target.kind}.${target.kind === "project" ? target.projectId : target.organizationId}`;
}

/** The comparable form of a layout body. */
const signatureOf = (body: OverviewLayoutBody): string => JSON.stringify({ scope: body.scope, widgets: body.widgets });

/** @returns Whether `value` has the shape of a layout body. */
function isLayoutBody(value: unknown): value is OverviewLayoutBody {
  const body = value as Partial<OverviewLayoutBody> | null;
  return typeof body === "object" && body !== null && typeof body.scope === "string" && Array.isArray(body.widgets);
}

/** A dashboard page's answer as the layout shape the editor works with. */
function dashboardLayout(loaded: OrgDashboardLayout): OverviewLayout {
  return {
    // Only the built-in Overview page has a default to return to; another page restores nothing.
    scope: loaded.scope, widgets: loaded.widgets, source: loaded.dashboard.is_default && !loaded.built_in ? "own" : "default",
    inherited_source: null,
    can_customise: loaded.dashboard.can_manage,
  };
}

/**
 * @param target The tier to edit.
 * @param onSaved Called after a save or a restore (the page reloads its layout and leaves edit mode).
 * @param onCancel Called when the person leaves without saving.
 * @param onDirtyChange Called whenever the draft starts or stops differing from the saved layout, so a dialog around
 *   the editor can guard its own close button.
 * @param onStored Called after every store (automatic or not), so a summary of the layout outside the editor can refresh.
 * @param autoSaveDelayMs The pause before an automatic save (stories shorten it).
 */
export function OverviewEditor({
  target, onSaved, onCancel, onDirtyChange, onStored, autoSaveDelayMs,
}: {
  target: OverviewEditTarget;
  onSaved: () => void;
  onCancel: () => void;
  onDirtyChange?: (dirty: boolean) => void;
  onStored?: () => void;
  autoSaveDelayMs?: number;
}) {
  const strings = useStrings();
  const t = strings.overviewWidgets;
  const run = useMutation();
  const { showToast } = useToast();
  const urls = endpoints(target);
  const path = urls.layout;
  const projectId = target.kind === "project" ? target.projectId : undefined;
  const organizationId = target.kind === "dashboard" ? target.organizationId : undefined;
  const [layout, setLayout] = useState<OverviewLayout | null>(null);
  const [catalogue, setCatalogue] = useState<OverviewCatalogue | null>(null);
  const [scopes, setScopes] = useState<OverviewScope[]>(["this"]);
  const [draft, setDraft] = useState<OverviewLayoutBody | null>(null);
  const [stored, setStored] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const [saving, setSaving] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const userId = useAuth().user?.id ?? "";
  const draftKey = draftKeyOf(target);
  const [settingsId, setSettingsId] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<"restore" | "discard" | null>(null);
  const metrics = useOverviewMetrics(urls.metrics, draft?.widgets ?? null, draft?.scope ?? "this", t.figureError);

  const reload = useCallback(async () => {
    try {
      const [loadedLayout, loadedCatalogue, options] = await Promise.all([
        target.kind === "dashboard" ? api.get<OrgDashboardLayout>(path).then(dashboardLayout) : api.get<OverviewLayout>(path),
        api.get<OverviewCatalogue>(urls.catalogue),
        projectId ? projectScopeApi.options(projectId).catch(() => null) : Promise.resolve(null),
      ]);
      const storedBody: OverviewLayoutBody = { scope: loadedLayout.scope, widgets: loadedLayout.widgets };
      const storedText = signatureOf(storedBody);
      const kept = readEditorDraft(userId, draftKey, isLayoutBody);
      const restore = kept !== null && signatureOf(kept.value) !== storedText;
      setLayout(loadedLayout);
      setCatalogue(loadedCatalogue);
      setScopes(projectId ? availableScopes(options) : target.kind === "dashboard" ? ["this"] : PROJECT_SCOPES);
      setStored(storedText);
      setDraft(restore ? kept.value : storedBody);
      setStale(restore && kept.baseVersion !== draftFingerprint(storedText));
      setRefused(null);
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, t.loadFailed));
    }
  }, [path, urls.catalogue, target.kind, projectId, userId, draftKey, t.loadFailed]);
  useLoadOnChange(reload, [path]);

  const signature = useMemo(() => (draft ? signatureOf(draft) : ""), [draft]);
  const dirty = draft !== null && stored !== null && signature !== stored;

  /** Stores the layout on screen; resolves to whether it was stored. `automatic` saves report through the status line. */
  const store = async (automatic: boolean): Promise<boolean> => {
    if (!draft) return false;
    const sent = signature;
    setSaving(true);
    setSaveError(null);
    setRefused(null);
    try {
      await api.put(urls.write, { scope: draft.scope, widgets: cleanedForSave(draft.widgets) });
    } catch (err) {
      const message = toErrorMessage(err, t.saveFailed);
      setSaveError(message);
      setRefused(sent);
      return false;
    } finally {
      setSaving(false);
    }
    setStored(sent);
    setSavedAt(new Date());
    setLayout((current) => (current && target.kind !== "dashboard" ? { ...current, source: "own" } : current));
    if (!automatic) showToast(t.saved);
    onStored?.();
    return true;
  };

  const { autosave, setAutosave, draftKept } = useEditorAutoSave({
    draftKey: layout && draft ? draftKey : null, value: draft, baseVersion: stored === null ? 0 : draftFingerprint(stored),
    signature, dirty, saving, delayMs: autoSaveDelayMs, paused: stale || leaving || refused === signature, onSave: () => store(true),
  });

  /**
   * Leaves the editor after storing the layout; stays when the store is refused.
   * @param always Store even when nothing changed (Save makes the layout on screen the project's own); Done stores only a change.
   */
  const finish = async (always: boolean): Promise<void> => {
    setLeaving(true);
    if (always || dirty) {
      if (!(await store(false))) {
        setLeaving(false);
        return;
      }
    } else if (savedAt) {
      showToast(t.saved);
    }
    onSaved();
  };

  /** Drops the unsaved changes and the browser draft and shows the stored layout. */
  const reloadStored = (): void => {
    removeEditorDraft(userId, draftKey);
    setStale(false);
    void reload();
  };

  useSaveShortcut(() => { if (autosave) void store(false); else void finish(true); }, dirty && !saving && !stale && !leaving);

  // A layout effect, so the surrounding dialog's close guard is current before the next key press is handled. With
  // Auto-save on, closing stores what is waiting, so nothing is at risk and the dialog never asks.
  const atRisk = dirty && !autosave;
  useLayoutEffect(() => { onDirtyChange?.(atRisk); }, [atRisk, onDirtyChange]);

  if (loadError) return <p style={{ color: "var(--color-danger)" }}>{loadError}</p>;
  if (!layout || !catalogue || !draft) return <Spinner />;

  const update = (widgets: OverviewWidget[]) => setDraft({ ...draft, widgets });
  const settingsWidget = draft.widgets.find((w) => w.id === settingsId) ?? null;
  const atCap = draft.widgets.length >= catalogue.max_widgets;
  const typeLabels = Object.fromEntries(catalogue.widget_types.map((w) => [w.key, t.typeLabel[w.key] ?? w.label]));
  const nameOf = (widget: OverviewWidget) => titleOf(widget, metrics.results?.[widget.id], strings) || typeLabels[widget.type] || widget.type;

  const restore = async () => {
    setConfirm(null);
    setLeaving(true);
    if (await run(() => api.delete(urls.write), { success: t.restored, failure: t.restoreFailed })) {
      removeEditorDraft(userId, draftKey);
      onSaved();
    } else {
      setLeaving(false);
    }
  };

  const discard = () => {
    removeEditorDraft(userId, draftKey);
    setConfirm(null);
    setLeaving(true);
    onCancel();
  };

  const add = (type: string) => {
    if (!type) return;
    const widget = defaultWidget(type, catalogue, draft.widgets.map((w) => w.id));
    update([...draft.widgets, widget]);
    setSettingsId(widget.id);
  };

  return (
    <div className="stack" data-overview-editor={target.kind}>
      <div className="overview-edit-bar">
        <FormActions
          error={saveError} saveLabel={autosave ? t.done : t.save} saveDisabled={saving || leaving || stale} hideCancel={autosave}
          onSave={() => void finish(!autosave)} cancelDisabled={saving || leaving}
          onCancel={() => (dirty ? setConfirm("discard") : onCancel())}
          leading={(
            <span className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
              <InlineSelect
                autoWidth ariaLabel={t.addWidget} value="" placeholder={t.addWidget} disabled={atCap}
                onChange={add}
                options={catalogue.widget_types.map((w) => ({ value: w.key, label: t.typeLabel[w.key] ?? w.label }))}
              />
              {(scopes.length > 1 || draft.scope !== "this") && (
                <>
                  <InlineSelect<OverviewScope>
                    autoWidth ariaLabel={strings.projectScope.label} value={draft.scope} placeholder={null}
                    onChange={(scope) => setDraft({ ...draft, scope })}
                    options={PROJECT_SCOPES.filter((scope) => scopes.includes(scope) || scope === draft.scope).map((scope) => ({
                      value: scope,
                      label: strings.projectScope.options[scope],
                    }))}
                  />
                  <FieldHelp label={strings.projectScope.label} help={strings.help.overviewScope} />
                </>
              )}
              <span className="text-muted">{t.count(draft.widgets.length, catalogue.max_widgets)}</span>
              <AutoSaveStatus
                statusLabel={t.saveStatus} toggleLabel={t.autosave} help={t.autosaveHelp} autosave={autosave} onAutosave={setAutosave}
                {...saveStatusLine({
                  notSaved: stale ? t.staleReason : refused === signature ? (saveError ?? t.saveFailed) : null,
                  saving, autosave, dirty, draftKept, savedAt,
                })}
              />
            </span>
          )}
        >
          {layout.source === "own" && <button type="button" className="btn" onClick={() => setConfirm("restore")}>{t.restore}</button>}
        </FormActions>
      </div>
      {stale && <EditorConflictNotice record="overview" onReload={reloadStored} />}
      {draft.widgets.length === 0 && <p className="text-muted">{t.empty}</p>}
      <OverviewWidgetGrid
        widgets={draft.widgets} scope={draft.scope} metrics={metrics} projectId={projectId} organizationId={organizationId} placeholders={target.kind === "organisation"} typeLabels={typeLabels}
        edit={{ onChange: update, onOpenSettings: setSettingsId }}
      />
      {settingsWidget && (
        <SidePanel title={t.settingsTitle(nameOf(settingsWidget))} onClose={() => setSettingsId(null)} dirty={false}>
          <FormActions onCancel={() => setSettingsId(null)} onSave={() => setSettingsId(null)} saveLabel={t.done} />
          <OverviewWidgetSettings
            widget={settingsWidget} catalogue={catalogue} projectId={projectId} organizationId={organizationId} scopes={scopes}
            onChange={(next) => update(draft.widgets.map((w) => (w.id === next.id ? next : w)))}
          />
        </SidePanel>
      )}
      {confirm === "restore" && (
        <ConfirmDialog
          title={t.restoreTitle} message={target.kind === "project" ? t.restoreBody : target.kind === "dashboard" ? t.restoreDashboardBody : t.restoreOrgBody} confirmLabel={t.restore}
          onConfirm={() => void restore()} onCancel={() => setConfirm(null)}
        />
      )}
      {confirm === "discard" && (
        <ConfirmDialog
          title={t.discardTitle} message={t.discardBody} confirmLabel={t.discard}
          onConfirm={discard} onCancel={() => setConfirm(null)}
        />
      )}
    </div>
  );
}
