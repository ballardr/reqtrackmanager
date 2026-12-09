/**
 * Module: modules/workflow_capture/WorkflowVersionsCard
 *
 * The kept versions of a workflow: a table newest first, a viewer for one version's content and, for someone who may
 * change the workflow, restoring a version as the draft.
 *
 * Design decisions: the version's content is drawn with the same `WorkflowOutline` as the live one. Where a restore
 * would remove steps that have links or comments, the person chooses whether to keep or delete them before it runs.
 *
 * External dependencies: `DirectoryTable`, `ActionMenu`, `ConfirmDialog`, `Modal`.
 */
import { useState } from "react";

import { ActionMenu } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { BadgeList } from "../../components/BadgeList";
import { CellText } from "../../components/CellText";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { DetailCard } from "../../components/DetailCard";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { LabeledSelect } from "../../components/LabeledSelect";
import { MarkdownView } from "../../components/MarkdownView";
import { Modal } from "../../components/Modal";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { RecordField } from "../../components/RecordDetailParts";
import { Spinner } from "../../components/Spinner";
import { withDetailRank } from "../../components/detailCardOrder";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useTableSort } from "../../hooks/useTableSort";
import { useWorkflowCode } from "./useWorkflowCode";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import { stepsInUse } from "./stepsInUse";
import { VERSION_EVENT_LABEL, type WorkflowVersion, type WorkflowVersionDetail } from "./types";
import { WorkflowOutline } from "./WorkflowOutline";
import { WorkflowRefLink } from "./WorkflowRefLink";

const SORT_VALUES = {
  version: (v: WorkflowVersion) => v.version_no,
  event: (v: WorkflowVersion) => VERSION_EVENT_LABEL[v.event],
  by: (v: WorkflowVersion) => v.created_by.label,
  date: (v: WorkflowVersion) => v.created_at,
};

const NO_VERSIONS: WorkflowVersion[] = [];

/** One version's content in a dialog. */
function VersionViewer({ version, scope, onClose }: { version: WorkflowVersionDetail; scope: WorkflowScope; onClose: () => void }) {
  return (
    <Modal title={`Version ${version.version_no}`} size="lg" onClose={onClose}>
      <div className="stack">
        <RecordField label="Title" value={version.title} />
        {version.purpose && <RecordField markdown label="Purpose" value={version.purpose} />}
        {version.description && <MarkdownView text={version.description} />}
        {version.diagrams.map((diagram) => <WorkflowOutline key={diagram.id} diagram={diagram} scope={scope} />)}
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
 * @param onRestored Reloads the page after a restore.
 */
export function WorkflowVersionsCard({
  client, scope, workflowId, rowVersion, canRestore, refreshKey, onRestored,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  rowVersion: number;
  canRestore: boolean;
  refreshKey: string;
  onRestored: () => void;
}) {
  const { showToast } = useToast();
  const [versions, setVersions] = useState<WorkflowVersion[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [viewing, setViewing] = useState<WorkflowVersionDetail | null>(null);
  const [restoring, setRestoring] = useState<{ version: WorkflowVersion; steps: string[] | null } | null>(null);
  const code = useWorkflowCode(scope.kind === "org" ? scope.organizationId : null);
  const table = useTableSort(versions ?? NO_VERSIONS, SORT_VALUES);

  useLoadOnChange(async () => {
    try {
      setVersions(await client.versions(scope, workflowId));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "The versions could not be loaded."));
    }
  }, [workflowId, refreshKey]);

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

  const columns: DirectoryColumn<WorkflowVersion>[] = [
    {
      key: "version", label: "Version", sortable: true,
      render: (v) => (
        <span className="stack" style={{ gap: "var(--space-1)" }}>
          {v.version_no}
          <BadgeList>{v.is_active && <Badge tone="accent">Active</Badge>}</BadgeList>
        </span>
      ),
    },
    {
      key: "event", label: "Event", sortable: true,
      render: (v) => (
        <span className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
          {VERSION_EVENT_LABEL[v.event]}
          {v.comment && <span className="text-muted"><CellText lines={2}>{v.comment}</CellText></span>}
          {v.source && (
            <>
              <span className="text-muted">{v.source_version_no === null ? "From" : `From version ${v.source_version_no} of`}</span>
              <WorkflowRefLink record={v.source} scope={scope} />
            </>
          )}
        </span>
      ),
    },
    { key: "by", label: "By", sortable: true, render: (v) => <PrincipalBadge principal={v.created_by} lines={2} /> },
    { key: "date", label: "Date", sortable: true, render: (v) => new Date(v.created_at).toLocaleString() },
    {
      key: "actions", label: "",
      render: (v) => (
        <ActionMenu
          size="sm"
          triggerLabel={`Version ${v.version_no} actions`}
          items={[
            { label: "View", onSelect: () => void view(v) },
            ...(canRestore ? [{ label: "Restore", onSelect: () => setRestoring({ version: v, steps: null }) }] : []),
          ]}
        />
      ),
    },
  ];

  return (
    <DetailCard heading="Versions" help={WORKFLOW_HELP.versions} rank="supporting">
      {loadError && <p className="text-muted">{loadError}</p>}
      {!loadError && versions === null && <Spinner />}
      {versions !== null && (
        <DirectoryTable
          ariaLabel="Versions"
          columns={columns}
          rows={table.rows}
          sort={table.sort}
          onSort={table.onSort}
          rowKey={(v) => v.id}
          emptyState={<p className="text-muted">No versions are kept yet. One is kept at each change of state and on request.</p>}
        />
      )}
      {viewing && <VersionViewer version={viewing} scope={scope} onClose={() => setViewing(null)} />}
      {restoring && (
        <RestoreDialog
          version={restoring.version}
          steps={restoring.steps?.map(code) ?? null}
          onConfirm={(linkedSteps) => void restore(restoring.version, linkedSteps)}
          onCancel={() => setRestoring(null)}
        />
      )}
    </DetailCard>
  );
}

withDetailRank(WorkflowVersionsCard, "supporting");
