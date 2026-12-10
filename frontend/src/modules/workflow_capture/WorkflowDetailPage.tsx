/**
 * Module: modules/workflow_capture/WorkflowDetailPage
 *
 * One workflow as a routed page, for a project (`/projects/:projectId/modules/workflow_capture/:workflowId`) or the
 * organisation (`/orgs/:organizationId/modules/workflow_capture/workflows/:workflowId`): its summary (state, purpose,
 * description, owner) in a Details tab, a tab for each view of its steps (Outline, BPMN, Service blueprint) and a
 * Configuration tab (views, pools, lanes, areas, stages); its versions sit beside the title and its attachments below; in
 * a project also its tags, places, links, history and comments. `?step=<id>` opens and marks one step in the outline;
 * `?view=draft|active` chooses the content shown while a revision is pending; `?tab=<tab>` chooses the tab (without it the
 * page opens on the tab the person last used for this workflow, else Details) and `?from=<workflow id>` offers the way
 * back to a caller.
 *
 * Responsibilities:
 * - Edit and delete the workflow, check its flow, and give the three views one edited content and one save (`useWorkflowEditor`,
 *   `useContentSaving`).
 * - Show a tab for each view the workflow does not hide, between Details and Configuration, and remember the person's tab.
 * - Publish a project's workflow to the organisation, and name where each side of a publish came from.
 * - Derive a proposal, adopt it as the current workflow, list a workflow's proposals, link a proposal to what it addresses
 *   (`RelatedRecordsPanel`) and open the comparison page.
 *
 * Design decisions:
 * - The views change one content, so a step added in one tab is in the others at once; Save and Undo and the flow check
 *   button are the page's, above the tabs; a refused activation opens the flow check list, so what stopped it is in sight on every tab.
 * - An organisation's workflow opened from a project is read-only (the server serves no project write for it) and shows no
 *   versions.
 * - The active version served during a revision is never edited: the controls apply to the draft.
 * - A workflow in review can be changed and stays in review. Where the review is guarded, it is marked "Changed since
 *   submission".
 * - Every control follows what the viewer may do; the server checks each change again.
 * - An active workflow the flow check no longer passes is marked "No longer valid"; it stays active.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";

import type { FileAsset } from "../../api/types";
import { ArtefactLinksPanel } from "../../components/ArtefactLinksPanel";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DetailCard } from "../../components/DetailCard";
import { DetailLayout } from "../../components/DetailLayout";
import { EditHistoryButtons } from "../../components/EditHistoryButtons";
import { FileAttachmentList } from "../../components/FileAttachmentList";
import { InlineMessage } from "../../components/InlineMessage";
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
import { Tabs, tabPanelProps } from "../../components/Tabs";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useApprovalStatus } from "../../hooks/useApprovalStatus";
import { useRecordOwnerCode } from "../../hooks/useOrganizationCode";
import { orgResourcesPath } from "../orgResources";
import { AdoptDialog } from "./AdoptDialog";
import { BlueprintView } from "./BlueprintView";
import { BpmnView } from "./BpmnView";
import { DeriveProposalDialog } from "./DeriveProposalDialog";
import { proposalsTab } from "./proposalsTab";
import { RelatedRecordsPanel } from "./RelatedRecordsPanel";
import { useWorkflowCode } from "./useWorkflowCode";
import { workflowApi, type WorkflowApi, type WorkflowScope } from "./api";
import { useViewDownload, type ExportFormat } from "./bpmnExport";
import { ReturnToCaller } from "./CallParts";
import { mayEditContent, NO_RIGHTS, ownedWorkflowPath } from "./contentEditor";
import { ContentSaveControls, ContentSaveNotices } from "./ContentSaving";
import { FlowCheckButton } from "./FlowCheckButton";
import { WORKFLOW_HELP } from "./help";
import { resolveContent } from "./outline";
import { readRememberedTab, writeRememberedTab } from "./rememberedTab";
import { PublishDialog } from "./PublishDialog";
import { ORG_WORKFLOWS_SECTION_KEY } from "./sections";
import {
  PERSPECTIVE_LABEL, VIEW_KIND_LABEL, VIEW_KINDS, codeRecord, type Capabilities, type FlowProblem, type RevisionView, type ViewKind,
  type WorkflowDetail, type WorkflowValues,
} from "./types";
import { useConfirmedDelete } from "./useConfirmedDelete";
import { useContentSaving } from "./useContentSaving";
import { useFlowCheck } from "./useFlowCheck";
import { useWorkflowEditor } from "./useWorkflowEditor";
import { useWorkflowLifecycle } from "./useWorkflowLifecycle";
import { type ViewSelection } from "./viewSelection";
import { WorkflowFormModal } from "./WorkflowFormModal";
import { WorkflowOutline } from "./WorkflowOutline";
import { WorkflowSettingsPanel } from "./WorkflowSettingsPanel";
import { WorkflowRefLink } from "./WorkflowRefLink";
import { WorkflowVersionSwitcher } from "./WorkflowVersionSwitcher";

/** A tab of the page: Details, one of the views, or Configuration. */
type PageTab = "details" | ViewKind | "configuration";

const PAGE_TAB_LABEL: Record<PageTab, string> = { details: "Details", ...VIEW_KIND_LABEL, configuration: "Configuration" };

/**
 * The page of one workflow. Each workflow gets its own state, so moving to a workflow it calls (or back to its caller)
 * never shows the previous workflow's content, edits or save status.
 *
 * @param client The API to use; defaults to the live one (a story injects its own).
 * @param autoSaveDelayMs How long editing must pause before an automatic save (a story shortens it).
 */
export function WorkflowDetailPage(props: { client?: WorkflowApi; autoSaveDelayMs?: number }) {
  const { workflowId = "" } = useParams<{ workflowId: string }>();
  return <WorkflowDetailBody key={workflowId} {...props} />;
}

/** @param client The API to use. @param autoSaveDelayMs How long editing must pause before an automatic save. */
function WorkflowDetailBody({ client = workflowApi, autoSaveDelayMs }: { client?: WorkflowApi; autoSaveDelayMs?: number }) {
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
  const [form, setForm] = useState<"workflow" | "publish" | "derive" | "adopt" | "related" | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [lastStep, setLastStep] = useState<string | null>(null);
  const [selection, setSelection] = useState<ViewSelection | null>(null);
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [loadError, setLoadError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [stored, setStored] = useState(0);
  const reload = useCallback(() => setRefresh((n) => n + 1), []);
  const ownerCode = useRecordOwnerCode(workflow ? codeRecord(workflow) : {});
  const code = useWorkflowCode(workflow?.organization_id);
  const deletion = useConfirmedDelete(workflow?.organization_id);
  const { download, downloading } = useViewDownload(client, scope, workflowId, view);
  // A change is possible only through the workflow's own owner: a project cannot change the organisation's workflow.
  const own = workflow !== null && (scope.kind === "org" || workflow.project_id !== null);
  const canManage = capabilities.manage_workflows;
  const writable = own && canManage;
  // The served version shown during a revision is a kept copy, so nothing of it is changed.
  const showingDraft = workflow?.revision?.showing !== "active";
  const editsStructure = writable && showingDraft;
  const editsContent = workflow !== null && mayEditContent(scope, workflow, capabilities);
  const approval = useApprovalStatus(
    own ? (projectId ? { projectId } : { organizationId: organizationId ?? "" }) : null, "workflow", workflow?.id,
    workflow?.status,
  );
  const flow = useFlowCheck(client, scope, workflow, view, refresh + stored);
  const [flowOpen, setFlowOpen] = useState(false);
  const { refused: showRefusal } = flow;
  const refusedByFlowCheck = useCallback((problems: FlowProblem[]) => {
    showRefusal(problems);
    setFlowOpen(true);
  }, [showRefusal]);
  const states = useWorkflowLifecycle({
    workflow, client, scope, own, canManage, approval, onChanged: reload, onInvalid: refusedByFlowCheck,
  });

  /** Reads the workflow again into the page, for the editor after a save. */
  const readAgain = useCallback(async () => {
    const found = await client.get(scope, workflowId, view);
    setWorkflow(found);
    setStored((n) => n + 1);
    return found;
  }, [client, scope, workflowId, view]);
  const editor = useWorkflowEditor(client, scope, workflow, editsContent, readAgain);
  const saving = useContentSaving(editor, autoSaveDelayMs);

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

  const hidden = editor.model?.hidden_views ?? workflow?.content.hidden_views ?? [];
  const views = VIEW_KINDS.filter((k) => !hidden.includes(k));
  const tabs: PageTab[] = ["details", ...views, "configuration"];
  const chosen = (key: string | null) => tabs.find((k) => k === key);
  // The address wins, then a step to show, then the tab the person last used here, then Details.
  const tab: PageTab = chosen(params.get("tab")) ?? (params.get("step") ? chosen("outline") : undefined)
    ?? chosen(user ? readRememberedTab(user.id, workflowId) : null) ?? "details";

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (workflow === null) return <Spinner />;

  const content = editor.model ?? resolveContent(workflow.content);
  const upload = async (file: File): Promise<FileAsset> => {
    const asset = await client.uploadFile(scope, workflow.id, file);
    setFiles((prev) => [...prev, asset]);
    return asset;
  };
  const handler = content.steps.find((s) => s.id === workflow.default_failure_step_id);
  const stepFilters = new URLSearchParams({ workflow_id: workflow.id }).toString();
  const from = params.get("from");
  const caller = content.used_by.callers.find((c) => c.workflow_id === from);
  const publishable = own && capabilities.publish_workflows && projectId !== undefined;
  // A proposal is made where the page is (a project's, or the organisation's), from any workflow the viewer can read.
  const derivable = capabilities.manage_workflows && capabilities.manage_steps;
  const comparePath = projectId === undefined ? undefined
    : workflow.perspective === "proposed" && workflow.derived_from && !workflow.derived_from.locked
      ? `/projects/${projectId}/modules/workflow_capture/compare?proposal=${workflow.id}&current=${workflow.derived_from.id}`
      : workflow.proposals.length > 0
        ? `/projects/${projectId}/modules/workflow_capture/compare?current=${workflow.id}&proposal=${workflow.proposals[0].id}`
        : undefined;
  const proposalSteps = workflow.content.steps.map((s) => ({ id: s.id, unique_code: s.unique_code, name: s.name }));
  const back = scope.kind === "project"
    ? { to: `/projects/${scope.projectId}/modules/workflow_capture`, label: "Workflows" }
    : { to: orgResourcesPath(scope.organizationId, ORG_WORKFLOWS_SECTION_KEY), label: "Workflows" };

  const showView = (next: RevisionView) => {
    const changed = new URLSearchParams(params);
    changed.set("view", next);
    setParams(changed, { replace: true });
  };
  const showTab = (next: PageTab) => {
    const changed = new URLSearchParams(params);
    changed.set("tab", next);
    setParams(changed, { replace: true });
    if (user) writeRememberedTab(user.id, workflowId, next);
  };

  const openStep = params.get("step");
  const showStep = (stepId: string | null) => {
    const changed = new URLSearchParams(params);
    if (stepId) {
      changed.set("step", stepId);
      if (views.includes("outline")) changed.set("tab", "outline");
    } else {
      changed.delete("step");
      // A step address chose Outline without naming it; closing the step keeps the tab the page is on.
      if (!changed.get("tab")) changed.set("tab", tab);
    }
    setLastStep(stepId ?? openStep);
    setParams(changed, { replace: true });
  };
  const openForm = (next: "workflow" | "publish" | "derive" | "adopt" | "related") => {
    setFormError(null);
    setForm(next);
  };
  const compare = comparePath === undefined ? undefined : {
    label: workflow.perspective === "proposed" ? "Compare with current" : "Compare with proposals",
    onSelect: () => navigate(comparePath),
  };
  const proposals = proposalsTab({
    proposals: workflow.proposals, scope, compare, onDerive: derivable ? () => openForm("derive") : undefined,
  });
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
  const deletable = editsStructure && workflow.status === "draft" && !workflow.revision;
  const askDelete = () => deletion.ask({
    title: "Delete this workflow?", confirmLabel: "Delete workflow", done: "Workflow deleted.",
    message: `${code(workflow.unique_code)} is removed with its steps, versions and attachments.`,
    run: (deleteLinks) => client.remove(scope, workflow.id, deleteLinks),
    after: () => navigate(back.to),
  });
  const changeNotice = !editsContent ? null
    : workflow.status === "active" ? "A change to the content starts a draft revision; the active version stays in use until the revision is activated."
      : workflow.status === "in_review"
        ? workflow.review_guarded
          ? "This workflow is in review. A change is part of the review and marks it as changed since submission; where a separate approver is required, whoever changes it cannot approve it."
          : "This workflow is in review. A change is part of the review: it is approved as changed."
        : null;
  const exportView = (view: "bpmn" | "blueprint") => (format: ExportFormat) =>
    void download(view, code(workflow.unique_code), workflow.title, format);
  const editing = editsContent ? { editor, client, workflowId: workflow.id } : undefined;

  return (
    <DetailLayout
      record={projectId ? { projectId, artefactType: "workflow", artefactId: workflow.id } : undefined}
      pictures={{ files, upload: writable ? upload : undefined }}
      activity={projectId ? <RecordActivity projectId={projectId} artefactType="workflow" artefactId={workflow.id} refreshToken={recordActivityKey(workflow)} /> : undefined}
      aside={<ArtefactLinksPanel projectId={projectId} artefactType="workflow" artefactId={workflow.id} />}
      extraTabs={proposals ? [proposals] : []}
    >
      <RecordHeader
        recordLabel="Workflow"
        title={workflow.title}
        code={workflow.unique_code}
        codeOwner={ownerCode}
        back={back}
        returnTo={caller && <ReturnToCaller caller={caller} scope={scope} />}
        titleAddon={own && (
          <WorkflowVersionSwitcher
            client={client} scope={scope} workflowId={workflow.id} rowVersion={workflow.row_version} canRestore={writable}
            refreshKey={`${workflow.row_version}:${workflow.updated_at}:${refresh}`} revision={workflow.revision}
            onShow={showView} onDiscard={states.discardRevision} onRestored={reload}
          />
        )}
        approval={approval.status}
        lifecycle={states.lifecycle}
        onEdit={editsStructure ? () => openForm("workflow") : undefined}
        actions={[
          ...states.menuRows,
          derivable && { label: "Derive proposal", onSelect: () => openForm("derive") },
          workflow.can_adopt && { label: "Adopt as current", onSelect: () => openForm("adopt") },
          projectId !== undefined && own && workflow.perspective === "proposed" && { label: "Related records", onSelect: () => openForm("related") },
          compare && { label: compare.label, onSelect: compare.onSelect },
          publishable && { label: "Publish to organisation", onSelect: () => openForm("publish") },
          deletable && { label: "Delete workflow", danger: true, onSelect: askDelete },
        ]}
        badges={
          <>
            {workflow.revision && <Badge tone="warning">Revision pending</Badge>}
            {workflow.revision?.showing === "active" && <Badge tone="muted">{`Showing version ${workflow.revision.active_version_no}`}</Badge>}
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

      <ContentSaveNotices saving={saving} codeOf={code} onReload={() => setSelection(null)} />
      <div className="row" role="toolbar" aria-label="Workflow content tools" style={{ gap: "var(--space-2)", flexWrap: "wrap", alignItems: "center" }}>
        <FlowCheckButton
          result={flow.result} codeOf={code} open={flowOpen} onOpenChange={setFlowOpen} onCheck={() => void flow.run()}
          onOpenStep={showStep}
        />
        {editsContent && (
          <>
            <ContentSaveControls saving={saving} dirty={editor.dirty} busy={editor.saving} />
            <EditHistoryButtons editable canUndo={editor.canUndo} canRedo={editor.canRedo} undo={editor.undo} redo={editor.redo} />
          </>
        )}
      </div>
      <Tabs idPrefix="workflow-views" tabs={tabs.map((key) => ({ key, label: PAGE_TAB_LABEL[key] }))} active={tab} onChange={showTab} />

      {tab === "details" && (
        <div className="stack" {...tabPanelProps("workflow-views", "details")}>
        <DetailCard>
          {workflow.purpose && <RecordField markdown label="Purpose" value={workflow.purpose} />}
          {workflow.description && <MarkdownView text={workflow.description} />}
          {workflow.default_failure_description && (
            <RecordField markdown label="Default failure mode" value={workflow.default_failure_description} />
          )}
          <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
            <RecordFieldGroup help={WORKFLOW_HELP.owner} label="Owner"><PrincipalBadge principal={workflow.owner} /></RecordFieldGroup>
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

        </div>
      )}

      {tab === "outline" && (
        <div className="stack" {...tabPanelProps("workflow-views", "outline")}>
          <WorkflowOutline
            content={content} scope={scope} projectId={projectId} editing={editing} context={`of ${code(workflow.unique_code)}`}
            highlightStepId={openStep ?? lastStep} openStepId={openStep} onOpenStep={showStep}
            menu={(
              <ListActionsMenu>
                <ListActions
                  {...(scope.kind === "project" ? { projectId: scope.projectId } : { organizationId: scope.organizationId })}
                  recordType="workflow_step" filters={stepFilters} onImported={reload}
                />
              </ListActionsMenu>
            )}
          />
        </div>
      )}
      {tab === "configuration" && (
        <div {...tabPanelProps("workflow-views", "configuration")}>
          <DetailCard heading="Configuration">
            <WorkflowSettingsPanel
              content={content} editor={editor} editable={editsContent} client={client} scope={scope} workflow={workflow}
              context={`of ${code(workflow.unique_code)}`}
              onViewsChanged={reload} onEditWorkflow={editsStructure ? () => openForm("workflow") : undefined}
            />
          </DetailCard>
        </div>
      )}
      {tab === "bpmn" && (
        <div {...tabPanelProps("workflow-views", "bpmn")}>
          <BpmnView
            content={content} editor={editor} editable={editsContent} client={client} scope={scope} workflow={workflow}
            projectId={projectId} codeOf={code} selection={selection} onSelect={setSelection} dirty={editor.dirty}
            requestedStepId={openStep} onRequestClosed={() => showStep(null)}
            downloading={downloading} onExport={exportView("bpmn")} context={`of ${code(workflow.unique_code)}`}
          />
        </div>
      )}
      {tab === "blueprint" && (
        <div {...tabPanelProps("workflow-views", "blueprint")}>
          <BlueprintView
            content={content} editor={editor} editable={editsContent} client={client} scope={scope} workflow={workflow}
            revision={view} projectId={projectId} codeOf={code} selection={selection} onSelect={setSelection} dirty={editor.dirty}
            requestedStepId={openStep} onRequestClosed={() => showStep(null)}
            downloading={downloading} onExport={exportView("blueprint")} context={`of ${code(workflow.unique_code)}`}
          />
        </div>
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
