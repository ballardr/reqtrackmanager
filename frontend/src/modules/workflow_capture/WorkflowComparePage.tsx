/**
 * Module: modules/workflow_capture/WorkflowComparePage
 *
 * A current workflow beside one or more proposals (`/projects/:projectId/modules/workflow_capture/compare?current=<id>&proposal=<id>&proposal=<id>`):
 * purpose, description, the BPMN and Blueprint views (as pictures), steps and the Pain Points linked to each.
 *
 * Responsibilities:
 * - Choose the current workflow and the proposals from the project's lists, defaulting the current one to the first
 *   proposal's source.
 * - Show each side read-only, from the same reads the workflow page makes.
 * - Download a view as an SVG or PNG picture.
 *
 * Design decisions:
 * - Read-only: nothing here changes either workflow; each heading links to the workflow's own page.
 * - The two sides load independently, so a side the viewer cannot read says so without blanking the other.
 * - The Pain Points are the workflow's own links (`linked-records`), so a proposal shows the ones it was linked to.
 *
 * External dependencies: the module's API, `DetailCard`, `LabeledSelect`, `bpmnExport` for downloads.
 */
import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { ActionMenu } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { BackLink } from "../../components/BackLink";
import { CellText } from "../../components/CellText";
import { DetailCard } from "../../components/DetailCard";
import { FieldCaption } from "../../components/FieldHelp";
import { CheckboxField } from "../../components/FormFields";
import { ItemRow } from "../../components/ItemRow";
import { LabeledSelect } from "../../components/LabeledSelect";
import { MarkdownView } from "../../components/MarkdownView";
import { PageTitle } from "../../components/PageTitle";
import { RecordField } from "../../components/RecordDetailParts";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { workflowApi, type WorkflowApi, type WorkflowScope } from "./api";
import { exportItems, useViewDownload, type DrawnView, type ExportFormat } from "./bpmnExport";
import { outlineOrder } from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import {
  PERSPECTIVE_LABEL, VIEW_KIND_LABEL, WORKFLOW_STATUS_LABEL, WORKFLOW_STATUS_TONE, type RelatedRecord, type Workflow,
  type WorkflowDetail,
} from "./types";
import { useWorkflowCode } from "./useWorkflowCode";

/** The Pain Points are what a proposal is compared on, so they are the type read for each side. */
const COMPARED_TYPE = "pain_point";

/** A drawn view as the server's picture; nothing is shown while it loads or where it cannot be made. */
function ViewPicture({
  client, scope, workflowId, view, revision,
}: { client: WorkflowApi; scope: WorkflowScope; workflowId: string; view: DrawnView; revision: number }) {
  const [address, setAddress] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    let url: string | null = null;
    client.viewFile(scope, workflowId, view, "svg")
      .then((blob) => {
        if (!live) return;
        url = URL.createObjectURL(blob);
        setAddress(url);
      })
      .catch(() => undefined);
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [client, scope, workflowId, view, revision]);
  if (!address) return null;
  return <img src={address} alt={`${VIEW_KIND_LABEL[view]} view`} style={{ maxWidth: "100%", height: "auto" }} />;
}

/** The views of a side that are shown, as pictures with a download, and its steps in order. */
function CompareViews({
  client, scope, workflow,
}: { client: WorkflowApi; scope: WorkflowScope; workflow: WorkflowDetail }) {
  const code = useWorkflowCode(workflow.organization_id);
  const { download } = useViewDownload(client, scope, workflow.id, undefined);
  const steps = outlineOrder(workflow.content);
  const drawn = (["bpmn", "blueprint"] as const).filter((view) => !workflow.hidden_views.includes(view) && steps.length > 0);
  return (
    <>
      {drawn.map((view) => (
        <DetailCard
          key={view} heading={VIEW_KIND_LABEL[view]} context={`of ${workflow.unique_code}`}
          action={(
            <ActionMenu
              triggerLabel={`View actions for ${workflow.unique_code} ${VIEW_KIND_LABEL[view]}`}
              items={exportItems((format: ExportFormat) => void download(view, code(workflow.unique_code), workflow.title, format), undefined, undefined, ["svg", "png"])}
            />
          )}
        >
          <ViewPicture client={client} scope={scope} workflowId={workflow.id} view={view} revision={workflow.row_version} />
        </DetailCard>
      ))}
      <DetailCard heading="Steps" context={`of ${workflow.unique_code}`}>
        {steps.length === 0 ? (
          <p className="text-muted" style={{ margin: 0 }}>This workflow has no steps.</p>
        ) : (
          <ol className="stack" style={{ gap: "var(--space-1)", margin: 0, paddingLeft: "var(--space-4)", listStyle: "none" }} aria-label={`Steps of ${workflow.unique_code}`}>
            {steps.map((step) => (
              <li key={step.id} style={{ overflowWrap: "anywhere", paddingInlineStart: `${step.depth * 1.25}rem` }}>
                {`${code(step.unique_code)} ${step.name}${step.lane_name ? ` · ${step.lane_name}` : ""}`}
              </li>
            ))}
          </ol>
        )}
      </DetailCard>
    </>
  );
}

/** The Pain Points linked to a side, each with the step it is on. */
function LinkedPainPoints({ records }: { records: RelatedRecord[] }) {
  if (records.length === 0) return <p className="text-muted" style={{ margin: 0 }}>No Pain Points are linked.</p>;
  return (
    <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label="Linked Pain Points">
      {records.map((record) => (
        <ItemRow as="li" key={record.id} data-stress-row>
          <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
            <ScopedRecordCode record={{ unique_code: record.code, organization_id: record.organization_id, from_project_code: record.from_project_code }} />
            <CellText lines={2}>{record.on_step ? `${record.title} · ${record.on_step.unique_code} ${record.on_step.name}` : record.title}</CellText>
          </span>
        </ItemRow>
      ))}
    </ul>
  );
}

/** One side of the comparison. */
export function CompareColumn({
  client, projectId, workflowId, side,
}: { client: WorkflowApi; projectId: string; workflowId: string; side: string }) {
  const scope = useMemo<WorkflowScope>(() => ({ kind: "project", projectId }), [projectId]);
  const [workflow, setWorkflow] = useState<WorkflowDetail | null>(null);
  const [painPoints, setPainPoints] = useState<RelatedRecord[]>([]);
  const [error, setError] = useState<string | null>(null);
  const code = useWorkflowCode(workflow?.organization_id);

  useEffect(() => {
    let live = true;
    Promise.all([client.get(scope, workflowId), client.linkedRecords(projectId, workflowId, COMPARED_TYPE).catch(() => null)])
      .then(([found, linked]) => {
        if (!live) return;
        setWorkflow(found);
        setPainPoints(linked?.records ?? []);
        setError(null);
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "This workflow could not be found, or you do not have access to it."));
      });
    return () => { live = false; };
  }, [client, scope, projectId, workflowId]);

  if (error) return <p className="text-muted" style={{ margin: 0 }}>{error}</p>;
  if (workflow === null) return <Spinner />;
  return (
    <div role="group" className="stack" aria-label={`${side}: ${workflow.unique_code} ${workflow.title}`} style={{ minWidth: 0 }}>
      <DetailCard
        context={`of ${workflow.unique_code}`}
        title={<Link to={`/projects/${workflow.project_id ?? projectId}/modules/workflow_capture/${workflow.id}`}>
          <CellText lines={2}>{`${code(workflow.unique_code)} ${workflow.title}`}</CellText>
        </Link>}
        action={(
          <span className="row" style={{ gap: "var(--space-1)", flexWrap: "wrap" }}>
            <Badge tone={WORKFLOW_STATUS_TONE[workflow.status]}>{WORKFLOW_STATUS_LABEL[workflow.status]}</Badge>
            <Badge tone="muted">{PERSPECTIVE_LABEL[workflow.perspective]}</Badge>
          </span>
        )}
      >
        {workflow.purpose && <RecordField markdown label="Purpose" value={workflow.purpose} />}
        {workflow.description && <MarkdownView text={workflow.description} />}
        {!workflow.purpose && !workflow.description && <p className="text-muted" style={{ margin: 0 }}>No purpose or description is recorded.</p>}
        <p style={{ margin: 0 }}>{`${workflow.step_count} ${workflow.step_count === 1 ? "step" : "steps"}.`}</p>
      </DetailCard>
      <CompareViews client={client} scope={scope} workflow={workflow} />
      <DetailCard heading="Pain Points" context={`of ${workflow.unique_code}`} help={WORKFLOW_HELP.compareLinked}>
        <LinkedPainPoints records={painPoints} />
      </DetailCard>
    </div>
  );
}

const optionOf = (workflow: Workflow, codeOf: (code: string) => string) => ({
  value: workflow.id, label: `${codeOf(workflow.unique_code)} ${workflow.title}`,
});

/** @param client The API to use; defaults to the live one (a story injects its own). */
export function WorkflowComparePage({ client = workflowApi }: { client?: WorkflowApi }) {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const [params, setParams] = useSearchParams();
  const [workflows, setWorkflows] = useState<Workflow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const code = useWorkflowCode(null);

  useEffect(() => {
    let live = true;
    client.list({ kind: "project", projectId }, { include_archived: true })
      .then((found) => {
        if (live) setWorkflows(found.filter((w) => w.project_id === projectId));
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "The workflows could not be loaded."));
      });
    return () => { live = false; };
  }, [client, projectId]);

  if (error) return <p className="text-muted">{error}</p>;
  if (workflows === null) return <Spinner />;

  const proposalIds = params.getAll("proposal").filter((id) => workflows.some((w) => w.id === id));
  const currentId = params.get("current") ?? workflows.find((w) => w.id === proposalIds[0])?.derived_from?.id ?? "";
  const currents = workflows.filter((w) => w.perspective === "current" || w.id === currentId);
  const proposals = workflows.filter((w) => w.perspective === "proposed" || proposalIds.includes(w.id));
  const chooseCurrent = (value: string) => {
    const changed = new URLSearchParams(params);
    if (value) changed.set("current", value);
    else changed.delete("current");
    setParams(changed, { replace: true });
  };
  const toggleProposal = (id: string, on: boolean) => {
    const changed = new URLSearchParams(params);
    changed.delete("proposal");
    // The current workflow keeps what it defaulted to, so unticking the first proposal does not change it.
    if (currentId) changed.set("current", currentId);
    for (const kept of on ? [...proposalIds, id] : proposalIds.filter((other) => other !== id)) changed.append("proposal", kept);
    setParams(changed, { replace: true });
  };

  return (
    <div className="stack">
      <BackLink to={`/projects/${projectId}/modules/workflow_capture`} label="Workflows" />
      <PageTitle title="Compare workflows" />
      <LabeledSelect
        label="Current workflow" help={WORKFLOW_HELP.compareSides} placeholder="Choose a current workflow" value={currentId}
        onChange={chooseCurrent} options={currents.map((w) => optionOf(w, code))}
      />
      <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0, minWidth: 0, gap: "var(--space-1)" }}>
        <legend style={{ padding: 0 }}><FieldCaption label="Proposals" help={WORKFLOW_HELP.compareProposals} /></legend>
        {proposals.length === 0 ? (
          <p className="text-muted" style={{ margin: 0 }}>This project has no proposals.</p>
        ) : proposals.map((w) => (
          <CheckboxField
            key={w.id} helpNotNeeded label={optionOf(w, code).label} checked={proposalIds.includes(w.id)}
            onChange={(on) => toggleProposal(w.id, on)}
          />
        ))}
      </fieldset>
      {!currentId && proposalIds.length === 0 ? (
        <p className="text-muted">Choose a current workflow and at least one proposal to compare them.</p>
      ) : (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 22rem), 1fr))", gap: "var(--space-4)", alignItems: "start" }}>
          {currentId ? <CompareColumn client={client} projectId={projectId} workflowId={currentId} side="Current" /> : <p className="text-muted">No current workflow is chosen.</p>}
          {proposalIds.length === 0 ? <p className="text-muted">No proposal is chosen.</p> : proposalIds.map((id) => (
            <CompareColumn key={id} client={client} projectId={projectId} workflowId={id} side="Proposal" />
          ))}
        </div>
      )}
    </div>
  );
}
