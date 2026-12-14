/**
 * Module: modules/workflow_capture/WorkflowFields
 *
 * The fields of a workflow, shared by its create and edit forms: title, type, owner, purpose and description, then a closed
 * Advanced options section holding the settings (`WorkflowSettingFields`).
 *
 * Responsibilities:
 * - Read the people an owner may be and the types the scope offers (required when the type rule says so on create).
 *
 * Design decisions:
 * - Most workflows keep the default settings, so they sit in a closed section after the core fields; the bar carries no
 *   count of changed values (the section is read by opening it).
 * - The Description is three lines when empty and grows with its text like a requirement's description; the box is the shared
 *   field's own, so no fixed height or per-dialog style holds it at a set size.
 * - The step that handles failures is offered when editing, since a new workflow has no steps.
 *
 * Dependencies: the module's API, `PrincipalFormField`, the organisation's member list.
 */
import { useEffect, useState } from "react";

import type { ReactNode } from "react";

import { api } from "../../api/client";
import { savedPrincipalDisplay, type OrgUser, type Project } from "../../api/types";
import { CollapsibleSection } from "../../components/CollapsibleSection";
import { TextAreaField, TextField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { PrincipalFormField } from "../../components/PrincipalFormField";
import { useOrganizationCode } from "../../hooks/useOrganizationCode";
import { useRecordCode } from "../../hooks/useRecordCode";
import type { WorkflowScope } from "./api";
import { failureHandlerOptions } from "./failureHandlers";
import { WORKFLOW_HELP } from "./help";
import { NAME_MAX, TEXT_MAX, type WorkflowDetail, type WorkflowValues } from "./types";
import { typeHelp, typeSelection } from "./typeChoice";
import { useWorkflowTypes } from "./useWorkflowTypes";
import { WorkflowFailureFields, WorkflowSettingChoices } from "./WorkflowSettingFields";

/** Lines an empty Description holds; the field grows with its text from there (the shared field's rule). */
export const DESCRIPTION_ROWS = 3;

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

/**
 * @param scope The project or organisation the workflow belongs to.
 * @param values The form's values.
 * @param onChange Called with the changed values.
 * @param saved The workflow being edited, for the name of its saved owner and its steps; omit when creating.
 * @param beforeAdvanced Fields drawn between the core fields and the Advanced options (a create form's links and tags).
 */
export function WorkflowFields({
  scope, values, onChange, saved, beforeAdvanced,
}: {
  scope: WorkflowScope;
  values: WorkflowValues;
  onChange: (values: WorkflowValues) => void;
  saved?: WorkflowDetail;
  beforeAdvanced?: ReactNode;
}) {
  const { organizationId, orgUsers } = usePeople(scope);
  const offered = useWorkflowTypes(scope);
  const typeChoice = typeSelection(offered?.types ?? [], values.workflow_type_id ?? null, saved?.workflow_type_name ?? null);
  const { code } = useRecordCode();
  const organizationCode = useOrganizationCode(organizationId);
  const set = <K extends keyof WorkflowValues>(key: K, value: WorkflowValues[K]) => onChange({ ...values, [key]: value });

  const handlers = failureHandlerOptions(
    saved?.content.steps ?? [],
    (stepCode) => code(stepCode, saved?.organization_id ? organizationCode : saved?.from_project_code),
  );

  return (
    <FormGrid minColumn="18rem">
      <FormGridFull>
        <TextField
          helpNotNeeded required label="Title" ariaLabel="Workflow title" value={values.title}
          onChange={(title) => set("title", title)} inputProps={{ maxLength: NAME_MAX }}
        />
      </FormGridFull>
      <LabeledSelect
        label="Type" ariaLabel="Workflow type" help={typeHelp(typeChoice.options)} value={typeChoice.value}
        required={!saved && offered?.rule === "required_on_create"} placeholder={saved ? "No type" : "Select…"}
        options={typeChoice.options.map((option) => ({ value: option.id, label: option.name }))}
        onChange={(id) => set("workflow_type_id", id === "" ? null : id)}
      />
      <PrincipalFormField
        label="Owner" help={WORKFLOW_HELP.owner} ariaLabel="Owner" orgUsers={orgUsers} organizationId={organizationId}
        projectId={scope.kind === "project" ? scope.projectId : undefined} value={values.owner}
        display={savedPrincipalDisplay(values.owner, saved?.owner)} onChange={(owner) => set("owner", owner)}
        kinds={scope.kind === "project" ? undefined : ["user", "org_group"]}
      />
      <FormGridFull>
        <TextAreaField
          markdown label="Purpose" help={WORKFLOW_HELP.purpose} value={values.purpose}
          onChange={(purpose) => set("purpose", purpose)} inputProps={{ maxLength: TEXT_MAX }}
        />
      </FormGridFull>
      <FormGridFull>
        <TextAreaField
          markdown label="Description" help={WORKFLOW_HELP.description} rows={DESCRIPTION_ROWS} value={values.description}
          onChange={(description) => set("description", description)} inputProps={{ maxLength: TEXT_MAX }}
        />
      </FormGridFull>
      {beforeAdvanced && <FormGridFull>{beforeAdvanced}</FormGridFull>}
      <FormGridFull>
        <CollapsibleSection
          sectionKey="workflowAdvancedOptions" variant="plain" defaultCollapsed
          title="Advanced options"
        >
          <FormGrid minColumn="18rem">
            <WorkflowSettingChoices values={values} onChange={(key, value) => onChange({ ...values, [key]: value })} />
            <WorkflowFailureFields
              values={values} onChange={(failure) => onChange({ ...values, ...failure })}
              handlers={saved ? handlers : undefined}
            />
          </FormGrid>
        </CollapsibleSection>
      </FormGridFull>
    </FormGrid>
  );
}
