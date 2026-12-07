/**
 * Module: modules/workflow_capture/WorkflowDetailPage
 *
 * One workflow as a routed page, for a project (`/projects/:projectId/modules/workflow_capture/:workflowId`) or the
 * organisation (`/orgs/:organizationId/modules/workflow_capture/workflows/:workflowId`): its purpose, description and
 * owner, each diagram's outline, and its attachments; in a project also its tags, places, links, history and comments.
 * `?step=<id>` marks one step.
 *
 * The record itself is read-only here. An organisation's workflow opened from a project shows its content read-only
 * (the server serves no project write for it), and attachments are offered only to someone who may change the workflow.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import type { FileAsset } from "../../api/types";
import { ArtefactLinksPanel } from "../../components/ArtefactLinksPanel";
import { Badge } from "../../components/Badge";
import { DetailCard } from "../../components/DetailCard";
import { DetailLayout } from "../../components/DetailLayout";
import { FileAttachmentList } from "../../components/FileAttachmentList";
import { ListActions, ListActionsMenu } from "../../components/ListActions";
import { MarkdownView } from "../../components/MarkdownView";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { RecordActivity } from "../../components/RecordActivity";
import { recordActivityKey } from "../../components/recordActivityKey";
import { RecordCommentsCards } from "../../components/RecordCommentsCards";
import { RecordField, RecordFieldGroup } from "../../components/RecordDetailParts";
import { RecordHeader } from "../../components/RecordHeader";
import { RecordTags } from "../../components/RecordTags";
import { Spinner } from "../../components/Spinner";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage } from "../../context/ToastContext";
import { useRecordOwnerCode } from "../../hooks/useOrganizationCode";
import { orgResourcesPath } from "../orgResources";
import { workflowApi, type WorkflowApi, type WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import { ORG_WORKFLOWS_SECTION_KEY } from "./sections";
import {
  PERSPECTIVE_LABEL, WORKFLOW_STATUS_LABEL, WORKFLOW_STATUS_TONE, codeRecord, type WorkflowDetail, type WorkflowRef,
} from "./types";
import { WorkflowOutline } from "./WorkflowOutline";

/** The "derived from" line: a link to the source where the viewer may open it. */
function Source({ source, scope }: { source: WorkflowRef; scope: WorkflowScope }) {
  if (source.locked) return <span className="text-muted">A workflow that is not available to you</span>;
  const label = `${source.unique_code} ${source.title}`;
  if (source.project_id) return <Link to={`/projects/${source.project_id}/modules/workflow_capture/${source.id}`}>{label}</Link>;
  const to = scope.kind === "project"
    ? `/projects/${scope.projectId}/modules/workflow_capture/${source.id}`
    : `/orgs/${scope.organizationId}/modules/workflow_capture/workflows/${source.id}`;
  return <Link to={to}>{label}</Link>;
}

/** @param client The API to use; defaults to the live one (a story injects its own). */
export function WorkflowDetailPage({ client = workflowApi }: { client?: WorkflowApi }) {
  const { projectId, organizationId, workflowId = "" } = useParams<{ projectId: string; organizationId: string; workflowId: string }>();
  const [params] = useSearchParams();
  const { user } = useAuth();
  const scope = useMemo<WorkflowScope>(
    () => (projectId ? { kind: "project", projectId } : { kind: "org", organizationId: organizationId ?? "" }),
    [projectId, organizationId],
  );
  const [workflow, setWorkflow] = useState<WorkflowDetail | null>(null);
  const [files, setFiles] = useState<FileAsset[]>([]);
  const [canManage, setCanManage] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const reload = useCallback(() => setRefresh((n) => n + 1), []);
  const ownerCode = useRecordOwnerCode(workflow ? codeRecord(workflow) : {});

  useEffect(() => {
    let live = true;
    Promise.all([
      client.get(scope, workflowId),
      client.files(scope, workflowId),
      client.capabilities(scope).catch(() => ({ manage_workflows: false })),
    ])
      .then(([found, attached, capabilities]) => {
        if (!live) return;
        setWorkflow(found);
        setFiles(attached);
        setCanManage(capabilities.manage_workflows);
        setLoadError(null);
      })
      .catch((err) => {
        if (live) setLoadError(toErrorMessage(err, "This workflow could not be found, or you do not have access to it."));
      });
    return () => { live = false; };
  }, [client, scope, workflowId, refresh]);

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (workflow === null) return <Spinner />;

  // A change is possible only through the workflow's own owner: a project cannot change the organisation's workflow.
  const writable = canManage && (scope.kind === "org" || workflow.project_id !== null);
  const upload = async (file: File): Promise<FileAsset> => {
    const asset = await client.uploadFile(scope, workflow.id, file);
    setFiles((prev) => [...prev, asset]);
    return asset;
  };
  const stepFilters = new URLSearchParams({ workflow_id: workflow.id }).toString();
  const back = scope.kind === "project"
    ? { to: `/projects/${scope.projectId}/modules/workflow_capture`, label: "Workflows" }
    : { to: orgResourcesPath(scope.organizationId, ORG_WORKFLOWS_SECTION_KEY), label: "Workflows" };

  return (
    <DetailLayout
      record={projectId ? { projectId, artefactType: "workflow", artefactId: workflow.id } : undefined}
      pictures={{ files, upload: writable ? upload : undefined }}
      activity={projectId ? <RecordActivity projectId={projectId} artefactType="workflow" artefactId={workflow.id} refreshToken={recordActivityKey(workflow)} /> : undefined}
      aside={projectId ? <ArtefactLinksPanel projectId={projectId} artefactType="workflow" artefactId={workflow.id} /> : undefined}
    >
      <RecordHeader
        recordLabel="Workflow"
        title={workflow.title}
        code={workflow.unique_code}
        codeOwner={ownerCode}
        back={back}
        badges={
          <>
            <Badge tone={WORKFLOW_STATUS_TONE[workflow.status]}>{WORKFLOW_STATUS_LABEL[workflow.status]}</Badge>
            <Badge tone="muted">{PERSPECTIVE_LABEL[workflow.perspective]}</Badge>
            {projectId && workflow.organization_id && <Badge tone="muted">Organisation workflow</Badge>}
          </>
        }
        tags={projectId ? <RecordTags projectId={projectId} artefactType="workflow" artefactId={workflow.id} /> : undefined}
      />

      <DetailCard>
        {workflow.purpose && <RecordField markdown label="Purpose" value={workflow.purpose} />}
        {workflow.description && <MarkdownView text={workflow.description} />}
        <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
          <RecordFieldGroup help={WORKFLOW_HELP.owner} label="Owner"><PrincipalBadge principal={workflow.owner} /></RecordFieldGroup>
          {workflow.derived_from && (
            <RecordFieldGroup help={WORKFLOW_HELP.derivedFrom} label="Derived from">
              <Source source={workflow.derived_from} scope={scope} />
            </RecordFieldGroup>
          )}
        </div>
      </DetailCard>

      <DetailCard
        heading="Steps"
        action={
          <ListActionsMenu>
            <ListActions
              {...(scope.kind === "project" ? { projectId: scope.projectId } : { organizationId: scope.organizationId })}
              recordType="workflow_step" filters={stepFilters} onImported={reload}
            />
          </ListActionsMenu>
        }
      >
        <p style={{ margin: 0 }}>
          {workflow.step_count === 0
            ? `No steps recorded yet. Import a file from the actions menu to add them, with ${workflow.unique_code} in its Workflow column.`
            : `${workflow.step_count} ${workflow.step_count === 1 ? "step" : "steps"} in ${workflow.diagram_count} ${workflow.diagram_count === 1 ? "diagram" : "diagrams"}.`}
        </p>
      </DetailCard>

      {workflow.diagrams.map((diagram) => (
        <WorkflowOutline key={diagram.id} diagram={diagram} highlightStepId={params.get("step")} />
      ))}

      <DetailCard heading="Attachments" rank="supporting">
        <FileAttachmentList
          files={files}
          disabled={!writable}
          emptyHint={writable ? undefined : "No files are attached."}
          onUpload={writable ? async (file) => { await upload(file); } : undefined}
          onRemove={writable ? async (fileId) => {
            await client.removeFile(scope, workflow.id, fileId);
            setFiles((prev) => prev.filter((f) => f.id !== fileId));
          } : undefined}
        />
      </DetailCard>

      {projectId && <RecordCommentsCards projectId={projectId} artefactType="workflow" recordId={workflow.id} currentUserId={user?.id} />}
    </DetailLayout>
  );
}
