/**
 * Module: modules/stakeholders/StakeholderDetailPage
 *
 * A single Stakeholder's detail: fields, lifecycle, owner, Influence/Interest position and engagement cadence, the
 * Personas they represent, their needs, versions, their engagement timeline with a "Log contact" quick add (project
 * route only), attachments, comments, and permanent deletion. One scope-aware component serves three routes
 * (`module.ts`): a project stakeholder and an organisation stakeholder opened from a project (both
 * `/projects/:projectId/...`), and an organisation stakeholder opened from the organisation dashboard
 * (`/orgs/:organizationId/...`). It mirrors `PersonaDetailPage`, built from the same shared parts.
 *
 * An organisation stakeholder viewed inside a project is read-only apart from comments and its per-project visibility
 * (the project API cannot mutate the record); a link leads to the organisation route where the owner role can edit it.
 * Hiding it from the project (`RecordVisibilityControl`) returns to the list, since a hidden stakeholder is not
 * reachable from the project.
 *
 * Personal data: contact info is Confidential, so it sits behind the same visibility as the record. "Delete
 * permanently" is the module's one irreversible action, so it is a tier-2 `ConfirmDialog` requiring the stakeholder's
 * exact name and stating what is removed. Mutating controls always render whatever the role; the backend enforces
 * `stakeholder_owner` / `org_stakeholder_owner` and a 403 surfaces as a toast.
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
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { Spinner } from "../../components/Spinner";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import {
  orgPersonaApi, orgStakeholderApi, orgStakeholderGroupApi, orgStakeholderTypeApi, projectEngagementApi, projectNeedApi,
  projectPersonaApi, projectStakeholderApi, projectStakeholderGroupApi,
} from "./api";
import { EngagementTimelinePanel } from "./EngagementTimelinePanel";
import { HeldNeedsPanel } from "./HeldNeedsPanel";
import { RecordField, RecordFieldGroup, RecordPrincipalField, VersionHistoryTable } from "../../components/RecordDetailParts";
import { RecordDiscussion } from "../../components/RecordDiscussion";
import { RecordHeader } from "../../components/RecordHeader";
import { useRecordOwnerCode } from "../../hooks/useOrganizationCode";
import { useLifecycleTransition, type LifecycleAction } from "../../components/useLifecycleTransition";
import { useArchiveAction, useConfirmedAction } from "../../components/useConfirmedAction";
import { RecordVisibilityControl } from "./RecordVisibilityControl";
import { RepresentationPanel } from "./RepresentationPanel";
import { StakeholderFormModal } from "./StakeholderFormModal";
import { StakeholderGroupsField } from "./StakeholderGroupsField";
import type { CadenceHint, Stakeholder, StakeholderFieldValues, StakeholderGroup, StakeholderVersion } from "./types";
import {
  GRID_QUADRANT_LABEL, STAKEHOLDER_SCOPE_LABEL, STAKEHOLDER_STATUS_DESCRIPTION, STAKEHOLDER_STATUS_LABEL, STAKEHOLDER_STATUS_TONE, TARGET_CADENCE_LABEL,
} from "./types";
import { levelName, useStakeholderScheme } from "./useStakeholderScheme";
import { Badge } from "../../components/Badge";
import { STAKEHOLDERS_HELP } from "./help";
import { DetailCard } from "../../components/DetailCard";
import { orgResourcesPath } from "../orgResources";
import { ORG_STAKEHOLDERS_SECTION_KEY } from "./orgResourceKeys";
import { markdownPlainText } from "../../utils/markdownPlain";

const TRANSITION_DONE: Record<LifecycleAction, string> = {
  activate: "Stakeholder activated.",
};

export function StakeholderDetailPage() {
  const { projectId, organizationId, stakeholderId } = useParams<{
    projectId?: string;
    organizationId?: string;
    stakeholderId: string;
  }>();
  const { user } = useAuth();
  const navigate = useNavigate();
  const { showToast } = useToast();
  const scopedApi = projectId ? projectStakeholderApi : orgStakeholderApi;
  const groupApi = projectId ? projectStakeholderGroupApi : orgStakeholderGroupApi;
  const scopeId = projectId ?? organizationId;
  const listPath = projectId
    ? `/projects/${projectId}/modules/stakeholders/people?kind=stakeholder`
    : organizationId ? orgResourcesPath(organizationId, ORG_STAKEHOLDERS_SECTION_KEY) : "/org-resources";
  const backLabel = projectId ? "People" : "Stakeholders";

  const [stakeholder, setStakeholder] = useState<Stakeholder | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [versions, setVersions] = useState<StakeholderVersion[] | null>(null);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [projectOrgId, setProjectOrgId] = useState<string | undefined>(undefined);
  const [typeOptions, setTypeOptions] = useState<{ value: string; label: string }[]>([]);
  const [personaOptions, setPersonaOptions] = useState<{ value: string; label: string }[]>([]);
  const [groups, setGroups] = useState<StakeholderGroup[]>([]);
  const [fetchedHint, setFetchedHint] = useState<{ key: string; hint: CadenceHint } | null>(null);
  const [editing, setEditing] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const scheme = useStakeholderScheme(projectId ? { projectId } : { orgId: organizationId ?? "" });

  // An org stakeholder opened inside a project can't be mutated through the project API.
  const readOnlyInProject = !!projectId && stakeholder?.scope === "organization";

  useEffect(() => {
    if (!scopeId || !stakeholderId) return;
    scopedApi.get(scopeId, stakeholderId).then(setStakeholder).catch((err) => {
      setLoadError(toErrorMessage(err, "This Stakeholder could not be found, or you do not have access to it."));
    });
    scopedApi.listVersions(scopeId, stakeholderId).then(setVersions).catch(() => setVersions([]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scopeId, stakeholderId]);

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
    const types = projectId
      ? projectStakeholderApi.listTypes(scopeId).then((list) => list.filter((t) => t.is_enabled).map((t) => ({ value: t.id, label: t.name })))
      : orgStakeholderTypeApi.list(scopeId).then((list) => list.filter((t) => t.is_active).map((t) => ({ value: t.id, label: t.name })));
    types.then(setTypeOptions).catch(() => setTypeOptions([]));
    // The Personas this stakeholder could represent: the project's own and org's, or the org's alone.
    const personas = projectId ? projectPersonaApi.list(scopeId) : orgPersonaApi.list(scopeId);
    personas.then((list) => setPersonaOptions(list.map((p) => ({ value: p.id, label: p.name })))).catch(() => setPersonaOptions([]));
    groupApi.list(scopeId).then(setGroups).catch(() => setGroups([]));
  }, [scopeId, projectId, groupApi]);

  // The grid position and suggested cadence for the saved levels.
  // The hint only applies to the exact pair of levels it was fetched for, so a stale one never shows.
  const influenceId = stakeholder?.influence_level_id ?? null;
  const interestId = stakeholder?.interest_level_id ?? null;
  const hintKey = influenceId && interestId ? `${influenceId}:${interestId}` : null;
  const hint = fetchedHint && fetchedHint.key === hintKey ? fetchedHint.hint : null;
  useEffect(() => {
    if (!scopeId || !influenceId || !interestId) return;
    let active = true;
    const key = `${influenceId}:${interestId}`;
    scopedApi.cadenceHint(scopeId, influenceId, interestId).then((h) => active && setFetchedHint({ key, hint: h })).catch(() => undefined);
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scopeId, influenceId, interestId]);

  async function run(action: () => Promise<Stakeholder>, successMessage: string, errorMessage = "Could not update this Stakeholder.") {
    try {
      const updated = await action();
      showToast(successMessage);
      setStakeholder(updated);
      if (scopeId && stakeholderId) void scopedApi.listVersions(scopeId, stakeholderId).then(setVersions).catch(() => undefined);
    } catch (err) {
      showToast(toErrorMessage(err, errorMessage), "error");
    }
  }

  async function saveEdit(values: StakeholderFieldValues) {
    if (!scopeId || !stakeholder) return;
    setFormError(null);
    try {
      const updated = await scopedApi.update(scopeId, stakeholder.id, values);
      showToast("Stakeholder updated.");
      setEditing(false);
      setStakeholder(updated);
      void scopedApi.listVersions(scopeId, stakeholder.id).then(setVersions).catch(() => undefined);
    } catch (err) {
      setFormError(toErrorMessage(err, "Could not update this Stakeholder."));
    }
  }

  async function hideFromProject() {
    if (!projectId || !stakeholder) return;
    try {
      await projectStakeholderApi.setVisibility(projectId, stakeholder.id, true);
      showToast(`${stakeholder.name} is hidden from this project.`);
      navigate(listPath);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not hide this Stakeholder."), "error");
    }
  }

  /** Drops the project's own "shown" override; if a parent project hides the
   * stakeholder the project can no longer open it, so return to the list. */
  async function resetVisibility() {
    if (!projectId || !stakeholder) return;
    try {
      const updated = await projectStakeholderApi.clearVisibility(projectId, stakeholder.id);
      showToast("Visibility reverted to the inherited setting.");
      if (updated.project_hidden) navigate(listPath);
      else setStakeholder(updated);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not revert this Stakeholder's visibility."), "error");
    }
  }

  async function erase() {
    if (!scopeId || !stakeholder) return;
    try {
      await scopedApi.erase(scopeId, stakeholder.id);
      showToast("Stakeholder permanently deleted.");
      navigate(listPath);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not delete this Stakeholder."), "error");
    }
  }

  const archive = useArchiveAction({
    noun: "Stakeholder",
    isArchived: stakeholder?.is_archived ?? false,
    hidden: !stakeholder || readOnlyInProject,
    archiveBody: "This Stakeholder will no longer appear in the active list. Nothing is deleted.",
    onToggle: async () => {
      if (!scopeId || !stakeholder) return;
      await run(
        () => (stakeholder.is_archived ? scopedApi.unarchive(scopeId, stakeholder.id) : scopedApi.archive(scopeId, stakeholder.id)),
        stakeholder.is_archived ? "Stakeholder unarchived." : "Stakeholder archived.",
      );
    },
  });
  const eraseAction = useConfirmedAction({
    label: "Delete permanently",
    danger: true,
    hidden: !stakeholder || readOnlyInProject,
    title: `Permanently delete ${stakeholder?.name ?? "this Stakeholder"}?`,
    message:
      "This cannot be undone. It deletes this Stakeholder's record, every version of it (including contact " +
      "information), its comments, its attachments and files, and its links to Personas. The audit trail " +
      "keeps only that a deletion happened, not who the person was.",
    requireTypedText: stakeholder?.name,
    onConfirm: erase,
  });

  const { lifecycle, dialog: lifecycleDialog } = useLifecycleTransition({
    noun: "Stakeholder",
    status: stakeholder?.status ?? "draft",
    labels: STAKEHOLDER_STATUS_LABEL,
    descriptions: STAKEHOLDER_STATUS_DESCRIPTION,
    hidden: !stakeholder || readOnlyInProject,
    activateBody: "An Active stakeholder is part of the current stakeholder register. A comment is optional.",
    onTransition: async (action, comment) => {
      if (!scopeId || !stakeholder) return;
      await run(() => scopedApi[action](scopeId, stakeholder.id, comment), TRANSITION_DONE[action]);
    },
  });

  const codeOwner = useRecordOwnerCode(stakeholder ?? {});
  if (!scopeId || !stakeholderId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (stakeholder === null) return <Spinner />;

  const linkedUser = orgUsers.find((u) => u.user_id === stakeholder.user_id);

  return (
    <DetailLayout
      record={projectId ? { projectId, artefactType: "stakeholder", artefactId: stakeholder.id } : undefined}
      organizationRecord={!projectId && organizationId ? { organizationId, artefactType: "stakeholder", artefactId: stakeholder.id } : undefined}
      activity={projectId ? <RecordActivity projectId={projectId} artefactType="stakeholder" artefactId={stakeholder.id} refreshToken={recordActivityKey(stakeholder)} /> : undefined}
      aside={
        <ArtefactLinksPanel
          projectId={projectId}
          artefactType="stakeholder"
          artefactId={stakeholder.id}
        />
      }
    >
      <RecordHeader
        recordLabel="Stakeholder"
        title={stakeholder.name}
        code={stakeholder.unique_code}
        copy={{ artefactType: "stakeholder", code: stakeholder.unique_code, projectId, organizationId }}
        tags={projectId ? <RecordTags projectId={projectId} artefactType="stakeholder" artefactId={stakeholder.id} /> : undefined}
        codeOwner={codeOwner}
        back={{ to: listPath, label: backLabel }}
        badges={
          <>
            <Badge>{STAKEHOLDER_SCOPE_LABEL[stakeholder.scope]}</Badge>
            <Badge tone={STAKEHOLDER_STATUS_TONE[stakeholder.status]}>{STAKEHOLDER_STATUS_LABEL[stakeholder.status]}</Badge>
            {stakeholder.is_archived && <Badge tone="muted">Archived</Badge>}
          </>
        }
        version={stakeholder.version_number}
        subtitle={[stakeholder.stakeholder_type_name, stakeholder.role, stakeholder.organisation_group].filter(Boolean).join(" · ") || "No type or role set"}
        onEdit={readOnlyInProject ? undefined : () => setEditing(true)}
        endState={readOnlyInProject ? undefined : {
          artefactType: "stakeholder", recordId: stakeholder.id, projectId, organizationId,
          onChanged: () => void scopedApi.get(scopeId, stakeholder.id).then(setStakeholder),
          stateLabels: STAKEHOLDER_STATUS_LABEL, refreshKey: stakeholder.status,
        }}
        actions={[archive.item, eraseAction.item]}
        lifecycle={lifecycle}
      />
      {archive.dialog}
      {lifecycleDialog}
      {eraseAction.dialog}

        {readOnlyInProject && (
          <p className="text-muted" style={{ margin: 0 }}>
            This is an organisation-wide Stakeholder shared by every project. Edit it from the{" "}
            <Link to={`/orgs/${stakeholder.organization_id}/modules/stakeholders/stakeholders/${stakeholder.id}`}>organisation view</Link>.
          </p>
        )}

        {readOnlyInProject && (
          <RecordVisibilityControl
            record={stakeholder} noun="Stakeholder" consequence="linking needs or relationships"
            onHide={hideFromProject} onReset={resetVisibility}
          />
        )}

        <DetailCard>
          {stakeholder.description && <RecordField markdown label="Description" value={stakeholder.description} />}
          {stakeholder.interests && <RecordField markdown label="Interests" value={stakeholder.interests} />}
          {stakeholder.responsibilities && <RecordField markdown label="Responsibilities" value={stakeholder.responsibilities} />}
          {stakeholder.goals_needs && <RecordField markdown label="Goals and needs" value={stakeholder.goals_needs} />}
          {stakeholder.priorities && <RecordField markdown label="Priorities" value={stakeholder.priorities} />}
          {stakeholder.constraints && <RecordField markdown label="Constraints" value={stakeholder.constraints} />}
          {stakeholder.workflows_scenarios && <RecordField markdown label="Workflows / use scenarios" value={stakeholder.workflows_scenarios} />}
          {stakeholder.contact_info && <RecordField markdown label="Contact / reference information" value={stakeholder.contact_info} />}

          <RecordFieldGroup help={STAKEHOLDERS_HELP.stakeholderInfluenceInterest} label="Influence and interest">
            <span data-testid="grid-position">
              Influence: {levelName(scheme, "influence", stakeholder.influence_level_id)} · Interest: {levelName(scheme, "interest", stakeholder.interest_level_id)}
              {hint?.quadrant && ` · ${GRID_QUADRANT_LABEL[hint.quadrant]}`}
            </span>
          </RecordFieldGroup>

          <RecordFieldGroup helpNotNeeded label="Engagement">
            <span data-testid="cadence">
              Target cadence: {stakeholder.target_cadence ? TARGET_CADENCE_LABEL[stakeholder.target_cadence] : "Not set"}
              {hint?.suggested_cadence && hint.suggested_cadence !== stakeholder.target_cadence &&
                ` (suggested by their position: ${TARGET_CADENCE_LABEL[hint.suggested_cadence]})`}
            </span>
            {stakeholder.availability_constraints && (
              <span className="text-muted">Their availability: {markdownPlainText(stakeholder.availability_constraints)}</span>
            )}
            {projectId && <span data-testid="last-engaged">Last engaged: {stakeholder.last_engaged ?? "Never"}</span>}
          </RecordFieldGroup>

          <RecordPrincipalField
            label="Owner" ariaLabel="Stakeholder owner" principal={stakeholder.owner} orgUsers={orgUsers}
            organizationId={ownerOrgId} projectId={stakeholder.scope === "project" ? projectId : undefined}
            readOnly={readOnlyInProject}
            onChange={(owner) =>
              run(() => scopedApi.update(scopeId, stakeholder.id, { owner }), "Owner updated.", "Could not update this Stakeholder's owner.")
            }
          />
          <StakeholderGroupsField
            current={stakeholder.groups}
            groups={groups}
            tier={projectId ? "project" : "organization"}
            onSave={async (groupIds) => {
              const refs = await groupApi.setStakeholderGroups(scopeId, stakeholder.id, groupIds);
              setStakeholder({ ...stakeholder, groups: refs });
              return refs;
            }}
          />
          {stakeholder.user_id && (
            <RecordFieldGroup helpNotNeeded label="Platform user">
              <span>{linkedUser?.display_name ?? "A platform user"}</span>
            </RecordFieldGroup>
          )}

          <RepresentationPanel
            heading="Represents these Personas"
            kind="persona"
            emptyText="This Stakeholder does not represent any Persona yet."
            load={() => scopedApi.listPersonas(scopeId, stakeholder.id)}
            linkFor={(persona) =>
              projectId
                ? `/projects/${projectId}/modules/stakeholders/personas/${persona.id}`
                : `/orgs/${scopeId}/modules/stakeholders/personas/${persona.id}`
            }
            edit={
              readOnlyInProject
                ? undefined
                : {
                    options: personaOptions,
                    pickerLabel: "Persona to represent",
                    onAdd: async (personaId) => {
                      await scopedApi.addPersona(scopeId, stakeholder.id, personaId);
                    },
                    onRemove: (persona) => scopedApi.removePersona(scopeId, stakeholder.id, persona.id),
                  }
            }
          />

          <HeldNeedsPanel projectId={projectId} load={() => projectNeedApi.listStakeholderNeeds(projectId ?? "", stakeholder.id)} />

          <EngagementTimelinePanel
            projectId={projectId}
            subject={{ kind: "stakeholder", id: stakeholder.id, name: stakeholder.name }}
            load={() => projectEngagementApi.listForStakeholder(projectId ?? "", stakeholder.id)}
          />
        </DetailCard>

        <VersionHistoryTable
          versions={versions}
          columns={[
            { header: "Status", render: (v) => STAKEHOLDER_STATUS_LABEL[v.status] },
            { header: "Cadence", render: (v) => (v.target_cadence ? TARGET_CADENCE_LABEL[v.target_cadence] : "—") },
            { header: "Owner", render: (v) => <PrincipalBadge principal={v.owner} placeholder="—" /> },
          ]}
        />

        <RecordDiscussion
          api={scopedApi}
          scopeId={scopeId}
          recordId={stakeholder.id}
          noun="Stakeholder"
          currentUserId={user?.id}
          attachmentsReadOnly={readOnlyInProject}
          attachmentsHint="Attachments to an organisation Stakeholder are managed from the organisation view."
        />

      {editing && (
        <StakeholderFormModal
          initial={stakeholder}
          scopeLabel={projectId ? "project" : "organisation"}
          typeOptions={typeOptions}
          scheme={scheme}
          loadHint={(influence, interest) => scopedApi.cadenceHint(scopeId, influence, interest)}
          error={formError}
          onCancel={() => { setEditing(false); setFormError(null); }}
          onSave={saveEdit}
        />
      )}

    </DetailLayout>
  );
}
