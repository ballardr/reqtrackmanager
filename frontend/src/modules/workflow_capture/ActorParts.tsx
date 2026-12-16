/**
 * Module: modules/workflow_capture/ActorParts
 *
 * How a lane's actor is shown and chosen: the link to the record, the icon link that opens it beside its field and the
 * field that chooses it.
 *
 * Design decisions:
 * - An actor the viewer cannot open is named only as unavailable; nothing about it is known here.
 * - The choices offered come from the server, which refuses any other; a table of lanes loads them once (`useActorOptions`)
 *   and passes them to each field.
 * - The record's page is found through `modules/artefactPaths`, so no other module is imported.
 *
 * External dependencies: the module's API, `LabeledSelect`, `modules/artefactPaths`.
 */
import { ExternalLink } from "lucide-react";
import { Link } from "react-router-dom";

import { CellText } from "../../components/CellText";
import { IconAction } from "../../components/IconAction";
import { InlineMessage } from "../../components/InlineMessage";
import { InlineSelect, LabeledSelect } from "../../components/LabeledSelect";
import { getArtefactPath, getSearchHitPath } from "../artefactPaths";
import { ACTOR_UNAVAILABLE_TEXT, KEEP_ACTOR, actorChoiceOf } from "./actorChoice";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import type { LaneActor } from "./types";
import { useActorOptions, type ActorOptions } from "./useActorOptions";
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

/** The icon link that opens an actor's own page, beside the field that chooses it; nothing where the actor has no page. */
export function ActorOpenLink({ actor, scope }: { actor: LaneActor; scope: WorkflowScope }) {
  const codeOf = useOwnedCodes([owned(actor)]);
  const path = actor.locked ? null : actorPath(actor, scope);
  if (!path) return null;
  return (
    <IconAction label={`Open ${actor.type_label}: ${codeOf(owned(actor))} ${actor.name}`} to={path}>
      <ExternalLink aria-hidden="true" />
    </IconAction>
  );
}

/**
 * The field that chooses a lane's actor.
 *
 * @param current The actor the lane has now.
 * @param value The choice (`actorChoiceOf`).
 * @param onChange Takes the new choice and the records that can be named.
 * @param inlineLabel Draws the control with no visible caption, for a cell of a table, with this accessible name.
 * @param loaded The records already loaded by the caller (`useActorOptions`), so a table of lanes asks the server once;
 *   omitted, the field loads them itself.
 */
export function ActorSelect({
  client, scope, workflowId, current, value, onChange, disabled, inlineLabel, loaded,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  current: LaneActor | null | undefined;
  value: string;
  onChange: (value: string, records: readonly LaneActor[]) => void;
  disabled?: boolean;
  inlineLabel?: string;
  loaded?: ActorOptions;
}) {
  const own = useActorOptions(client, scope, workflowId, !loaded);
  const { records, error } = loaded ?? own;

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
      {inlineLabel ? (
        <InlineSelect
          ariaLabel={inlineLabel} placeholder="No actor" value={value} onChange={(chosen) => onChange(chosen, records ?? [])}
          options={options} disabled={disabled || records === null} fixedWidth="100%"
        />
      ) : (
        <LabeledSelect
          label="Actor" help={WORKFLOW_HELP.laneActor} placeholder="No actor" value={value} onChange={(chosen) => onChange(chosen, records ?? [])}
          options={options} disabled={disabled || records === null}
        />
      )}
      {error && <InlineMessage>{error}</InlineMessage>}
    </>
  );
}
