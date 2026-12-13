/**
 * Module: modules/workflow_capture/WorkflowFields
 *
 * The fields of a workflow, shared by its create and edit forms: title, owner, purpose and description, then a closed
 * Advanced options section holding the settings (`WorkflowSettingFields`).
 *
 * Responsibilities:
 * - Read the people an owner may be.
 *
 * Design decisions:
 * - Most workflows keep the default settings, so they sit in a closed section after the core fields. The bar says when
 *   it holds changed values (a count in its title and an accent border) and the section stays open while a save error
 *   is shown beside a changed value, so neither a change nor its cause is hidden. The count is in the title, not a pill,
 *   so it is part of the bar's accessible name.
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
import { PrincipalFormField } from "../../components/PrincipalFormField";
import { useOrganizationCode } from "../../hooks/useOrganizationCode";
import { useRecordCode } from "../../hooks/useRecordCode";
import type { WorkflowScope } from "./api";
import { failureHandlerOptions } from "./failureHandlers";
import { WORKFLOW_HELP } from "./help";
import { DEFAULT_SETTINGS, NAME_MAX, TEXT_MAX, type WorkflowDetail, type WorkflowValues } from "./types";
import { WorkflowFailureFields, WorkflowSettingChoices } from "./WorkflowSettingFields";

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

/** How many settings in the Advanced options section differ from a new workflow's default. */
function changedSettingCount(values: WorkflowValues): number {
  return (Object.keys(DEFAULT_SETTINGS) as (keyof typeof DEFAULT_SETTINGS)[])
    .filter((key) => values[key] !== DEFAULT_SETTINGS[key]).length;
}

/**
 * @param scope The project or organisation the workflow belongs to.
 * @param values The form's values.
 * @param onChange Called with the changed values.
 * @param saved The workflow being edited, for the name of its saved owner and its steps; omit when creating.
 * @param error A save error being shown; it keeps the Advanced options open while a setting there differs from its default.
 * @param beforeAdvanced Fields drawn between the core fields and the Advanced options (a create form's links and tags).
 */
export function WorkflowFields({
  scope, values, onChange, saved, error, beforeAdvanced,
}: {
  scope: WorkflowScope;
  values: WorkflowValues;
  onChange: (values: WorkflowValues) => void;
  saved?: WorkflowDetail;
  error?: string | null;
  beforeAdvanced?: ReactNode;
}) {
  const { organizationId, orgUsers } = usePeople(scope);
  const { code } = useRecordCode();
  const organizationCode = useOrganizationCode(organizationId);
  const set = <K extends keyof WorkflowValues>(key: K, value: WorkflowValues[K]) => onChange({ ...values, [key]: value });

  const handlers = failureHandlerOptions(
    saved?.content.steps ?? [],
    (stepCode) => code(stepCode, saved?.organization_id ? organizationCode : saved?.from_project_code),
  );

  const changed = changedSettingCount(values);

  return (
    <FormGrid minColumn="18rem">
      <FormGridFull>
        <TextField
          helpNotNeeded required label="Title" ariaLabel="Workflow title" value={values.title}
          onChange={(title) => set("title", title)} inputProps={{ maxLength: NAME_MAX }}
        />
      </FormGridFull>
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
          markdown label="Description" help={WORKFLOW_HELP.description} rows={6} value={values.description}
          onChange={(description) => set("description", description)} inputProps={{ maxLength: TEXT_MAX }}
        />
      </FormGridFull>
      {beforeAdvanced && <FormGridFull>{beforeAdvanced}</FormGridFull>}
      <FormGridFull>
        <CollapsibleSection
          sectionKey="workflowAdvancedOptions" variant="plain" defaultCollapsed
          title={changed > 0 ? `Advanced options (${changed} changed)` : "Advanced options"}
          marked={changed > 0} forceOpen={changed > 0 && Boolean(error)}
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
