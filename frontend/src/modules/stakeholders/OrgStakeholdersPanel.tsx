/**
 * Module: modules/stakeholders/OrgStakeholdersPanel
 *
 * An organisation's own Stakeholders (one live, shared record every project can see), rendered as an
 * `OrgResourcesPage` `ResourceMenu` group (`module.ts`'s `orgResourceSections`).
 *
 * Placement mirrors `OrgPersonasPanel`: an organisation stakeholder is content its owners work with and projects
 * reuse, not configuration; the Stakeholder types and scoring levels are the configuration and live on
 * `orgAdminSections`. The list, filter and create UI is the shared `StakeholderListView`.
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "../../api/client";
import type { OrgUser } from "../../api/types";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useMayCreateRecord } from "../../hooks/useMayCreateRecord";
import { showsEnded } from "../../utils/endedFilter";
import { orgStakeholderApi, orgStakeholderGroupApi, orgStakeholderTypeApi } from "./api";
import { createStakeholderWithGroups } from "./createStakeholder";
import { StakeholderListView } from "./StakeholderListView";
import type { PersonaTypeDefinition, Stakeholder, StakeholderGroup } from "./types";
import { useStakeholderScheme } from "./useStakeholderScheme";

export function OrgStakeholdersPanel({ orgId }: { orgId: string }) {
  const navigate = useNavigate();
  const { showToast } = useToast();
  const mayCreate = useMayCreateRecord({ organizationId: orgId }, "stakeholder");
  const [stakeholders, setStakeholders] = useState<Stakeholder[] | null>(null);
  const [types, setTypes] = useState<PersonaTypeDefinition[]>([]);
  const [groups, setGroups] = useState<StakeholderGroup[]>([]);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [includeArchived, setIncludeArchived] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");
  const listEnded = showsEnded(includeArchived, statusFilter);
  const scheme = useStakeholderScheme({ orgId });

  const [refreshKey, setRefreshKey] = useState(0);
  const reload = () => setRefreshKey((k) => k + 1);

  useEffect(() => {
    let active = true;
    Promise.all([
      orgStakeholderApi.list(orgId, { include_archived: listEnded }),
      orgStakeholderTypeApi.list(orgId),
      orgStakeholderGroupApi.list(orgId).catch(() => [] as StakeholderGroup[]),
    ])
      .then(([list, typeList, groupList]) => {
        if (!active) return;
        setStakeholders(list);
        setTypes(typeList);
        setGroups(groupList);
        setLoadError(null);
      })
      .catch((err) => {
        if (active) setLoadError(toErrorMessage(err, "The Stakeholders & Personas module is not enabled for this organisation, or you do not have access to it."));
      });
    return () => {
      active = false;
    };
  }, [orgId, listEnded, refreshKey]);

  useEffect(() => {
    api.get<OrgUser[]>(`/api/v1/orgs/${orgId}/users`).then(setOrgUsers).catch(() => setOrgUsers([]));
  }, [orgId]);

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (stakeholders === null) return <Spinner />;

  return (
    <StakeholderListView
      stakeholders={stakeholders}
      ariaLabel="Organisation stakeholders"
      sectionKey="stakeholders.orgStakeholders.list"
      scopeLabel="organisation"
      emptyText="No organisation-scoped Stakeholders recorded yet."
      showScope={false}
      typeOptions={types.filter((t) => t.is_active).map((t) => ({ value: t.id, label: t.name }))}
      scheme={scheme}
      groups={groups}
      groupTier="organization"
      orgUsers={orgUsers}
      loadHint={(influence, interest) => orgStakeholderApi.cadenceHint(orgId, influence, interest)}
      includeArchived={includeArchived}
      onIncludeArchivedChange={setIncludeArchived}
      statusFilter={statusFilter}
      onStatusFilterChange={setStatusFilter}
      exportRecords={{ organizationId: orgId, onImported: reload }}
      onOpen={(s) => navigate(`/orgs/${orgId}/modules/stakeholders/stakeholders/${s.id}`)}
      onCreate={mayCreate ? async (values, groupIds) => {
        const warning = await createStakeholderWithGroups(
          (v) => orgStakeholderApi.create(orgId, v),
          (id, ids) => orgStakeholderGroupApi.setStakeholderGroups(orgId, id, ids),
          values, groupIds,
        );
        showToast("Stakeholder created.");
        if (warning) showToast(warning, "error");
        reload();
      } : undefined}
      onCreateFromUser={mayCreate ? async (values) => {
        await orgStakeholderApi.createFromUser(orgId, values);
        showToast("Stakeholder created from user.");
        reload();
      } : undefined}
    />
  );
}
