/**
 * Module: modules/workflow_capture/BlueprintEditorPage
 *
 * One service blueprint of a workflow: the grid, the menu that adds a step, lane or stage, the selection panel, undo and
 * redo, export and saving. A viewer who may not change it sees the same grid read-only.
 * It is routed for a project (`/projects/:projectId/modules/workflow_capture/:workflowId/blueprints/:diagramId`) or the
 * organisation (`/orgs/:organizationId/modules/workflow_capture/workflows/:workflowId/blueprints/:diagramId`).
 * `?view=draft|active` chooses the content shown while a revision is pending.
 *
 * Design decisions:
 * - Changes are held in the browser and stored together, automatically or by Save (`useDiagramSaving`). A save quotes the
 *   diagram's version: a newer save on the server offers a reload instead of being overwritten.
 * - Removing a step changes nothing stored until the save; where it has links or comments, the save asks whether to keep
 *   it off the grid or delete it with its links.
 * - A step shows the codes of its linked Pain Points and its tags, as a downloaded picture does.
 * - A step is added at once, named for the person to change; there is no form to fill in first.
 * - Ctrl/Cmd with Z or Y undoes and redoes outside a text field.
 * - What a step calls is saved as soon as it is chosen, and only while there are no unsaved changes.
 * - An export is of the saved diagram, so it is unavailable while there are unsaved changes.
 *
 * External dependencies: `BlueprintGrid`, `BlueprintSelectionPanel`, `useBlueprintEditor`, `DiagramSaving`, `StepPanel`.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { BackLink } from "../../components/BackLink";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DetailCard } from "../../components/DetailCard";
import { EditHistoryButtons } from "../../components/EditHistoryButtons";
import { ItemRow } from "../../components/ItemRow";
import { MenuButton } from "../../components/MenuButton";
import { PageTitle } from "../../components/PageTitle";
import { Spinner } from "../../components/Spinner";
import { useToast } from "../../context/ToastContext";
import { useRecordCode } from "../../hooks/useRecordCode";
import { workflowApi, type WorkflowApi, type WorkflowScope } from "./api";
import { BlueprintGrid, type BlueprintSelection } from "./BlueprintGrid";
import {
  addLane, addStage, addStep, MAX_LANES, MAX_STAGES, MAX_STEPS, moveStep, onGrid, placeStep, removeStep, type Added,
  type BlueprintModel,
} from "./blueprintModel";
import { LaneActorField } from "./ActorParts";
import { BlueprintSelectionPanel } from "./BlueprintSelectionPanel";
import { StepCallField } from "./CallParts";
import { exportItems, useDiagramDownload, type ExportFormat } from "./bpmnExport";
import { revisionViewOf, workflowPathOf } from "./diagramEditor";
import { DiagramSaveControls, DiagramSaveNotices } from "./DiagramSaving";
import { WORKFLOW_HELP } from "./help";
import { shownLaneLabel } from "./laneLabels";
import { StepPanel } from "./StepPanel";
import { DIAGRAM_KIND_LABEL, type Step } from "./types";
import { useBlueprintEditor } from "./useBlueprintEditor";
import { useDiagramSaving } from "./useDiagramSaving";
import { useWorkflowCode } from "./useWorkflowCode";

const PICTURES: readonly ExportFormat[] = ["svg", "png"];

/**
 * @param client The API to use; defaults to the live one (a story injects its own).
 * @param autoSaveDelayMs How long editing must pause before an automatic save (a story shortens it).
 */
export function BlueprintEditorPage({
  client = workflowApi, autoSaveDelayMs,
}: { client?: WorkflowApi; autoSaveDelayMs?: number }) {
  const { projectId, organizationId, workflowId = "", diagramId = "" } = useParams<{
    projectId: string; organizationId: string; workflowId: string; diagramId: string;
  }>();
  const [params] = useSearchParams();
  const view = revisionViewOf(params.get("view"));
  const scope = useMemo<WorkflowScope>(
    () => (projectId ? { kind: "project", projectId } : { kind: "org", organizationId: organizationId ?? "" }),
    [projectId, organizationId],
  );
  const editor = useBlueprintEditor(client, scope, workflowId, diagramId, view);
  const saving = useDiagramSaving(editor, autoSaveDelayMs);
  const { diagram, workflow, model, dirty, editable } = editor;
  const { showToast } = useToast();
  const code = useWorkflowCode(workflow?.organization_id);
  const { code: recordCode } = useRecordCode();
  const [chosen, setSelection] = useState<BlueprintSelection | null>(null);
  const [openStep, setOpenStep] = useState<Step | null>(null);
  const { download, downloading } = useDiagramDownload(client, scope, workflowId, view);

  const { undo, redo } = editor;
  useEffect(() => {
    if (!editable) return;
    const keys = (event: KeyboardEvent) => {
      const typing = event.target instanceof HTMLElement
        && (event.target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName));
      if (typing || !(event.ctrlKey || event.metaKey)) return;
      const key = event.key.toLowerCase();
      if (key === "z" && !event.shiftKey) undo();
      else if (key === "y" || (key === "z" && event.shiftKey)) redo();
      else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [editable, undo, redo]);

  const codes = useMemo(
    () => Object.fromEntries((diagram?.steps ?? []).map((step) => [step.id, code(step.unique_code)])),
    [diagram, code],
  );
  const markers = useMemo(
    () => Object.fromEntries(editor.markers.map((marker) => [
      marker.step_id,
      [...marker.pain_points.map((p) => recordCode(p.unique_code, p.from_project_code)), ...marker.tags],
    ])),
    [editor.markers, recordCode],
  );

  const { resolve } = editor;
  const laneLabelMode = diagram?.lane_label ?? "name";
  const storedLanes = diagram?.lanes;
  const laneLabelOf = useCallback((lane: { id: string; name: string }) => shownLaneLabel(laneLabelMode, {
    // The name as typed here, ahead of the next save, with the actor as stored.
    name: lane.name, actor: storedLanes?.find((l) => l.id === resolve(lane.id))?.actor ?? null,
  }), [laneLabelMode, storedLanes, resolve]);

  if (editor.loadError) return <p className="text-muted">{editor.loadError}</p>;
  if (!diagram || !workflow || !model) return <Spinner />;

  // A selection follows its record from a temporary id to the real one, and ends when the record is gone.
  const selectedId = chosen ? editor.resolve(chosen.id) : "";
  const exists = chosen && { step: model.steps, lane: model.lanes, stage: model.stages }[chosen.kind].some((i) => i.id === selectedId);
  const selection: BlueprintSelection | null = chosen && exists ? { kind: chosen.kind, id: selectedId } : null;
  const unplaced = model.steps.filter((step) => !onGrid(model, step));
  const stored = (stepId: string) => diagram.steps.find((s) => s.id === stepId);

  /** Applies a change that makes something, and selects it. */
  function make(kind: BlueprintSelection["kind"], added: Added, count: number, most: number) {
    if (count >= most) {
      showToast(`A diagram holds at most ${most} ${kind}s.`, "error");
      return;
    }
    editor.edit(() => added.model);
    setSelection({ kind, id: added.id });
  }

  /** The cell a new step goes in: that of the selection, else the first. */
  function targetCell(current: BlueprintModel): [string | null, string | null] {
    const step = selection?.kind === "step" ? current.steps.find((s) => s.id === selection.id) : undefined;
    if (step && onGrid(current, step)) return [step.laneId, step.stageId];
    return [
      selection?.kind === "lane" ? selection.id : current.lanes[0]?.id ?? null,
      selection?.kind === "stage" ? selection.id : current.stages[0]?.id ?? null,
    ];
  }

  const addItems: ActionMenuItem[] = [
    {
      key: "step", label: "Step",
      onSelect: () => make("step", addStep(model, ...targetCell(model)), model.steps.length, MAX_STEPS),
    },
    {
      key: "lane", label: "Lane",
      onSelect: () => {
        const area = (selection?.kind === "lane" ? model.lanes.find((l) => l.id === selection.id)?.area : undefined)
          ?? model.lanes[model.lanes.length - 1]?.area ?? "customer_actions";
        make("lane", addLane(model, area), model.lanes.length, MAX_LANES);
      },
    },
    { key: "stage", label: "Stage", onSelect: () => make("stage", addStage(model), model.stages.length, MAX_STAGES) },
  ];

  const remove = (stepId: string) => {
    editor.edit((m) => removeStep(m, stepId));
    setSelection(null);
  };

  const exportDiagram = (format: ExportFormat) => void download(diagram, code(workflow.unique_code), format);

  function callOf(stepId: string) {
    const step = stored(stepId);
    if (!step || !workflow) {
      return editable ? <p className="text-muted" style={{ margin: 0 }}>Save the diagram to choose what this step calls.</p> : null;
    }
    if (!editable && !step.call) return null;
    return (
      <StepCallField
        key={step.id} client={client} scope={scope} workflowId={workflow.id} step={step} editable={editable}
        pending={dirty} onSaved={editor.replaceStep}
      />
    );
  }

  function actorOf(laneId: string) {
    const lane = diagram?.lanes.find((l) => l.id === laneId);
    if (!lane || !workflow || !diagram) {
      return editable ? <p className="text-muted" style={{ margin: 0 }}>Save the diagram to choose an actor.</p> : null;
    }
    if (!editable && !lane.actor) return null;
    return (
      <LaneActorField
        key={lane.id} client={client} scope={scope} workflowId={workflow.id} diagramId={diagram.id} lane={lane}
        editable={editable} pending={dirty} onSaved={editor.replaceLane}
      />
    );
  }

  return (
    <div className="stack">
      <BackLink to={workflowPathOf(scope, workflow.id)} label={code(workflow.unique_code)} />
      <PageTitle
        title={<span style={{ overflowWrap: "anywhere" }}>{diagram.name}</span>}
        badge={
          <>
            <Badge tone="muted">{DIAGRAM_KIND_LABEL[diagram.kind]}</Badge>
            {!editable && <Badge tone="muted">Read-only</Badge>}
            {dirty && <Badge tone="warning">Unsaved changes</Badge>}
          </>
        }
        subtitle={<CellText lines={2}>{workflow.title}</CellText>}
      />
      <DiagramSaveNotices saving={saving} codeOf={code} onReload={() => setSelection(null)} />
      <div className="row" role="toolbar" aria-label="Diagram tools" style={{ gap: "var(--space-2)", flexWrap: "wrap" }}>
        {editable && (
          <>
            <DiagramSaveControls saving={saving} dirty={dirty} busy={editor.saving} />
            <MenuButton label="Add" size="sm" help={WORKFLOW_HELP.blueprintAdd} items={addItems} />
            <EditHistoryButtons editable canUndo={editor.canUndo} canRedo={editor.canRedo} undo={editor.undo} redo={editor.redo} />
          </>
        )}
        <MenuButton
          label="Export" size="sm" disabled={downloading}
          items={exportItems(exportDiagram, dirty ? "Save first" : undefined, undefined, PICTURES)}
        />
      </div>
      <div className="row" style={{ gap: "var(--space-4)", alignItems: "flex-start", flexWrap: "wrap" }}>
        <div style={{ flex: "1 1 32rem", minWidth: 0 }}>
          <BlueprintGrid
            model={model} markers={markers} codes={codes} selection={selection} editable={editable}
            label={`Service blueprint ${diagram.name}`} keyOf={editor.keyOf} laneLabelOf={laneLabelOf}
            onSelect={setSelection}
            onMove={(stepId, direction) => editor.edit((m) => moveStep(m, stepId, direction))}
            onPlace={(stepId, laneId, stageId) => editor.edit((m) => placeStep(m, stepId, laneId, stageId))}
            onRemove={remove}
          />
        </div>
        <div className="stack" style={{ flex: "1 1 16rem", maxWidth: "24rem", minWidth: 0 }}>
          <BlueprintSelectionPanel
            model={model} selection={selection} editable={editable} codes={codes} markers={markers}
            diagramName={diagram.name} keyOf={editor.keyOf}
            onSelect={setSelection} onEdit={editor.edit} onRemoveStep={remove}
            onOpenStep={dirty ? undefined : (stepId) => setOpenStep(stored(stepId) ?? null)}
            renderCall={callOf}
            renderActor={actorOf}
          />
          {unplaced.length > 0 && (
            <DetailCard heading="Not on the grid" context={`of ${diagram.name}`} help={WORKFLOW_HELP.blueprintUnplaced}>
              <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label="Steps not on the grid">
                {unplaced.map((step) => {
                  const name = codes[step.id] ?? step.name;
                  return (
                    <ItemRow
                      as="li" key={editor.keyOf(step.id)} data-stress-row
                      actions={editable ? (
                        <button
                          type="button" className="btn btn-sm" aria-label={`Place ${name}`}
                          disabled={model.lanes.length === 0 || model.stages.length === 0}
                          onClick={() => {
                            editor.edit((m) => placeStep(m, step.id, m.lanes[0].id, m.stages[0].id));
                            setSelection({ kind: "step", id: step.id });
                          }}
                        >
                          Place
                        </button>
                      ) : (
                        <button type="button" className="btn btn-sm" aria-label={`Open ${name}`} onClick={() => setOpenStep(stored(step.id) ?? null)}>
                          Open
                        </button>
                      )}
                    >
                      <CellText lines={2}>{`${codes[step.id] ? `${codes[step.id]} ` : ""}${step.name}`}</CellText>
                    </ItemRow>
                  );
                })}
              </ul>
            </DetailCard>
          )}
        </div>
      </div>
      {openStep && (
        <StepPanel step={openStep} projectId={projectId} onClose={() => { setOpenStep(null); editor.refreshMarkers(); }} />
      )}
    </div>
  );
}
