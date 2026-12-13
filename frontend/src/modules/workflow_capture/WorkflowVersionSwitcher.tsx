/**
 * Module: modules/workflow_capture/WorkflowVersionSwitcher
 *
 * The workflow's versions beside its title: a pill reading the version the page shows ("Version 3") with a chevron
 * that opens a popover listing the kept versions, newest first, a viewer for one version's content and, for someone
 * who may change the workflow, restoring a version as the draft.
 *
 * Responsibilities:
 * - Read the version the page shows: the served approved version while the page shows the approved version of a pending
 *   revision, otherwise the newest kept version (the content shown continues from it).
 * - List the kept versions (`EntitySwitcher`), marking the one still in use.
 * - While a revision is pending, choose whether the page shows the draft revision or the approved version, and discard the
 *   revision (the same move as the header menu's).
 * - Show one version in a dialog with what is known of it, and restore it from there.
 *
 * Design decisions: a version row opens the viewer and nothing else; the choice of draft or approved content is a separate
 * control above the list, because the page's content is not one of the kept versions. Where a restore would remove
 * steps that have links or comments, the person chooses whether to keep or delete them before it runs.
 *
 * External dependencies: `EntitySwitcher`, `Modal`, `ConfirmDialog`, `WorkflowOutline`.
 */
import { useState } from "react";

import { Badge } from "../../components/Badge";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { EntitySwitcher, type EntitySwitcherOption } from "../../components/EntitySwitcher";
import { LabeledSelect } from "../../components/LabeledSelect";
import { MarkdownView } from "../../components/MarkdownView";
import { Modal } from "../../components/Modal";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { RecordField, RecordFieldGroup } from "../../components/RecordDetailParts";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import { stepsInUse } from "./stepsInUse";
import { useWorkflowCode } from "./useWorkflowCode";
import { VERSION_EVENT_LABEL, type RevisionView, type WorkflowDetail, type WorkflowVersion, type WorkflowVersionDetail } from "./types";
import { WorkflowOutline } from "./WorkflowOutline";
import { WorkflowRefLink } from "./WorkflowRefLink";

/**
 * One version's content and what is known of it, in a dialog.
 *
 * @param version The version with its content.
 * @param scope The project or organisation the page is in.
 * @param onRestore Starts restoring this version; omitted for someone who may not change the workflow.
 * @param onClose Closes the dialog.
 */
function VersionViewer({
  version, scope, onRestore, onClose,
}: { version: WorkflowVersionDetail; scope: WorkflowScope; onRestore?: () => void; onClose: () => void }) {
  return (
    <Modal title={`Version ${version.version_no}`} size="lg" onClose={onClose}>
      <div className="stack">
        <div className="row" style={{ gap: "var(--space-4)", flexWrap: "wrap", alignItems: "flex-start" }}>
          <RecordFieldGroup label="Event" helpNotNeeded>
            {VERSION_EVENT_LABEL[version.event]}
            {version.is_served && <Badge tone="accent">Approved</Badge>}
          </RecordFieldGroup>
          <RecordFieldGroup label="By" helpNotNeeded><PrincipalBadge principal={version.created_by} lines={2} /></RecordFieldGroup>
          <RecordFieldGroup label="Date" helpNotNeeded>{new Date(version.created_at).toLocaleString()}</RecordFieldGroup>
          {version.source && (
            <RecordFieldGroup label={version.source_version_no === null ? "From" : `From version ${version.source_version_no} of`} helpNotNeeded>
              <WorkflowRefLink record={version.source} scope={scope} />
            </RecordFieldGroup>
          )}
        </div>
        {version.comment && <RecordField label="Note" value={version.comment} />}
        {onRestore && (
          <div>
            <button type="button" className="btn btn-primary" onClick={onRestore}>Restore as draft</button>
          </div>
        )}
        <RecordField label="Title" value={version.title} />
        {version.purpose && <RecordField markdown label="Purpose" value={version.purpose} />}
        {version.description && <MarkdownView text={version.description} />}
        <WorkflowOutline content={version.content} scope={scope} bare />
      </div>
    </Modal>
  );
}

/** Asks before a restore, and what happens to linked steps once the server has named them. */
function RestoreDialog({
  version, steps, onConfirm, onCancel,
}: {
  version: WorkflowVersion;
  steps: string[] | null;
  onConfirm: (linkedSteps?: "keep" | "delete") => void;
  onCancel: () => void;
}) {
  const [choice, setChoice] = useState<"keep" | "delete">("keep");
  return (
    <ConfirmDialog
      title={`Restore version ${version.version_no}?`}
      confirmTone={steps && choice === "delete" ? "danger" : "primary"}
      confirmLabel="Restore"
      message={
        <span className="stack" style={{ gap: "var(--space-3)" }}>
          <span>The version&apos;s content becomes the draft. The content as it stands is kept as a version first.</span>
          {steps && (
            <>
              <span>These steps are not in the version and have links or comments: {steps.join(", ")}.</span>
              <LabeledSelect
                helpNotNeeded
                label="These steps"
                placeholder={null}
                value={choice}
                onChange={(value) => setChoice(value === "delete" ? "delete" : "keep")}
                options={[{ value: "keep", label: "Keep them" }, { value: "delete", label: "Delete them and their links" }]}
              />
            </>
          )}
        </span>
      }
      onConfirm={() => onConfirm(steps ? choice : undefined)}
      onCancel={onCancel}
    />
  );
}

/**
 * @param client The module's API.
 * @param scope The owning project or organisation.
 * @param workflowId The workflow.
 * @param rowVersion The workflow version a restore is based on.
 * @param canRestore Whether the viewer may restore.
 * @param refreshKey Changes when a version may have been added.
 * @param revision The pending revision and which content the page shows; null when none is pending.
 * @param onShow Chooses whether the page shows the draft revision or the approved version.
 * @param onDiscard Starts discarding the pending revision; omitted for someone who may not change the workflow.
 * @param onRestored Reloads the page after a restore.
 */
export function WorkflowVersionSwitcher({
  client, scope, workflowId, rowVersion, canRestore, refreshKey, revision, onShow, onDiscard, onRestored,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  rowVersion: number;
  canRestore: boolean;
  refreshKey: string;
  revision: WorkflowDetail["revision"];
  onShow: (view: RevisionView) => void;
  onDiscard?: () => void;
  onRestored: () => void;
}) {
  const { showToast } = useToast();
  const [viewing, setViewing] = useState<WorkflowVersionDetail | null>(null);
  const [restoring, setRestoring] = useState<{ version: WorkflowVersion; steps: string[] | null } | null>(null);
  const [newest, setNewest] = useState<number | null>(null);
  const code = useWorkflowCode(scope.kind === "org" ? scope.organizationId : null);

  async function view(version: WorkflowVersion) {
    try {
      setViewing(await client.version(scope, workflowId, version.id));
    } catch (err) {
      showToast(toErrorMessage(err, "The version could not be loaded."), "error");
    }
  }

  async function restore(version: WorkflowVersion, linkedSteps?: "keep" | "delete") {
    setRestoring(null);
    try {
      await client.restoreVersion(scope, workflowId, version.id, rowVersion, linkedSteps);
      showToast(`Version ${version.version_no} restored as the draft.`);
    } catch (err) {
      const steps = stepsInUse(err);
      if (steps && !linkedSteps) {
        setRestoring({ version, steps });
        return;
      }
      showToast(toErrorMessage(err, "The version could not be restored."), "error");
    }
    onRestored();
  }

  const loadOptions = async (): Promise<EntitySwitcherOption[]> => {
    const versions = await client.versions(scope, workflowId);
    setNewest(versions.reduce((most, version) => Math.max(most, version.version_no), 0));
    return versions.map((version) => ({
      id: version.id,
      label: `Version ${version.version_no}`,
      detail: `${VERSION_EVENT_LABEL[version.event]}${version.event === "approved" ? ` by ${version.created_by.label}` : ""}, ${new Date(version.created_at).toLocaleDateString()}`,
      badge: version.is_served ? <Badge tone="accent">Approved</Badge> : undefined,
      onSelect: () => void view(version),
    }));
  };

  const showingApproved = revision?.showing === "approved";
  const shown = showingApproved ? revision.approved_version_no : newest;
  const pill = shown ? {
    text: `Version ${shown}`,
    label: `Version ${shown}, all versions`,
    help: showingApproved
      ? `The page shows version ${shown}, the version in use. Open to see every kept version.`
      : revision
        ? `The page shows the draft revision, which continues from version ${shown}. Open to see every kept version.`
        : `The page shows content that continues from version ${shown}. Open to see every kept version.`,
  } : undefined;

  return (
    <>
      <EntitySwitcher
        label="Versions"
        loadOptions={loadOptions}
        reloadKey={refreshKey}
        pill={pill}
        header={revision ? (close) => (
          <LabeledSelect
            label="Content shown"
            help={WORKFLOW_HELP.revisionView}
            placeholder={null}
            value={revision.showing}
            onChange={(value) => { close(); onShow(value === "approved" ? "approved" : "draft"); }}
            options={[{ value: "draft", label: "Draft revision" }, { value: "approved", label: `Approved version ${revision.approved_version_no}` }]}
          />
        ) : undefined}
        footer={revision && onDiscard ? (close) => (
          <button type="button" className="menu-item menu-item-danger" onClick={() => { close(); onDiscard(); }}>Discard revision</button>
        ) : undefined}
      />
      {viewing && (
        <VersionViewer
          version={viewing} scope={scope} onClose={() => setViewing(null)}
          onRestore={canRestore ? () => { setRestoring({ version: viewing, steps: null }); setViewing(null); } : undefined}
        />
      )}
      {restoring && (
        <RestoreDialog
          version={restoring.version}
          steps={restoring.steps?.map(code) ?? null}
          onConfirm={(linkedSteps) => void restore(restoring.version, linkedSteps)}
          onCancel={() => setRestoring(null)}
        />
      )}
    </>
  );
}
