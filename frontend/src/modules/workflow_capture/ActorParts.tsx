/**
 * Module: modules/workflow_capture/ActorParts
 *
 * How a lane's actor is shown and chosen: the link to the record, the field that chooses it, and the same field saving
 * at once beside a diagram editor.
 *
 * Design decisions:
 * - An actor the viewer cannot open is named only as unavailable; nothing about it is known here.
 * - The choices offered come from the server, which refuses any other.
 * - The record's page is found through `modules/artefactPaths`, so no other module is imported.
 *
 * External dependencies: the module's API, `LabeledSelect`, `modules/artefactPaths`.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { CellText } from "../../components/CellText";
import { InlineMessage } from "../../components/InlineMessage";
import { LabeledSelect } from "../../components/LabeledSelect";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { getArtefactPath, getSearchHitPath } from "../artefactPaths";
import { ACTOR_UNAVAILABLE_TEXT, KEEP_ACTOR, actorChange, actorChoiceOf } from "./actorChoice";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import type { Lane, LaneActor } from "./types";
import { useOwnedCodes, type OwnedCode } from "./useWorkflowCode";

const owned = (actor: LaneActor): OwnedCode => ({ unique_code: actor.code, organization_id: actor.organization_id });

/** The address of an actor's own page as seen from `scope`, or null where there is none. */
function actorPath(actor: LaneActor, scope: WorkflowScope): string | null {
  if (!actor.type || !actor.id) return null;
  return scope.kind === "project"
    ? getArtefactPath(actor.type, scope.projectId, actor.id)
    : getSearchHitPath({ open_type: actor.type, open_id: actor.id, open_project_id: null, organization_id: scope.organizationId });
}

/** An actor as its kind, code and name, linked to its page. */
export function ActorLink({ actor, scope }: { actor: LaneActor; scope: WorkflowScope }) {
  const codeOf = useOwnedCodes([owned(actor)]);
  if (actor.locked) return <span className="text-muted">{ACTOR_UNAVAILABLE_TEXT}</span>;
  const text = <CellText lines={2}>{`${actor.type_label}: ${codeOf(owned(actor))} ${actor.name}`}</CellText>;
  const path = actorPath(actor, scope);
  return path ? <Link to={path}>{text}</Link> : text;
}

/**
 * The field that chooses a lane's actor.
 *
 * @param current The actor the lane has now.
 * @param value The choice (`actorChoiceOf`).
 * @param onChange Takes the new choice.
 */
export function ActorSelect({
  client, scope, workflowId, current, value, onChange, disabled,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  current: LaneActor | null | undefined;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  const [records, setRecords] = useState<LaneActor[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    client.actorOptions(scope, workflowId)
      .then((found) => {
        if (!live) return;
        setRecords(found.records);
        setError(null);
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "The records that can be named could not be loaded."));
      });
    return () => { live = false; };
  }, [client, scope, workflowId]);

  const named = [...(records ?? []), ...(current && !current.locked ? [current] : [])];
  const codeOf = useOwnedCodes(named.map(owned));
  const option = (actor: LaneActor) => ({
    value: actorChoiceOf(actor), label: `${actor.type_label}: ${codeOf(owned(actor))} ${actor.name}`,
  });
  const options = (records ?? []).map(option);
  // The actor in place stays in the list although it is no longer one that could be chosen.
  if (current?.locked) options.unshift({ value: KEEP_ACTOR, label: ACTOR_UNAVAILABLE_TEXT });
  else if (current && !options.some((o) => o.value === actorChoiceOf(current))) options.unshift(option(current));

  return (
    <>
      <LabeledSelect
        label="Actor" help={WORKFLOW_HELP.laneActor} placeholder="No actor" value={value} onChange={onChange}
        options={options} disabled={disabled || records === null}
      />
      {error && <InlineMessage>{error}</InlineMessage>}
    </>
  );
}

/**
 * A lane's actor beside a diagram editor, where it is saved as soon as it is chosen.
 *
 * @param diagramId The diagram the lane is in.
 * @param lane The stored lane.
 * @param editable Whether the viewer may change it.
 * @param pending The editor holds unsaved changes, so the actor cannot be changed yet.
 * @param onSaved Takes the lane as it was stored.
 */
export function LaneActorField({
  client, scope, workflowId, diagramId, lane, editable, pending, onSaved,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  diagramId: string;
  lane: Lane;
  editable: boolean;
  pending: boolean;
  onSaved: (lane: Lane) => void;
}) {
  const { showToast } = useToast();
  const [saving, setSaving] = useState(false);
  const initial = actorChoiceOf(lane.actor);

  async function choose(chosen: string) {
    const actor = actorChange(initial, chosen);
    if (actor === undefined) return;
    setSaving(true);
    try {
      onSaved(await client.setLaneActor(scope, workflowId, diagramId, lane.id, actor));
      showToast(actor ? "Actor saved." : "Actor removed.");
    } catch (err) {
      showToast(toErrorMessage(err, "The actor could not be saved."), "error");
    } finally {
      setSaving(false);
    }
  }

  const link = lane.actor && <ActorLink actor={lane.actor} scope={scope} />;
  if (editable && !pending) {
    return (
      <div className="stack" style={{ gap: "var(--space-1)" }}>
        <ActorSelect
          client={client} scope={scope} workflowId={workflowId} current={lane.actor} value={initial}
          onChange={(chosen) => void choose(chosen)} disabled={saving}
        />
        {link}
      </div>
    );
  }
  return (
    <RecordFieldGroup label="Actor" help={WORKFLOW_HELP.laneActor}>
      {link || <span className="text-muted">No actor</span>}
      {editable && <p className="text-muted" style={{ margin: 0 }}>Save the diagram to change the actor.</p>}
    </RecordFieldGroup>
  );
}
