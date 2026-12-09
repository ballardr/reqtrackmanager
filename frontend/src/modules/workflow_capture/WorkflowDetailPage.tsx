/**
 * Module: modules/workflow_capture/WorkflowDetailPage
 *
 * One workflow as a routed page, for a project (`/projects/:projectId/modules/workflow_capture/:workflowId`) or the
 * organisation (`/orgs/:organizationId/modules/workflow_capture/workflows/:workflowId`): its state, purpose, description
 * and owner, each diagram's outline, its attachments and versions; in a project also its tags, places, links, history
 * and comments. `?step=<id>` opens and marks one step; `?view=draft|active` chooses the content shown while a revision is
 * pending; `?diagram=<id>` brings one diagram into view and `?from=<workflow id>` offers the way back to a caller.
 *
 * Responsibilities:
 * - Edit and delete the workflow, check its flow, add or import diagrams, download a diagram, and give each diagram's outline what it needs to be edited.
 * - Publish a project's workflow to the organisation, and name where each side of a publish came from.
 * - Derive a proposal, adopt it as the current workflow, list a workflow's proposals, link a proposal to what it addresses
 *   (`RelatedRecordsPanel`) and open the comparison page.
 *
 * Design decisions:
 * - An organisation's workflow opened from a project is read-only (the server serves no project write for it) and shows no
 *   versions.
 * - The active version served during a revision is never edited: the controls apply to the draft.
 * - A workflow in review can be changed and stays in review. Where the review is guarded, it is marked "Changed since
 *   submission".
 * - Every control follows what the viewer may do; the server checks each change again.
 * - An active workflow the flow check no longer passes is marked "No longer valid"; it stays active.
 */
import { Plus } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";

import type { FileAsset } from "../../api/types";
import { ArtefactLinksPanel } from "../../components/ArtefactLinksPanel";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DetailCard } from "../../components/DetailCard";
import { DetailLayout } from "../../components/DetailLayout";
import { FileAttachmentList } from "../../components/FileAttachmentList";
import { InlineMessage } from "../../components/InlineMessage";
import { ListActions, ListActionsMenu, ListMenuItems } from "../../components/ListActions";
import { MarkdownView } from "../../components/MarkdownView";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { InlineSelect } from "../../components/LabeledSelect";
import { RecordActivity } from "../../components/RecordActivity";
import { recordActivityKey } from "../../components/recordActivityKey";
import { RecordCommentsCards } from "../../components/RecordCommentsCards";
import { RecordField, RecordFieldGroup } from "../../components/RecordDetailParts";
import { RecordHeader } from "../../components/RecordHeader";
import { RecordTags } from "../../components/RecordTags";
import { Spinner } from "../../components/Spinner";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useApprovalStatus } from "../../hooks/useApprovalStatus";
import { useRecordOwnerCode } from "../../hooks/useOrganizationCode";
import { orgResourcesPath } from "../orgResources";
import { AdoptDialog } from "./AdoptDialog";
import { DeriveProposalDialog } from "./DeriveProposalDialog";
import { ProposalsCard } from "./ProposalsCard";
import { RelatedRecordsPanel } from "./RelatedRecordsPanel";
import { useWorkflowCode } from "./useWorkflowCode";
import { workflowApi, type WorkflowApi, type WorkflowScope } from "./api";
import { useDiagramDownload } from "./bpmnExport";
import { ReturnToCaller } from "./CallParts";
import { diagramEditorPath, NO_RIGHTS, ownedWorkflowPath, workflowPathOf } from "./diagramEditor";
import { ImportDiagramModal } from "./DiagramInterchange";
import { FlowCheckCard } from "./FlowCheckCard";
import { WORKFLOW_HELP } from "./help";
import { DiagramFormModal } from "./OutlineForms";
import { PublishDialog } from "./PublishDialog";
import { ORG_WORKFLOWS_SECTION_KEY } from "./sections";
import {
  LANE_LABEL_LABEL, PERSPECTIVE_LABEL, codeRecord, type Capabilities, type RevisionView, type WorkflowDetail, type WorkflowValues,
} from "./types";
import { useConfirmedDelete } from "./useConfirmedDelete";
import { useFlowCheck } from "./useFlowCheck";
import { useWorkflowLifecycle } from "./useWorkflowLifecycle";
import { WorkflowFormModal } from "./WorkflowFormModal";
import { WorkflowOutline } from "./WorkflowOutline";
import { WorkflowRefLink } from "./WorkflowRefLink";
import { WorkflowVersionsCard } from "./WorkflowVersionsCard";

/** @param client The API to use; defaults to the live one (a story injects its own). */
export function WorkflowDetailPage({ client = workflowApi }: { client?: WorkflowApi }) {
  const { projectId, organizationId, workflowId = "" } = useParams<{ projectId: string; organizationId: string; workflowId: string }>();
  const [params, setParams] = useSearchParams();
  const requested = params.get("view");
  const view: RevisionView | undefined = requested === "draft" || requested === "active" ? requested : undefined;
  const { user } = useAuth();
  const scope = useMemo<WorkflowScope>(
    () => (projectId ? { kind: "project", projectId } : { kind: "org", organizationId: organizationId ?? "" }),
    [projectId, organizationId],
  );
  const [workflow, setWorkflow] = useState<WorkflowDetail | null>(null);
  const [files, setFiles] = useState<FileAsset[]>([]);
  const [capabilities, setCapabilities] = useState<Capabilities>(NO_RIGHTS);
  const [form, setForm] = useState<"workflow" | "diagram" | "import" | "publish" | "derive" | "adopt" | "related" | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [lastStep, setLastStep] = useState<string | null>(null);
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [loadError, setLoadError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const reload = useCallback(() => setRefresh((n) => n + 1), []);
  const ownerCode = useRecordOwnerCode(workflow ? codeRecord(workflow) : {});
  const code = useWorkflowCode(workflow?.organization_id);
  const deletion = useConfirmedDelete(workflow?.organization_id);
  const { download } = useDiagramDownload(client, scope, workflowId, view);
  // A change is possible only through the workflow's own owner: a project cannot change the organisation's workflow.
  const own = workflow !== null && (scope.kind === "org" || workflow.project_id !== null);
  const canManage = capabilities.manage_workflows;
  const writable = own && canManage;
  // The served version shown during a revision is a kept copy, so nothing of it is changed.
  const showingDraft = workflow?.revision?.showing !== "active";
  const editsStructure = writable && showingDraft;
  const editsSteps = own && capabilities.manage_steps && showingDraft;
  const approval = useApprovalStatus(
    own ? (projectId ? { projectId } : { organizationId: organizationId ?? "" }) : null, "workflow", workflow?.id,
    workflow?.status,
  );
  const flow = useFlowCheck(client, scope, workflow, view, refresh);
  const states = useWorkflowLifecycle({
    workflow, client, scope, own, canManage, approval, onChanged: reload, onInvalid: flow.refused,
  });

  useEffect(() => {
    let live = true;
    Promise.all([
      client.get(scope, workflowId, view),
      client.files(scope, workflowId),
      client.capabilities(scope).catch(() => NO_RIGHTS),
    ])
      .then(([found, attached, rights]) => {
        if (!live) return;
        setWorkflow(found);
        setFiles(attached);
        setCapabilities(rights);
        setLoadError(null);
      })
      .catch((err) => {
        if (live) setLoadError(toErrorMessage(err, "This workflow could not be found, or you do not have access to it."));
      });
    return () => { live = false; };
  }, [client, scope, workflowId, view, refresh]);

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (workflow === null) return <Spinner />;

  const upload = async (file: File): Promise<FileAsset> => {
    const asset = await client.uploadFile(scope, workflow.id, file);
    setFiles((prev) => [...prev, asset]);
    return asset;
  };
  const handler = workflow.diagrams.flatMap((d) => d.steps).find((s) => s.id === workflow.default_failure_step_id);
  const stepFilters = new URLSearchParams({ workflow_id: workflow.id }).toString();
  const workflowPath = workflowPathOf(scope, workflow.id);
  const from = params.get("from");
  const caller = workflow.diagrams.flatMap((d) => d.used_by.callers).find((c) => c.workflow_id === from);
  const publishable = own && capabilities.publish_workflows && projectId !== undefined;
  // A proposal is made where the page is (a project's, or the organisation's), from any workflow the viewer can read.
  const derivable = capabilities.manage_workflows && capabilities.manage_steps;
  const comparePath = projectId === undefined ? undefined
    : workflow.perspective === "proposed" && workflow.derived_from && !workflow.derived_from.locked
      ? `/projects/${projectId}/modules/workflow_capture/compare?proposal=${workflow.id}&current=${workflow.derived_from.id}`
      : workflow.proposals.length > 0
        ? `/projects/${projectId}/modules/workflow_capture/compare?current=${workflow.id}&proposal=${workflow.proposals[0].id}`
        : undefined;
  const proposalSteps = workflow.diagrams.flatMap((d) => d.steps).map((s) => ({ id: s.id, unique_code: s.unique_code, name: s.name }));
  const back = scope.kind === "project"
    ? { to: `/projects/${scope.projectId}/modules/workflow_capture`, label: "Workflows" }
    : { to: orgResourcesPath(scope.organizationId, ORG_WORKFLOWS_SECTION_KEY), label: "Workflows" };

  const showView = (next: RevisionView) => {
    const changed = new URLSearchParams(params);
    changed.set("view", next);
    setParams(changed, { replace: true });
  };

  const openStep = params.get("step");
  const showStep = (stepId: string | null) => {
    const changed = new URLSearchParams(params);
    if (stepId) changed.set("step", stepId);
    else changed.delete("step");
    setLastStep(stepId ?? openStep);
    setParams(changed, { replace: true });
  };
  const openForm = (next: "workflow" | "diagram" | "import" | "publish" | "derive" | "adopt" | "related") => {
    setFormError(null);
    setForm(next);
  };
  const saveForm = async (change: () => Promise<unknown>, done: string) => {
    setFormError(null);
    try {
      await change();
    } catch (err) {
      setFormError(toErrorMessage(err, "The change could not be saved."));
      return;
    }
    setForm(null);
    showToast(done);
    reload();
  };
  const startOutline = async () => {
    try {
      await client.addDiagram(scope, workflow.id, "Outline");
    } catch (err) {
      showToast(toErrorMessage(err, "The outline could not be started."), "error");
    }
    reload();
  };
  const deletable = editsStructure && workflow.status === "draft" && !workflow.revision;
  const askDelete = () => deletion.ask({
    title: "Delete this workflow?", confirmLabel: "Delete workflow", done: "Workflow deleted.",
    message: `${code(workflow.unique_code)} is removed with its diagrams, steps, versions and attachments.`,
    run: (deleteLinks) => client.remove(scope, workflow.id, deleteLinks),
    after: () => navigate(back.to),
  });
  const outlineEditing = editsStructure || editsSteps
    ? { client, scope, workflowId: workflow.id, structure: editsStructure, steps: editsSteps, onChanged: reload }
    : undefined;
  const changeNotice = !(editsStructure || editsSteps) ? null
    : workflow.status === "active" ? "A change to the content starts a draft revision; the active version stays in use until the revision is activated."
      : workflow.status === "in_review"
        ? workflow.review_guarded
          ? "This workflow is in review. A change is part of the review and marks it as changed since submission; where a separate approver is required, whoever changes it cannot approve it."
          : "This workflow is in review. A change is part of the review: it is approved as changed."
        : null;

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
        returnTo={caller && <ReturnToCaller caller={caller} scope={scope} />}
        approval={approval.status}
        lifecycle={states.lifecycle}
        onEdit={editsStructure ? () => openForm("workflow") : undefined}
        actions={[
          ...states.menuRows,
          derivable && { label: "Derive proposal", onSelect: () => openForm("derive") },
          workflow.can_adopt && { label: "Adopt as current", onSelect: () => openForm("adopt") },
          projectId !== undefined && own && workflow.perspective === "proposed" && { label: "Related records", onSelect: () => openForm("related") },
          comparePath !== undefined && { label: workflow.perspective === "proposed" ? "Compare with current" : "Compare with proposals", onSelect: () => navigate(comparePath) },
          publishable && { label: "Publish to organisation", onSelect: () => openForm("publish") },
          deletable && { label: "Delete workflow", danger: true, onSelect: askDelete },
        ]}
        badges={
          <>
            {workflow.revision && <Badge tone="warning">Revision pending</Badge>}
            {workflow.changed_since_submission && <Badge tone="warning">Changed since submission</Badge>}
            {workflow.status === "active" && (flow.result?.error_count ?? 0) > 0 && <Badge tone="danger">No longer valid</Badge>}
            <Badge tone="muted">{PERSPECTIVE_LABEL[workflow.perspective]}</Badge>
            {projectId && workflow.organization_id && <Badge tone="muted">Organisation workflow</Badge>}
          </>
        }
        tags={projectId ? <RecordTags projectId={projectId} artefactType="workflow" artefactId={workflow.id} /> : undefined}
      />
      {states.dialog}
      {deletion.dialog}
      {form === "workflow" && (
        <WorkflowFormModal
          client={client} scope={scope} initial={workflow} error={formError} onCancel={() => setForm(null)}
          onSave={(values: WorkflowValues) => void saveForm(
            () => client.update(scope, workflow.id, workflow.row_version, values), "Workflow saved.",
          )}
        />
      )}
      {form === "diagram" && (
        <DiagramFormModal
          suggestedName={workflow.diagrams.length === 0 ? "Outline" : ""} error={formError} onCancel={() => setForm(null)}
          onSave={(name, isPrimary, kind) => void saveForm(
            () => client.addDiagram(scope, workflow.id, name, isPrimary, kind), "Diagram added.",
          )}
        />
      )}
      {form === "import" && (
        <ImportDiagramModal
          client={client} scope={scope} workflowId={workflow.id} onClose={() => setForm(null)}
          drawingPath={(diagramId) => `${workflowPath}/diagrams/${diagramId}`}
          onImported={() => {
            showToast("Diagram imported.");
            reload();
          }}
        />
      )}
      {form === "publish" && projectId && (
        <PublishDialog
          client={client} projectId={projectId} workflow={workflow} onClose={() => setForm(null)}
          onPublished={() => {
            setForm(null);
            showToast("Published to the organisation as a draft.");
            reload();
          }}
        />
      )}
      {form === "derive" && derivable && (
        <DeriveProposalDialog
          client={client} scope={scope} source={workflow} onClose={() => setForm(null)}
          onDerived={(proposal) => {
            setForm(null);
            showToast(`Proposal ${code(proposal.unique_code)} created as a draft.`);
            navigate(ownedWorkflowPath(scope, proposal.project_id, proposal.id));
          }}
        />
      )}
      {form === "adopt" && workflow.can_adopt && (
        <AdoptDialog
          client={client} scope={scope} workflow={workflow} onClose={() => setForm(null)}
          onAdopted={() => {
            setForm(null);
            showToast("Adopted as the current workflow.");
            reload();
          }}
        />
      )}
      {form === "related" && projectId && (
        <RelatedRecordsPanel
          client={client} projectId={projectId} proposal={workflow} steps={proposalSteps} initialStepId={openStep}
          canLink={writable} onClose={() => setForm(null)}
        />
      )}
      {changeNotice && <InlineMessage tone="warning">{changeNotice}</InlineMessage>}

      {workflow.revision && (
        <DetailCard
          heading="Revision"
          help={WORKFLOW_HELP.revisionView}
          action={
            <InlineSelect<RevisionView>
              ariaLabel="Content shown"
              autoWidth
              placeholder={null}
              value={workflow.revision.showing}
              onChange={showView}
              options={[{ value: "draft", label: "Draft revision" }, { value: "active", label: "Active version" }]}
            />
          }
        >
          <p style={{ margin: 0 }}>
            {workflow.revision.showing === "active"
              ? `Showing version ${workflow.revision.active_version_no}, which is in use. A revision of it is being written.`
              : `Showing the draft revision. Version ${workflow.revision.active_version_no} stays in use until the revision is activated.`}
          </p>
        </DetailCard>
      )}

      <DetailCard>
        {workflow.purpose && <RecordField markdown label="Purpose" value={workflow.purpose} />}
        {workflow.description && <MarkdownView text={workflow.description} />}
        {workflow.default_failure_description && (
          <RecordField markdown label="Default failure mode" value={workflow.default_failure_description} />
        )}
        <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
          <RecordFieldGroup help={WORKFLOW_HELP.owner} label="Owner"><PrincipalBadge principal={workflow.owner} /></RecordFieldGroup>
          <RecordFieldGroup help={WORKFLOW_HELP.laneLabel} label="Lane labels">{LANE_LABEL_LABEL[workflow.lane_label]}</RecordFieldGroup>
          {handler && (
            <RecordFieldGroup help={WORKFLOW_HELP.defaultFailureStep} label="Failure handled by">
              <button type="button" className="btn btn-sm" onClick={() => showStep(handler.id)}>
                {code(handler.unique_code)}
              </button>
              <CellText lines={2}>{handler.name}</CellText>
            </RecordFieldGroup>
          )}
          {workflow.derived_from && (
            <RecordFieldGroup help={WORKFLOW_HELP.derivedFrom} label="Derived from">
              <WorkflowRefLink record={workflow.derived_from} scope={scope} />
            </RecordFieldGroup>
          )}
          {workflow.adopted_at && (
            <RecordFieldGroup help={WORKFLOW_HELP.adoptedAt} label="Adopted">
              {new Date(workflow.adopted_at).toLocaleString()}
            </RecordFieldGroup>
          )}
          {workflow.published_from && (
            <RecordFieldGroup help={WORKFLOW_HELP.publishedFrom} label="Published from">
              <WorkflowRefLink record={workflow.published_from} scope={scope} />
            </RecordFieldGroup>
          )}
          {workflow.published_copies.length > 0 && (
            <RecordFieldGroup help={WORKFLOW_HELP.publishedCopies} label="Organisation copies">
              {workflow.published_copies.map((copy) => <WorkflowRefLink key={copy.id} record={copy} scope={scope} />)}
            </RecordFieldGroup>
          )}
        </div>
      </DetailCard>

      <ProposalsCard proposals={workflow.proposals} scope={scope} comparePath={comparePath} />

      <FlowCheckCard result={flow.result} codeOf={code} onCheck={() => void flow.run()} onOpenStep={showStep} />

      <DetailCard
        heading="Steps"
        action={
          <ListActionsMenu>
            {editsStructure && (
              <ListMenuItems
                items={[
                  { label: "New diagram", onSelect: () => openForm("diagram") },
                  // An imported file brings its steps with it.
                  ...(editsSteps ? [{ label: "Import BPMN file", onSelect: () => openForm("import") }] : []),
                ]}
              />
            )}
            <ListActions
              {...(scope.kind === "project" ? { projectId: scope.projectId } : { organizationId: scope.organizationId })}
              recordType="workflow_step" filters={stepFilters} onImported={reload}
            />
          </ListActionsMenu>
        }
      >
        <p style={{ margin: 0 }}>
          {workflow.step_count === 0
            ? "No steps recorded yet."
            : `${workflow.step_count} ${workflow.step_count === 1 ? "step" : "steps"} in ${workflow.diagram_count} ${workflow.diagram_count === 1 ? "diagram" : "diagrams"}.`}
        </p>
        {editsStructure && workflow.diagrams.length === 0 && (
          <div>
            <button type="button" className="btn" onClick={() => void startOutline()}>
              <Plus aria-hidden="true" /> Start the outline
            </button>
          </div>
        )}
      </DetailCard>

      {workflow.diagrams.map((diagram) => (
        <WorkflowOutline
          key={diagram.id} diagram={diagram} diagramCount={workflow.diagrams.length} projectId={projectId} scope={scope}
          highlighted={params.get("diagram") === diagram.id}
          editing={outlineEditing} highlightStepId={openStep ?? lastStep} openStepId={openStep} onOpenStep={showStep}
          drawingPath={diagramEditorPath(workflowPath, diagram, view) ?? undefined}
          onExport={(format) => void download(diagram, code(workflow.unique_code), format)}
        />
      ))}

      {own && (
        <WorkflowVersionsCard
          client={client} scope={scope} workflowId={workflow.id} rowVersion={workflow.row_version} canRestore={writable}
          refreshKey={`${workflow.row_version}:${workflow.updated_at}:${refresh}`} onRestored={reload}
        />
      )}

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
