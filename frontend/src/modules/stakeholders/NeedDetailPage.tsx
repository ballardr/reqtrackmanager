/**
 * Module: modules/stakeholders/NeedDetailPage
 *
 * A single Stakeholder Need's detail (`/projects/:projectId/modules/stakeholders/needs/:needId`): the need and its
 * rationale, lifecycle, owner, the Stakeholders and Personas that have it ("has need"), the Requirements it gave rise
 * to ("gives rise to"), versions, attachments and comments. Built from the shared parts of `StakeholderDetailPage`;
 * the link lists are `RepresentationPanel`s. A need is project-scoped only, so there is no organisation route.
 *
 * Mutating controls always render whatever the role; the backend enforces `stakeholder_need_owner` and a 403 surfaces
 * as a toast.
 */
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { api } from "../../api/client";
import type { OrgUser, Project, Requirement } from "../../api/types";
import { ArtefactLinksPanel } from "../../components/ArtefactLinksPanel";
import { RecordActivity } from "../../components/RecordActivity";
import { recordActivityKey } from "../../components/recordActivityKey";
import { RecordTags } from "../../components/RecordTags";
import { DetailLayout } from "../../components/DetailLayout";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { Spinner } from "../../components/Spinner";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { projectNeedApi, projectPersonaApi, projectStakeholderApi } from "./api";
import { NeedFormModal } from "./NeedFormModal";
import { RecordField, RecordPrincipalField, VersionHistoryTable } from "../../components/RecordDetailParts";
import { RecordDiscussion } from "../../components/RecordDiscussion";
import { RecordHeader } from "../../components/RecordHeader";
import { useLifecycleTransition, type LifecycleAction } from "../../components/useLifecycleTransition";
import { useArchiveAction } from "../../components/useConfirmedAction";
import { RepresentationPanel } from "./RepresentationPanel";
import type { Need, NeedFieldValues, NeedHolderKind, NeedVersion } from "./types";
import { NEED_STATUS_DESCRIPTION, NEED_STATUS_LABEL, NEED_STATUS_TONE } from "./types";
import { Badge } from "../../components/Badge";
import { DetailCard } from "../../components/DetailCard";

const TRANSITION_DONE: Record<LifecycleAction, string> = {
  activate: "Stakeholder Need activated.",
};

type Option = { value: string; label: string };

export function NeedDetailPage() {
  const { projectId, needId } = useParams<{ projectId: string; needId: string }>();
  const { user } = useAuth();
  const { showToast } = useToast();
  const [need, setNeed] = useState<Need | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [versions, setVersions] = useState<NeedVersion[] | null>(null);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [organizationId, setOrganizationId] = useState<string | undefined>(undefined);
  const [stakeholderOptions, setStakeholderOptions] = useState<Option[]>([]);
  const [personaOptions, setPersonaOptions] = useState<Option[]>([]);
  const [requirementOptions, setRequirementOptions] = useState<Option[]>([]);
  const [editing, setEditing] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    if (!projectId || !needId) return;
    projectNeedApi.get(projectId, needId).then(setNeed).catch((err) => {
      setLoadError(toErrorMessage(err, "This Stakeholder Need could not be found, or you do not have access to it."));
    });
    projectNeedApi.listVersions(projectId, needId).then(setVersions).catch(() => setVersions([]));
  }, [projectId, needId]);

  useEffect(() => {
    if (!projectId) return;
    api.get<Project>(`/api/v1/projects/${projectId}`).then((p) => setOrganizationId(p.organization_id)).catch(() => undefined);
    // Candidates for the link pickers: the project's visible Stakeholders/Personas and its Requirements.
    projectStakeholderApi.list(projectId).then((list) => setStakeholderOptions(list.map((s) => ({ value: s.id, label: s.name })))).catch(() => setStakeholderOptions([]));
    projectPersonaApi.list(projectId).then((list) => setPersonaOptions(list.map((p) => ({ value: p.id, label: p.name })))).catch(() => setPersonaOptions([]));
    api
      .get<Requirement[]>(`/api/v1/projects/${projectId}/requirements`)
      .then((list) => setRequirementOptions(list.map((r) => ({ value: r.id, label: `${r.unique_code} ${r.name}` }))))
      .catch(() => setRequirementOptions([]));
  }, [projectId]);

  useEffect(() => {
    if (!organizationId) return;
    api.get<OrgUser[]>(`/api/v1/orgs/${organizationId}/users`).then(setOrgUsers).catch(() => setOrgUsers([]));
  }, [organizationId]);

  async function run(action: () => Promise<Need>, successMessage: string, errorMessage = "Could not update this Stakeholder Need.") {
    if (!projectId || !needId) return;
    try {
      const updated = await action();
      showToast(successMessage);
      setNeed(updated);
      void projectNeedApi.listVersions(projectId, needId).then(setVersions).catch(() => undefined);
    } catch (err) {
      showToast(toErrorMessage(err, errorMessage), "error");
    }
  }

  async function saveEdit(values: NeedFieldValues) {
    if (!projectId || !need) return;
    setFormError(null);
    try {
      const updated = await projectNeedApi.update(projectId, need.id, values);
      showToast("Stakeholder Need updated.");
      setEditing(false);
      setNeed(updated);
      void projectNeedApi.listVersions(projectId, need.id).then(setVersions).catch(() => undefined);
    } catch (err) {
      setFormError(toErrorMessage(err, "Could not update this Stakeholder Need."));
    }
  }

  const archive = useArchiveAction({
    noun: "Stakeholder Need",
    isArchived: need?.is_archived ?? false,
    hidden: !need,
    archiveBody: "This Stakeholder Need will no longer appear in the active list. Nothing is deleted.",
    onToggle: async () => {
      if (!projectId || !need) return;
      await run(
        () => (need.is_archived ? projectNeedApi.unarchive(projectId, need.id) : projectNeedApi.archive(projectId, need.id)),
        need.is_archived ? "Stakeholder Need unarchived." : "Stakeholder Need archived.",
      );
    },
  });

  const { lifecycle, dialog: lifecycleDialog } = useLifecycleTransition({
    noun: "Stakeholder Need",
    status: need?.status ?? "draft",
    labels: NEED_STATUS_LABEL,
    descriptions: NEED_STATUS_DESCRIPTION,
    hidden: !need,
    activateBody: "An Active need is part of the current set of stakeholder needs. A comment is optional.",
    onTransition: async (action, comment) => {
      if (!projectId || !need) return;
      await run(() => projectNeedApi[action](projectId, need.id, comment), TRANSITION_DONE[action]);
    },
  });

  if (!projectId || !needId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (need === null) return <Spinner />;

  const holderPanel = (kind: NeedHolderKind, heading: string, emptyText: string, pickerLabel: string, options: Option[]) => (
    <RepresentationPanel
      heading={heading}
      kind={kind}
      emptyText={emptyText}
      load={async () => (await projectNeedApi.listHolders(projectId, need.id)).filter((h) => h.kind === kind)}
      linkFor={(holder) => `/projects/${projectId}/modules/stakeholders/${kind === "stakeholder" ? "stakeholders" : "personas"}/${holder.id}`}
      edit={{
        options,
        pickerLabel,
        onAdd: async (id) => {
          await projectNeedApi.addHolder(projectId, need.id, kind, id);
        },
        onRemove: (holder) => projectNeedApi.removeHolder(projectId, need.id, kind, holder.id),
      }}
    />
  );

  return (
    <DetailLayout
      record={projectId ? { projectId, artefactType: "stakeholder_need", artefactId: need.id } : undefined}
      activity={projectId ? <RecordActivity projectId={projectId} artefactType="stakeholder_need" artefactId={need.id} refreshToken={recordActivityKey(need)} /> : undefined}
      aside={
        <ArtefactLinksPanel
          projectId={projectId}
          artefactType="stakeholder_need"
          artefactId={need.id}
        />
      }
    >
      <RecordHeader
        recordLabel="Stakeholder Need"
        title={need.name}
        code={need.unique_code}
        copy={{ artefactType: "stakeholder_need", code: need.unique_code, projectId }}
        tags={projectId ? <RecordTags projectId={projectId} artefactType="stakeholder_need" artefactId={need.id} /> : undefined}
        back={{ to: `/projects/${projectId}/modules/stakeholders/needs`, label: "Needs" }}
        badges={
          <>
            <Badge tone={NEED_STATUS_TONE[need.status]}>{NEED_STATUS_LABEL[need.status]}</Badge>
            {need.is_archived && <Badge tone="muted">Archived</Badge>}
          </>
        }
        version={need.version_number}
        onEdit={() => setEditing(true)}
        endState={{
          artefactType: "stakeholder_need", recordId: need.id, projectId,
          onChanged: () => void projectNeedApi.get(projectId, need.id).then(setNeed),
          stateLabels: NEED_STATUS_LABEL, refreshKey: need.status,
        }}
        actions={[archive.item]}
        lifecycle={lifecycle}
      />
      {archive.dialog}
      {lifecycleDialog}

        <DetailCard>
          {need.description && <RecordField markdown label="Need" value={need.description} />}
          {need.rationale && <RecordField markdown label="Rationale" value={need.rationale} />}

          <RecordPrincipalField
            label="Owner" ariaLabel="Need owner" principal={need.owner} orgUsers={orgUsers} organizationId={organizationId}
            projectId={projectId}
            readOnly={false}
            onChange={(owner) =>
              run(() => projectNeedApi.update(projectId, need.id, { owner }), "Owner updated.", "Could not update this Stakeholder Need's owner.")
            }
          />

          {holderPanel("stakeholder", "Stakeholders with this need", "No Stakeholder has this need yet.", "Stakeholder with this need", stakeholderOptions)}
          {holderPanel("persona", "Personas with this need", "No Persona has this need yet.", "Persona with this need", personaOptions)}

          <RepresentationPanel
            heading="Requirements it gave rise to"
            emptyText="No Requirement has come from this need yet."
            load={async () =>
              (await projectNeedApi.listRequirements(projectId, need.id)).map((r) => ({
                link_id: r.link_id, id: r.id, unique_code: r.unique_code, name: r.title, scope: "project" as const,
              }))
            }
            linkFor={(requirement) => `/projects/${projectId}/requirements/${requirement.id}`}
            edit={{
              options: requirementOptions,
              pickerLabel: "Requirement it gave rise to",
              onAdd: async (requirementId) => {
                await projectNeedApi.addRequirement(projectId, need.id, requirementId);
              },
              onRemove: (requirement) => projectNeedApi.removeRequirement(projectId, need.id, requirement.id),
            }}
          />
        </DetailCard>

        <VersionHistoryTable versions={versions} columns={[
          { header: "Status", render: (v) => NEED_STATUS_LABEL[v.status] },
          { header: "Owner", render: (v) => <PrincipalBadge principal={v.owner} placeholder="—" /> },
        ]} />

        <RecordDiscussion
          api={projectNeedApi}
          scopeId={projectId}
          recordId={need.id}
          noun="Stakeholder Need"
          currentUserId={user?.id}
          attachmentsReadOnly={false}
        />

      {editing && (
        <NeedFormModal
          initial={need}
          error={formError}
          onCancel={() => { setEditing(false); setFormError(null); }}
          onSave={saveEdit}
        />
      )}
    </DetailLayout>
  );
}
