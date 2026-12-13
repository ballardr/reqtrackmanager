/**
 * Module: modules/workflow_capture/WorkflowComparePage
 *
 * Two to four workflows, or versions of workflows, side by side
 * (`/projects/:projectId/modules/workflow_capture/compare?reading=<workflow id>[:<version id>]&reading=...`): purpose,
 * description, the BPMN and Blueprint views (as pictures), steps and the Pain Points linked to each.
 *
 * Responsibilities:
 * - Choose up to four workflows of the project and, for each, the version to read (the one in use unless chosen).
 * - Show each reading read-only, from the same reads the workflow page makes.
 * - Download a view as an SVG or PNG picture.
 *
 * Design decisions:
 * - Read-only: nothing here changes a workflow; each heading links to the workflow's own page.
 * - The readings load independently, so one the viewer cannot read says so without blanking the others.
 * - The first reading is the baseline the others are read against, with no meaning beyond the order.
 * - The Pain Points are the workflow's own links (`linked-records`), whichever version is read.
 *
 * External dependencies: the module's API, `DetailCard`, `LabeledSelect`, `bpmnExport` for downloads.
 */
import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { ActionMenu } from "../../components/ActionMenu";
import { BackLink } from "../../components/BackLink";
import { Badge } from "../../components/Badge";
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
  VERSION_EVENT_LABEL, VIEW_KIND_LABEL, WORKFLOW_STATUS_LABEL, WORKFLOW_STATUS_TONE, type RelatedRecord, type Workflow,
  type WorkflowContent, type WorkflowDetail, type WorkflowVersion,
} from "./types";
import { MAX_READINGS, parseReading, readingText, type Reading } from "./readings";
import { useWorkflowCode } from "./useWorkflowCode";

/** The Pain Points are what a comparison reads linked records by. */
const COMPARED_TYPE = "pain_point";

/** A drawn view as the server's picture; nothing is shown while it loads or where it cannot be made. */
function ViewPicture({
  client, scope, workflowId, view, revision, versionId,
}: { client: WorkflowApi; scope: WorkflowScope; workflowId: string; view: DrawnView; revision: number; versionId: string | null }) {
  const [address, setAddress] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    let url: string | null = null;
    client.viewFile(scope, workflowId, view, "svg", undefined, versionId ?? undefined)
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
  }, [client, scope, workflowId, view, revision, versionId]);
  if (!address) return null;
  return <img src={address} alt={`${VIEW_KIND_LABEL[view]} view`} style={{ maxWidth: "100%", height: "auto" }} />;
}

/** The views of a reading that are shown, as pictures with a download, and its steps in order. */
function CompareViews({
  client, scope, workflow, content, versionId,
}: { client: WorkflowApi; scope: WorkflowScope; workflow: WorkflowDetail; content: WorkflowContent; versionId: string | null }) {
  const code = useWorkflowCode(workflow.organization_id);
  const { download } = useViewDownload(client, scope, workflow.id, undefined);
  const steps = outlineOrder(content);
  const drawn = (["bpmn", "blueprint"] as const).filter((view) => !workflow.hidden_views.includes(view) && steps.length > 0);
  return (
    <>
      {drawn.map((view) => (
        <DetailCard
          key={view} heading={VIEW_KIND_LABEL[view]} context={`of ${code(workflow.unique_code)}`}
          action={versionId ? undefined : (
            <ActionMenu
              triggerLabel={`View actions for ${code(workflow.unique_code)} ${VIEW_KIND_LABEL[view]}`}
              items={exportItems((format: ExportFormat) => void download(view, code(workflow.unique_code), workflow.title, format), undefined, undefined, ["svg", "png"])}
            />
          )}
        >
          <ViewPicture client={client} scope={scope} workflowId={workflow.id} view={view} revision={workflow.row_version} versionId={versionId} />
        </DetailCard>
      ))}
      <DetailCard heading="Steps" context={`of ${code(workflow.unique_code)}`}>
        {steps.length === 0 ? (
          <p className="text-muted" style={{ margin: 0 }}>This workflow has no steps.</p>
        ) : (
          <ol className="stack" style={{ gap: "var(--space-1)", margin: 0, paddingLeft: "var(--space-4)", listStyle: "none" }} aria-label={`Steps of ${code(workflow.unique_code)}`}>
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

/** The Pain Points linked to a reading, each with the step it is on. */
function LinkedPainPoints({ records }: { records: RelatedRecord[] }) {
  if (records.length === 0) return <p className="text-muted" style={{ margin: 0 }}>No Pain Points are linked.</p>;
  return (
    <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label="Linked Pain Points">
      {records.map((record) => (
        <ItemRow as="li" key={`${record.id}-${record.on_step?.id ?? ""}`} data-stress-row>
          <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
            <ScopedRecordCode record={{ unique_code: record.code, organization_id: record.organization_id, from_project_code: record.from_project_code }} />
            <CellText lines={2}>{record.on_step ? `${record.title} · ${record.on_step.unique_code} ${record.on_step.name}` : record.title}</CellText>
          </span>
        </ItemRow>
      ))}
    </ul>
  );
}

/**
 * One reading of the comparison.
 *
 * @param client The module's API.
 * @param projectId The project of the workflow.
 * @param reading The workflow and, optionally, the version read.
 * @param position The reading's place, for its group name.
 * @param onVersion Chooses another version of the workflow (null: the one in use).
 */
export function CompareColumn({
  client, projectId, reading, position, onVersion,
}: { client: WorkflowApi; projectId: string; reading: Reading; position: number; onVersion: (versionId: string | null) => void }) {
  const scope = useMemo<WorkflowScope>(() => ({ kind: "project", projectId }), [projectId]);
  const [workflow, setWorkflow] = useState<WorkflowDetail | null>(null);
  const [versions, setVersions] = useState<WorkflowVersion[]>([]);
  const [chosen, setChosen] = useState<{ id: string; title: string; purpose: string; description: string; content: WorkflowContent } | null>(null);
  const [painPoints, setPainPoints] = useState<RelatedRecord[]>([]);
  const [error, setError] = useState<string | null>(null);
  const code = useWorkflowCode(workflow?.organization_id);

  useEffect(() => {
    let live = true;
    Promise.all([
      client.get(scope, reading.workflowId),
      client.versions(scope, reading.workflowId).catch(() => [] as WorkflowVersion[]),
      client.linkedRecords(projectId, reading.workflowId, COMPARED_TYPE).catch(() => null),
    ])
      .then(([found, kept, linked]) => {
        if (!live) return;
        setWorkflow(found);
        setVersions(kept);
        setPainPoints(linked?.records ?? []);
        setError(null);
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "This workflow could not be found, or you do not have access to it."));
      });
    return () => { live = false; };
  }, [client, scope, projectId, reading.workflowId]);

  useEffect(() => {
    let live = true;
    if (!reading.versionId) return undefined;
    client.version(scope, reading.workflowId, reading.versionId)
      .then((version) => {
        if (live) setChosen(version);
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "This version could not be read."));
      });
    return () => { live = false; };
  }, [client, scope, reading.workflowId, reading.versionId]);

  if (error) return <p className="text-muted" style={{ margin: 0 }}>{error}</p>;
  const version = reading.versionId && chosen?.id === reading.versionId ? chosen : null;
  if (workflow === null || (reading.versionId && version === null)) return <Spinner />;
  const read = version ?? workflow;
  const content = version ? version.content : workflow.content;
  const versionLabel = (kept: WorkflowVersion) => (
    `Version ${kept.version_no}${kept.is_served ? " (in use)" : ""} · ${VERSION_EVENT_LABEL[kept.event]}`
  );
  return (
    <div role="group" className="stack" aria-label={`Reading ${position}: ${code(workflow.unique_code)} ${read.title}`} style={{ minWidth: 0 }}>
      <DetailCard
        context={`of ${code(workflow.unique_code)}`}
        title={<Link to={`/projects/${workflow.project_id ?? projectId}/modules/workflow_capture/${workflow.id}`}>
          <CellText lines={2}>{`${code(workflow.unique_code)} ${read.title}`}</CellText>
        </Link>}
        action={<Badge tone={WORKFLOW_STATUS_TONE[workflow.status]}>{WORKFLOW_STATUS_LABEL[workflow.status]}</Badge>}
      >
        {versions.length > 0 && (
          <LabeledSelect
            label="Version" help={WORKFLOW_HELP.compareVersion} placeholder="The one in use" value={reading.versionId ?? ""}
            onChange={(value) => onVersion(value || null)}
            options={versions.map((kept) => ({ value: kept.id, label: versionLabel(kept) }))}
          />
        )}
        {read.purpose && <RecordField markdown label="Purpose" value={read.purpose} />}
        {read.description && <MarkdownView text={read.description} />}
        {!read.purpose && !read.description && <p className="text-muted" style={{ margin: 0 }}>No purpose or description is recorded.</p>}
        <p style={{ margin: 0 }}>{`${content.steps.length} ${content.steps.length === 1 ? "step" : "steps"}.`}</p>
      </DetailCard>
      <CompareViews client={client} scope={scope} workflow={workflow} content={content} versionId={reading.versionId} />
      <DetailCard heading="Pain Points" context={`of ${code(workflow.unique_code)}`} help={WORKFLOW_HELP.compareLinked}>
        <LinkedPainPoints records={painPoints} />
      </DetailCard>
    </div>
  );
}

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

  const readings = params.getAll("reading").map(parseReading)
    .filter((reading, at, all) => workflows.some((w) => w.id === reading.workflowId)
      && all.findIndex((other) => other.workflowId === reading.workflowId) === at)
    .slice(0, MAX_READINGS);
  const write = (next: Reading[]) => {
    const changed = new URLSearchParams(params);
    changed.delete("reading");
    for (const reading of next) changed.append("reading", readingText(reading));
    setParams(changed, { replace: true });
  };
  const toggle = (id: string, on: boolean) => write(on ? [...readings, { workflowId: id, versionId: null }] : readings.filter((r) => r.workflowId !== id));
  const chooseVersion = (id: string, versionId: string | null) => write(readings.map((r) => (r.workflowId === id ? { ...r, versionId } : r)));

  return (
    <div className="stack">
      <BackLink to={`/projects/${projectId}/modules/workflow_capture`} label="Workflows" />
      <PageTitle title="Compare workflows" />
      <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0, minWidth: 0, gap: "var(--space-1)" }}>
        <legend style={{ padding: 0 }}><FieldCaption label="Workflows" help={WORKFLOW_HELP.compareReadings} /></legend>
        {workflows.length === 0 ? (
          <p className="text-muted" style={{ margin: 0 }}>This project has no workflows.</p>
        ) : workflows.map((w) => {
          const on = readings.some((r) => r.workflowId === w.id);
          return (
            <CheckboxField
              key={w.id} helpNotNeeded label={`${code(w.unique_code)} ${w.title}`} checked={on}
              disabled={!on && readings.length >= MAX_READINGS} onChange={(next) => toggle(w.id, next)}
            />
          );
        })}
      </fieldset>
      {readings.length < 2 ? (
        <p className="text-muted">Choose two to four workflows to compare them.</p>
      ) : (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 22rem), 1fr))", gap: "var(--space-4)", alignItems: "start" }}>
          {readings.map((reading, at) => (
            <CompareColumn
              key={reading.workflowId} client={client} projectId={projectId} reading={reading} position={at + 1}
              onVersion={(versionId) => chooseVersion(reading.workflowId, versionId)}
            />
          ))}
        </div>
      )}
    </div>
  );
}
