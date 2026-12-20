/**
 * Module: modules/stakeholders/PersonaDetailPage
 *
 * A single Persona's detail: fields, lifecycle, owner and champion, versions, attachments, comments and, on the project
 * route, this project's weight override. One scope-aware component serves three routes (`module.ts`): a project
 * persona and an organisation persona opened from a project (both `/projects/:projectId/...`), and an organisation
 * persona opened from the organisation dashboard (`/orgs/:organizationId/...`).
 *
 * An organisation persona viewed inside a project is read-only apart from the weight override, its per-project
 * visibility and comments (the project API cannot mutate the record); a link leads to the organisation route where the
 * owner role can edit it. Hiding it from the project (`RecordVisibilityControl`) returns to the list, since a hidden
 * persona is not reachable from the project.
 *
 * Weight: the project route shows the effective weight with an `OverridePill` naming its tier ("Set on this project" /
 * "Inherited from parent project" / ...) and a one-click "Use inherited value" (docs/ux-style-guide.md principle 2 and
 * "Pattern: scoring and inherited settings"); the organisation route shows only the persona's own weight.
 *
 * Personas have no approval gate, so lifecycle is Activate and the shared Withdraw / Reinstate moves, each behind a tier-1 `ConfirmDialog`
 * with an optional comment (`useLifecycleTransition`). Mutating controls always render whatever the role; the backend
 * enforces `persona_owner` / `org_persona_owner` and a 403 surfaces as a toast. Owner and champion use
 * `RecordPrincipalField` (a user or a group; a project group only on a project persona) and assigning sends a partial
 * update with only that field. Attachments and comments are `RecordDiscussion`, versions are `VersionHistoryTable` and
 * the Stakeholders representing this persona are `RepresentedByPanel`.
 */
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { api } from "../../api/client";
import type { OrgUser, Project } from "../../api/types";
import { ArtefactLinksPanel } from "../../components/ArtefactLinksPanel";
import { RecordActivity } from "../../components/RecordActivity";
import { recordActivityKey } from "../../components/recordActivityKey";
import { RecordTags } from "../../components/RecordTags";
import { DetailLayout } from "../../components/DetailLayout";
import { OverridePill } from "../../components/OverridePill";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { Spinner } from "../../components/Spinner";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { orgPersonaApi, orgPersonaTypeApi, projectEngagementApi, projectNeedApi, projectPersonaApi } from "./api";
import { EngagementTimelinePanel } from "./EngagementTimelinePanel";
import { HeldNeedsPanel } from "./HeldNeedsPanel";
import { PersonaFormModal } from "./PersonaFormModal";
import { RecordField, RecordFieldGroup, RecordPrincipalField, VersionHistoryTable } from "../../components/RecordDetailParts";
import { RecordDiscussion } from "../../components/RecordDiscussion";
import { RecordHeader } from "../../components/RecordHeader";
import { useRecordOwnerCode } from "../../hooks/useOrganizationCode";
import { useLifecycleTransition, type LifecycleAction } from "../../components/useLifecycleTransition";
import { useArchiveAction } from "../../components/useConfirmedAction";
import { RecordVisibilityControl } from "./RecordVisibilityControl";
import { RepresentationPanel } from "./RepresentationPanel";
import type { Persona, PersonaFieldValues, PersonaVersion } from "./types";
import { PERSONA_SCOPE_LABEL, PERSONA_STATUS_DESCRIPTION, PERSONA_STATUS_LABEL, PERSONA_STATUS_TONE, PERSONA_WEIGHT_SOURCE_LABEL } from "./types";
import { Badge } from "../../components/Badge";
import { STAKEHOLDERS_HELP } from "./help";
import { DetailCard } from "../../components/DetailCard";
import { orgResourcesPath } from "../orgResources";
import { ORG_PERSONAS_SECTION_KEY } from "./orgResourceKeys";

const TRANSITION_DONE: Record<LifecycleAction, string> = {
  activate: "Persona activated.",
};

export function PersonaDetailPage() {
  const { projectId, organizationId, personaId } = useParams<{
    projectId?: string;
    organizationId?: string;
    personaId: string;
  }>();
  const { user } = useAuth();
  const navigate = useNavigate();
  const { showToast } = useToast();
  const scopedApi = projectId ? projectPersonaApi : orgPersonaApi;
  const scopeId = projectId ?? organizationId;
  const backLink = projectId
    ? `/projects/${projectId}/modules/stakeholders/people?kind=persona`
    : organizationId ? orgResourcesPath(organizationId, ORG_PERSONAS_SECTION_KEY) : "/org-resources";
  const backLabel = projectId ? "People" : "Personas";

  const [persona, setPersona] = useState<Persona | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [versions, setVersions] = useState<PersonaVersion[] | null>(null);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [projectOrgId, setProjectOrgId] = useState<string | undefined>(undefined);
  const [typeOptions, setTypeOptions] = useState<{ value: string; label: string }[]>([]);

  const [editing, setEditing] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [weightInput, setWeightInput] = useState("");

  // An org persona opened inside a project can't be mutated through the project API.
  const readOnlyInProject = !!projectId && persona?.scope === "organization";

  useEffect(() => {
    if (!scopeId || !personaId) return;
    scopedApi.get(scopeId, personaId).then(setPersona).catch((err) => {
      setLoadError(toErrorMessage(err, "This Persona could not be found, or you do not have access to it."));
    });
    scopedApi.listVersions(scopeId, personaId).then(setVersions).catch(() => setVersions([]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scopeId, personaId]);

  // The org id the user pickers need: given directly on the org route, else
  // resolved once from the owning project.
  const ownerOrgId = organizationId ?? projectOrgId;
  useEffect(() => {
    if (organizationId || !projectId) return;
    api.get<Project>(`/api/v1/projects/${projectId}`).then((p) => setProjectOrgId(p.organization_id));
  }, [projectId, organizationId]);

  useEffect(() => {
    if (!ownerOrgId) return;
    void api.get<OrgUser[]>(`/api/v1/orgs/${ownerOrgId}/users`).then(setOrgUsers).catch(() => setOrgUsers([]));
  }, [ownerOrgId]);

  useEffect(() => {
    if (!scopeId) return;
    const load = projectId
      ? projectPersonaApi.listTypes(scopeId).then((list) => list.filter((t) => t.is_enabled).map((t) => ({ value: t.id, label: t.name })))
      : orgPersonaTypeApi.list(scopeId).then((list) => list.filter((t) => t.is_active).map((t) => ({ value: t.id, label: t.name })));
    load.then(setTypeOptions).catch(() => setTypeOptions([]));
  }, [scopeId, projectId]);

  async function run(action: () => Promise<Persona>, successMessage: string, errorMessage = "Could not update this Persona.") {
    try {
      const updated = await action();
      showToast(successMessage);
      setPersona(updated);
      if (scopeId && personaId) void scopedApi.listVersions(scopeId, personaId).then(setVersions).catch(() => undefined);
    } catch (err) {
      showToast(toErrorMessage(err, errorMessage), "error");
    }
  }

  async function hideFromProject() {
    if (!projectId || !persona) return;
    try {
      await projectPersonaApi.setVisibility(projectId, persona.id, true);
      showToast(`${persona.name} is hidden from this project.`);
      navigate(backLink);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not hide this Persona."), "error");
    }
  }

  /** Drops the project's own "shown" override; if a parent project hides the
   * persona the project can no longer open it, so return to the list. */
  async function resetVisibility() {
    if (!projectId || !persona) return;
    try {
      const updated = await projectPersonaApi.clearVisibility(projectId, persona.id);
      showToast("Visibility reverted to the inherited setting.");
      if (updated.project_hidden) navigate(backLink);
      else setPersona(updated);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not revert this Persona's visibility."), "error");
    }
  }

  async function saveEdit(values: PersonaFieldValues) {
    if (!scopeId || !persona) return;
    setFormError(null);
    try {
      const updated = await scopedApi.update(scopeId, persona.id, values);
      showToast("Persona updated.");
      setEditing(false);
      setPersona(updated);
      void scopedApi.listVersions(scopeId, persona.id).then(setVersions).catch(() => undefined);
    } catch (err) {
      setFormError(toErrorMessage(err, "Could not update this Persona."));
    }
  }

  const archive = useArchiveAction({
    noun: "Persona",
    isArchived: persona?.is_archived ?? false,
    hidden: !persona || readOnlyInProject,
    archiveBody: "This Persona will no longer appear in the active list or be offered when scoring. Nothing is deleted.",
    onToggle: async () => {
      if (!scopeId || !persona) return;
      await run(
        () => (persona.is_archived ? scopedApi.unarchive(scopeId, persona.id) : scopedApi.archive(scopeId, persona.id)),
        persona.is_archived ? "Persona unarchived." : "Persona archived.",
      );
    },
  });

  const { lifecycle, dialog: lifecycleDialog } = useLifecycleTransition({
    noun: "Persona",
    status: persona?.status ?? "draft",
    labels: PERSONA_STATUS_LABEL,
    descriptions: PERSONA_STATUS_DESCRIPTION,
    hidden: !persona || readOnlyInProject,
    activateBody: "An Active persona is offered as a target when scoring. A comment is optional.",
    onTransition: async (action, comment) => {
      if (!scopeId || !persona) return;
      await run(() => scopedApi[action](scopeId, persona.id, comment), TRANSITION_DONE[action]);
    },
  });

  const codeOwner = useRecordOwnerCode(persona ?? {});
  if (!scopeId || !personaId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (persona === null) return <Spinner />;

  const weightSource = persona.weight_source ?? "none";
  const overridden = persona.weight_override !== null;
  const weightInputNumber = Number(weightInput);
  const weightInputValid = weightInput.trim() !== "" && Number.isFinite(weightInputNumber) && weightInputNumber > 0;

  return (
    <DetailLayout
      record={projectId ? { projectId, artefactType: "persona", artefactId: persona.id } : undefined}
      organizationRecord={!projectId && organizationId ? { organizationId, artefactType: "persona", artefactId: persona.id } : undefined}
      activity={projectId ? <RecordActivity projectId={projectId} artefactType="persona" artefactId={persona.id} refreshToken={recordActivityKey(persona)} /> : undefined}
      aside={
        <ArtefactLinksPanel
          projectId={projectId}
          artefactType="persona"
          artefactId={persona.id}
        />
      }
    >
      <RecordHeader
        recordLabel="Persona"
        title={persona.name}
        code={persona.unique_code}
        copy={{ artefactType: "persona", code: persona.unique_code, projectId, organizationId }}
        tags={projectId ? <RecordTags projectId={projectId} artefactType="persona" artefactId={persona.id} /> : undefined}
        codeOwner={codeOwner}
        back={{ to: backLink, label: backLabel }}
        badges={
          <>
            <Badge>{PERSONA_SCOPE_LABEL[persona.scope]}</Badge>
            <Badge tone={PERSONA_STATUS_TONE[persona.status]}>{PERSONA_STATUS_LABEL[persona.status]}</Badge>
            {persona.is_archived && <Badge tone="muted">Archived</Badge>}
          </>
        }
        version={persona.version_number}
        subtitle={[persona.persona_type_name, persona.role_title].filter(Boolean).join(" · ") || "No type or role set"}
        onEdit={readOnlyInProject ? undefined : () => setEditing(true)}
        endState={readOnlyInProject ? undefined : {
          artefactType: "persona", recordId: persona.id, projectId, organizationId,
          onChanged: () => void scopedApi.get(scopeId, persona.id).then(setPersona),
          stateLabels: PERSONA_STATUS_LABEL, refreshKey: persona.status,
        }}
        actions={[archive.item]}
        lifecycle={lifecycle}
      />
      {archive.dialog}
      {lifecycleDialog}

        {readOnlyInProject && (
          <p className="text-muted" style={{ margin: 0 }}>
            This is an organisation-wide Persona shared by every project. Edit it from the{" "}
            <Link to={`/orgs/${persona.organization_id}/modules/stakeholders/personas/${persona.id}`}>organisation view</Link>;
            you can still set this project's weight below.
          </p>
        )}

        {readOnlyInProject && (
          <RecordVisibilityControl
            record={persona} noun="Persona" consequence="scoring or linking needs and relationships"
            onHide={hideFromProject} onReset={resetVisibility}
          />
        )}

        <DetailCard>
          {persona.description && <RecordField markdown label="Description" value={persona.description} />}
          {persona.goals && <RecordField markdown label="Goals" value={persona.goals} />}
          {persona.needs && <RecordField markdown label="Needs" value={persona.needs} />}
          {persona.behaviours && <RecordField markdown label="Behaviours" value={persona.behaviours} />}
          {persona.context_environment && <RecordField markdown label="Context / environment" value={persona.context_environment} />}
          {persona.skills_proficiency && <RecordField markdown label="Skills / proficiency" value={persona.skills_proficiency} />}
          {persona.frequency_of_use && <RecordField markdown label="Frequency of use" value={persona.frequency_of_use} />}
          {persona.constraints && <RecordField markdown label="Constraints" value={persona.constraints} />}

          <RecordFieldGroup help={STAKEHOLDERS_HELP.personaImportanceWeight} label="Importance weight" gap="0.35rem">
            {projectId ? (
              <>
                <div className="row" style={{ gap: "var(--space-4)", alignItems: "center", flexWrap: "wrap" }}>
                  <span data-testid="effective-weight">
                    {persona.effective_weight === null ? "Not weighted" : persona.effective_weight}
                  </span>
                  <OverridePill
                    custom={overridden}
                    defaultLabel={PERSONA_WEIGHT_SOURCE_LABEL[weightSource]}
                    resetLabel="Use inherited value"
                    onReset={() =>
                      run(() => projectPersonaApi.clearWeightOverride(projectId, persona.id), "Weight override removed.", "Could not remove the weight override.")
                    }
                  />
                </div>
                <div className="row" style={{ gap: "var(--space-3)", alignItems: "center" }}>
                  <input
                    className="input"
                    type="number"
                    min="0"
                    step="any"
                    style={{ maxWidth: "14rem" }}
                    value={weightInput}
                    onChange={(e) => setWeightInput(e.target.value)}
                    aria-label="Project weight override"
                    placeholder="Override for this project"
                  />
                  <button
                    className="btn"
                    disabled={!weightInputValid}
                    onClick={async () => {
                      await run(() => projectPersonaApi.setWeightOverride(projectId, persona.id, weightInputNumber), "Weight override saved.", "Could not save the weight override.");
                      setWeightInput("");
                    }}
                  >
                    Set override
                  </button>
                </div>
                <span className="text-muted" style={{ fontSize: "0.8rem" }}>
                  The persona's own weight is {persona.weight === null ? "not set" : persona.weight}. An override applies to this project and any child project without its own.
                </span>
              </>
            ) : (
              <span>{persona.weight === null ? "Not weighted" : persona.weight}</span>
            )}
          </RecordFieldGroup>

          <RecordPrincipalField
            label="Owner" ariaLabel="Persona owner" principal={persona.owner} orgUsers={orgUsers}
            organizationId={ownerOrgId} projectId={persona.scope === "project" ? projectId : undefined} readOnly={readOnlyInProject}
            onChange={(owner) =>
              run(() => scopedApi.update(scopeId, persona.id, { owner }), "Owner updated.", "Could not update this Persona's owner.")
            }
          />
          <RecordPrincipalField
            label="Champion (keeps this persona accurate)" ariaLabel="Persona champion" principal={persona.champion}
            orgUsers={orgUsers} organizationId={ownerOrgId} projectId={persona.scope === "project" ? projectId : undefined}
            readOnly={readOnlyInProject}
            onChange={(champion) =>
              run(() => scopedApi.update(scopeId, persona.id, { champion }), "Champion updated.", "Could not update this Persona's champion.")
            }
          />

          <RepresentationPanel
            heading="Represented by"
            kind="stakeholder"
            emptyText="No Stakeholder represents this Persona yet."
            load={() => scopedApi.listStakeholders(scopeId, persona.id)}
            linkFor={(stakeholder) => `${projectId ? "/projects" : "/orgs"}/${scopeId}/modules/stakeholders/stakeholders/${stakeholder.id}`}
          />

          <HeldNeedsPanel projectId={projectId} load={() => projectNeedApi.listPersonaNeeds(projectId ?? "", persona.id)} />

          <EngagementTimelinePanel
            projectId={projectId}
            subject={{ kind: "persona", id: persona.id, name: persona.name }}
            load={() => projectEngagementApi.list(projectId ?? "", { persona_id: persona.id })}
          />
        </DetailCard>

        <VersionHistoryTable
          versions={versions}
          columns={[
            { header: "Status", render: (v) => PERSONA_STATUS_LABEL[v.status] },
            { header: "Weight", render: (v) => v.weight ?? "—" },
            { header: "Owner", render: (v) => <PrincipalBadge principal={v.owner} placeholder="—" /> },
            { header: "Champion", render: (v) => <PrincipalBadge principal={v.champion} placeholder="—" /> },
          ]}
        />

        <RecordDiscussion
          api={scopedApi}
          scopeId={scopeId}
          recordId={persona.id}
          noun="Persona"
          currentUserId={user?.id}
          attachmentsReadOnly={readOnlyInProject}
          attachmentsHint="Attachments to an organisation Persona are managed from the organisation view."
        />

      {editing && (
        <PersonaFormModal
          initial={persona}
          scopeLabel={projectId ? "project" : "organisation"}
          typeOptions={typeOptions}
          error={formError}
          onCancel={() => { setEditing(false); setFormError(null); }}
          onSave={saveEdit}
        />
      )}
    </DetailLayout>
  );
}
