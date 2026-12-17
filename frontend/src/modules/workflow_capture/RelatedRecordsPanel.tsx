/**
 * Module: modules/workflow_capture/RelatedRecordsPanel
 *
 * The records linked to a source workflow and its steps, beside a workflow, with the choice of linking the workflow (or one
 * of its steps) to a Pain Point or Risk it addresses.
 *
 * Responsibilities:
 * - List the source's linked records the viewer may open, by type (Pain Points first), each with the step it is on and
 *   where the workflow already addresses it.
 * - Choose the source: by default the workflow this one replaces, otherwise any workflow of the project.
 * - Make an Addresses link only when a row's action is chosen; opening the panel writes nothing.
 *
 * Design decisions:
 * - A record the viewer cannot open is not listed and not counted, so the panel never discloses that it exists.
 * - A step is chosen once in the panel, not per row, so a run of links to one step is a run of single selections.
 * - Only Pain Points and Risks can be addressed; other kinds are listed for reading.
 *
 * External dependencies: the module's API, `SidePanel`, `ActionMenu`, `ScopedRecordCode`.
 */
import { useEffect, useState } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { CellText } from "../../components/CellText";
import { InlineMessage } from "../../components/InlineMessage";
import { ItemRow } from "../../components/ItemRow";
import { LabeledSelect } from "../../components/LabeledSelect";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import { SidePanel } from "../../components/SidePanel";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import type { WorkflowApi } from "./api";
import { WORKFLOW_HELP } from "./help";
import { ADDRESSABLE_TYPES, type AddressedType, type RelatedRecord, type RelatedRecords, type Workflow } from "./types";
import { useWorkflowCode } from "./useWorkflowCode";

/** The value of the type filter that lists every type. */
const ALL_TYPES = "";

/** A step of the workflow that a link may be made to. */
export interface LinkableStep {
  id: string;
  unique_code: string;
  name: string;
}

const isAddressable = (type: string): type is AddressedType => (ADDRESSABLE_TYPES as readonly string[]).includes(type);

/** Where the workflow already addresses a record, in words. */
function addressedText(record: RelatedRecord, codeOf: (code: string) => string): string | null {
  if (record.addressed_by.length === 0) return null;
  return `Addressed by ${record.addressed_by.map((item) => (
    item.kind === "workflow" ? "this workflow" : `${codeOf(item.unique_code)}${item.name ? ` ${item.name}` : ""}`
  )).join(", ")}`;
}

/**
 * @param client The module's API.
 * @param projectId The project the workflow belongs to.
 * @param workflow The workflow the links are made from.
 * @param steps The workflow's steps, which a link may be made to.
 * @param initialStepId The step to choose at first, such as the one open on the page.
 * @param canLink Whether the viewer may add links to the workflow; the server checks it again.
 * @param onClose Closes the panel.
 * @param onLinked Called after a link is made.
 */
export function RelatedRecordsPanel({
  client, projectId, workflow, steps, initialStepId, canLink, onClose, onLinked,
}: {
  client: WorkflowApi;
  projectId: string;
  workflow: { id: string; unique_code: string; organization_id: string | null };
  steps: LinkableStep[];
  initialStepId?: string | null;
  canLink: boolean;
  onClose: () => void;
  onLinked?: () => void;
}) {
  const [found, setFound] = useState<RelatedRecords | null>(null);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [sourceId, setSourceId] = useState<string | undefined>(undefined);
  const [type, setType] = useState<string | null>(null);
  const [stepId, setStepId] = useState(steps.some((step) => step.id === initialStepId) ? initialStepId ?? "" : "");
  const [error, setError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const { showToast } = useToast();
  const code = useWorkflowCode(workflow.organization_id);
  const projectCode = useWorkflowCode(null);

  useEffect(() => {
    let live = true;
    client.list({ kind: "project", projectId }, { include_archived: true })
      .then((result) => {
        if (live) setWorkflows(result.filter((item) => item.project_id === projectId && item.id !== workflow.id));
      })
      .catch(() => undefined);
    return () => { live = false; };
  }, [client, projectId, workflow.id]);

  useEffect(() => {
    let live = true;
    client.relatedRecords(projectId, workflow.id, sourceId)
      .then((result) => {
        if (live) setFound(result);
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "The related records could not be loaded."));
      });
    return () => { live = false; };
  }, [client, projectId, workflow.id, sourceId, refresh]);

  const chosenSource = sourceId ?? found?.source?.id ?? "";
  const chosenType = type ?? (found?.types.some((item) => item.type === "pain_point") ? "pain_point" : ALL_TYPES);
  const records = (found?.records ?? []).filter((record) => chosenType === ALL_TYPES || record.type === chosenType);
  const step = steps.find((item) => item.id === stepId);

  async function link(record: RelatedRecord, toStep: LinkableStep | null) {
    try {
      await client.addresses(projectId, workflow.id, {
        record_type: record.type, record_id: record.id, ...(toStep ? { step_id: toStep.id } : {}),
      });
      showToast(`${record.code} linked to ${toStep ? projectCode(toStep.unique_code) : code(workflow.unique_code)}.`);
      setRefresh((n) => n + 1);
      onLinked?.();
    } catch (err) {
      showToast(toErrorMessage(err, "The link could not be made."), "error");
    }
  }

  const actionsOf = (record: RelatedRecord): ActionMenuItem[] => {
    if (!canLink || !isAddressable(record.type)) return [];
    const wholeDone = record.addressed_by.some((item) => item.kind === "workflow");
    const stepDone = step !== undefined && record.addressed_by.some((item) => item.kind === "step" && item.id === step.id);
    return [
      ...(wholeDone ? [] : [{ label: "Link to workflow", onSelect: () => void link(record, null) }]),
      ...(step && !stepDone ? [{ label: `Link to ${projectCode(step.unique_code)}`, onSelect: () => void link(record, step) }] : []),
    ];
  };

  return (
    <SidePanel title={`Related records of ${code(workflow.unique_code)}`} onClose={onClose} resizable="workflow-related">
      <div className="stack">
        {error && <InlineMessage>{error}</InlineMessage>}
        {found === null && !error && <Spinner />}
        {found && (
          <LabeledSelect
            label="Records linked to" help={WORKFLOW_HELP.relatedSource} placeholder="Choose a workflow" value={chosenSource}
            onChange={(value) => { setFound(null); setType(null); setSourceId(value); }}
            options={workflows.map((item) => ({ value: item.id, label: `${projectCode(item.unique_code)} ${item.title}` }))}
          />
        )}
        {found && found.source === null && (
          <p className="text-muted" style={{ margin: 0 }}>
            This workflow replaces no other. Choose a workflow to read the records linked to it.
          </p>
        )}
        {found && found.source?.locked && (
          <p className="text-muted" style={{ margin: 0 }}>This workflow is not available to you, so its linked records are not shown.</p>
        )}
        {found && found.source && !found.source.locked && (
          <>
            <LabeledSelect
              label="Record type" help={WORKFLOW_HELP.relatedType} placeholder={null} value={chosenType}
              onChange={setType}
              options={[
                { value: ALL_TYPES, label: `All types (${found.types.reduce((total, item) => total + item.count, 0)})` },
                ...found.types.map((item) => ({ value: item.type, label: `${item.label} (${item.count})` })),
              ]}
            />
            {canLink && steps.length > 0 && (
              <LabeledSelect
                label="Link to step" help={WORKFLOW_HELP.relatedStep} placeholder="No step chosen" value={stepId}
                onChange={setStepId}
                options={steps.map((item) => ({ value: item.id, label: `${projectCode(item.unique_code)} ${item.name}` }))}
              />
            )}
            {records.length === 0 ? (
              <p className="text-muted" style={{ margin: 0 }}>No linked records of this type.</p>
            ) : (
              <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label="Related records">
                {records.map((record) => {
                  const menu = actionsOf(record);
                  const addressed = addressedText(record, projectCode);
                  return (
                    <ItemRow
                      as="li" key={`${record.type}-${record.id}`} align="start" data-stress-row
                      actions={menu.length > 0 ? <ActionMenu size="sm" triggerLabel={`Actions for ${record.code}`} items={menu} /> : undefined}
                    >
                      <div className="stack" style={{ gap: 0, minWidth: 0 }}>
                        <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
                          <ScopedRecordCode record={{ unique_code: record.code, organization_id: record.organization_id, from_project_code: record.from_project_code }} />
                          <CellText lines={2}>{record.title}</CellText>
                        </span>
                        <span className="text-muted" style={{ overflowWrap: "anywhere" }}>
                          {`${record.type_label} · ${record.link_label}${record.on_step ? ` ${projectCode(record.on_step.unique_code)} ${record.on_step.name}` : " the workflow"}`}
                        </span>
                        {addressed && <span style={{ overflowWrap: "anywhere" }}>{addressed}</span>}
                      </div>
                    </ItemRow>
                  );
                })}
              </ul>
            )}
          </>
        )}
      </div>
    </SidePanel>
  );
}
