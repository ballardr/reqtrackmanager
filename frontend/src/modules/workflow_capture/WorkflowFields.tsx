/**
 * Module: modules/workflow_capture/WorkflowFields
 *
 * The fields of a workflow, shared by its create and edit forms: title, perspective, lane labels, owner, source ("Derived from"),
 * purpose, description and default failure mode.
 *
 * Responsibilities:
 * - Read the people an owner may be and the workflows this one may name as its source.
 *
 * Design decisions:
 * - The sources offered follow the server's rule (the owner's workflows, those of parent and child projects the viewer
 *   can open, and for a project the organisation's); the server checks the choice again.
 * - A source that is not in the offered list (one the viewer cannot open) stays selected, so a save does not clear it.
 * - The step that handles failures is offered when editing, since a new workflow has no steps.
 *
 * Dependencies: the module's API, `PrincipalFormField`, the organisation's member list.
 */
import { useEffect, useState } from "react";

import { api } from "../../api/client";
import { savedPrincipalDisplay, type OrgUser, type Project } from "../../api/types";
import { TextAreaField, TextField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { PrincipalFormField } from "../../components/PrincipalFormField";
import { useOrganizationCode } from "../../hooks/useOrganizationCode";
import { useRecordCode } from "../../hooks/useRecordCode";
import { labelOptions } from "../../utils/labelOptions";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import {
  BOUNDARY_POSITION_LABEL, BOUNDARY_SYMBOL_LABEL, CONNECTION_ROUTING_LABEL, LANE_LABEL_LABEL, LINE_NAMES_LABEL, NAME_MAX, PERSPECTIVE_LABEL, TEXT_MAX, type BoundaryPosition, type BoundarySymbol, type ConnectionRouting, type LaneLabel, type LineNames, type Perspective, type Workflow,
  type WorkflowDetail, type WorkflowValues,
} from "./types";

interface People {
  organizationId: string | undefined;
  orgUsers: OrgUser[];
}

/** The organisation of the scope and its members; an unreadable member list is empty, and the picker then searches. */
function usePeople(scope: WorkflowScope): People {
  const [people, setPeople] = useState<People>({
    organizationId: scope.kind === "org" ? scope.organizationId : undefined, orgUsers: [],
  });
  const id = scope.kind === "project" ? scope.projectId : scope.organizationId;
  useEffect(() => {
    let live = true;
    (async () => {
      const organizationId = scope.kind === "org"
        ? id
        : (await api.get<Project>(`/api/v1/projects/${id}`)).organization_id;
      if (live) setPeople({ organizationId, orgUsers: [] });
      const orgUsers = await api.get<OrgUser[]>(`/api/v1/orgs/${organizationId}/users`);
      if (live) setPeople({ organizationId, orgUsers });
    })().catch(() => undefined);
    return () => { live = false; };
  }, [scope.kind, id]);
  return people;
}

/** The workflows that may be named as the source of one in `scope`. */
function useSources(client: WorkflowApi, scope: WorkflowScope, organizationId: string | undefined, selfId?: string): Workflow[] {
  const [sources, setSources] = useState<Workflow[]>([]);
  const id = scope.kind === "project" ? scope.projectId : scope.organizationId;
  useEffect(() => {
    let live = true;
    const none = () => [] as Workflow[];
    const own = scope.kind === "project"
      ? client.list({ kind: "project", projectId: id }, { include_archived: true, project_scope: "both" }).catch(none)
      : client.list({ kind: "org", organizationId: id }, { include_archived: true }).catch(none);
    const shared = scope.kind === "project" && organizationId
      ? client.list({ kind: "org", organizationId }, { include_archived: true }).catch(none)
      : Promise.resolve(none());
    void Promise.all([own, shared]).then(([mine, theirs]) => {
      if (live) setSources([...mine, ...theirs].filter((w) => w.id !== selfId));
    });
    return () => { live = false; };
  }, [client, scope.kind, id, organizationId, selfId]);
  return sources;
}

/**
 * @param client The module's API.
 * @param scope The project or organisation the workflow belongs to.
 * @param values The form's values.
 * @param onChange Called with the changed values.
 * @param saved The workflow being edited, for the names of its saved owner and source and its steps; omit when creating.
 */
export function WorkflowFields({
  client, scope, values, onChange, saved,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  values: WorkflowValues;
  onChange: (values: WorkflowValues) => void;
  saved?: WorkflowDetail;
}) {
  const { organizationId, orgUsers } = usePeople(scope);
  const sources = useSources(client, scope, organizationId, saved?.id);
  const { code } = useRecordCode();
  const organizationCode = useOrganizationCode(organizationId);
  const set = <K extends keyof WorkflowValues>(key: K, value: WorkflowValues[K]) => onChange({ ...values, [key]: value });

  const sourceName = (w: Workflow) =>
    `${code(w.unique_code, w.organization_id ? organizationCode : w.from_project_code)} ${w.title}${w.organization_id ? " (organisation)" : ""}`;
  const options = sources.map((w) => ({ value: w.id, label: sourceName(w) }));
  const chosen = values.derived_from_workflow_id;
  if (chosen && !options.some((o) => o.value === chosen)) {
    const ref = saved?.derived_from?.id === chosen ? saved.derived_from : null;
    options.unshift({
      value: chosen,
      label: ref && !ref.locked
        ? `${code(ref.unique_code ?? "", ref.organization_id ? organizationCode : null)} ${ref.title}`
        : "A workflow that is not available to you",
    });
  }

  const handlers = (saved?.content.steps ?? [])
    .filter((step) => !["start_event", "annotation", "data_object"].includes(step.step_type))
    .map((step) => ({
      value: step.id,
      label: `${code(step.unique_code, saved?.organization_id ? organizationCode : saved?.from_project_code)} ${step.name}`,
    }));
  const described = values.default_failure_description.trim() !== "";

  return (
    <FormGrid minColumn="18rem">
      <FormGridFull>
        <TextField
          helpNotNeeded required label="Title" ariaLabel="Workflow title" value={values.title}
          onChange={(title) => set("title", title)} inputProps={{ maxLength: NAME_MAX }}
        />
      </FormGridFull>
      <LabeledSelect
        label="Perspective" help={WORKFLOW_HELP.perspective} placeholder={null} value={values.perspective}
        onChange={(value) => set("perspective", value as Perspective)} options={labelOptions(PERSPECTIVE_LABEL)}
      />
      <LabeledSelect
        label="Lane labels" help={WORKFLOW_HELP.laneLabel} placeholder={null} value={values.lane_label}
        onChange={(value) => set("lane_label", value as LaneLabel)} options={labelOptions(LANE_LABEL_LABEL)}
      />
      <LabeledSelect
        label="Line names" help={WORKFLOW_HELP.lineNames} placeholder={null} value={values.line_names}
        onChange={(value) => set("line_names", value as LineNames)} options={labelOptions(LINE_NAMES_LABEL)}
      />
      <LabeledSelect
        label="Connection routing" help={WORKFLOW_HELP.connectionRouting} placeholder={null} value={values.connection_routing}
        onChange={(value) => set("connection_routing", value as ConnectionRouting)} options={labelOptions(CONNECTION_ROUTING_LABEL)}
      />
      <LabeledSelect
        label="Boundary event symbol" help={WORKFLOW_HELP.boundarySymbol} placeholder={null} value={values.boundary_symbol}
        onChange={(value) => set("boundary_symbol", value as BoundarySymbol)} options={labelOptions(BOUNDARY_SYMBOL_LABEL)}
      />
      <LabeledSelect
        label="Boundary event position" help={WORKFLOW_HELP.boundaryPosition} placeholder={null} value={values.boundary_position}
        onChange={(value) => set("boundary_position", value as BoundaryPosition)} options={labelOptions(BOUNDARY_POSITION_LABEL)}
      />
      <PrincipalFormField
        label="Owner" help={WORKFLOW_HELP.owner} ariaLabel="Owner" orgUsers={orgUsers} organizationId={organizationId}
        projectId={scope.kind === "project" ? scope.projectId : undefined} value={values.owner}
        display={savedPrincipalDisplay(values.owner, saved?.owner)} onChange={(owner) => set("owner", owner)}
        kinds={scope.kind === "project" ? undefined : ["user", "org_group"]}
      />
      <FormGridFull>
        <LabeledSelect
          label="Derived from" help={WORKFLOW_HELP.derivedFrom} placeholder="Not derived from another workflow"
          value={chosen ?? ""} onChange={(value) => set("derived_from_workflow_id", value || null)} options={options}
        />
      </FormGridFull>
      <FormGridFull>
        <TextAreaField
          markdown label="Purpose" help={WORKFLOW_HELP.purpose} value={values.purpose}
          onChange={(purpose) => set("purpose", purpose)} inputProps={{ maxLength: TEXT_MAX }}
        />
      </FormGridFull>
      <FormGridFull>
        <TextAreaField
          markdown label="Description" help={WORKFLOW_HELP.description} rows={6} value={values.description}
          onChange={(description) => set("description", description)} inputProps={{ maxLength: TEXT_MAX }}
        />
      </FormGridFull>
      <FormGridFull>
        <TextAreaField
          markdown label="Default failure mode" help={WORKFLOW_HELP.defaultFailure} value={values.default_failure_description}
          onChange={(text) => set("default_failure_description", text)} inputProps={{ maxLength: TEXT_MAX }}
        />
      </FormGridFull>
      {saved && (
        <FormGridFull>
          <LabeledSelect
            label="Failure handled by" help={WORKFLOW_HELP.defaultFailureStep} placeholder="No particular step"
            value={described ? values.default_failure_step_id ?? "" : ""} disabled={!described || handlers.length === 0}
            onChange={(value) => set("default_failure_step_id", value || null)} options={handlers}
          />
        </FormGridFull>
      )}
    </FormGrid>
  );
}
