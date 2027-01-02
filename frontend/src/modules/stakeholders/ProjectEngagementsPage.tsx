/**
 * Module: modules/stakeholders/ProjectEngagementsPage
 *
 * The project's Engagement log, mounted at `/projects/:projectId/modules/stakeholders/engagements` (`module.ts`, the
 * "Engagements" nav-rail entry). An engagement is project-scoped only, so there is no scope column; the list, filter
 * and create UI is the shared `RecordListView`, with the channel as its "type" column and filter. An engagement has no
 * status or archive, so those controls are left out. Filters the list cannot apply client-side (a participant, a
 * covered Persona, a date range, retention due) go to the API and refetch.
 *
 * It is also the landing route for a research finding (`?finding=<id>`, the path the module registers for the
 * `research_finding` artefact type): the finding's engagement is looked up and the page redirects there, so a link to
 * a finding from the Links panel never dead-ends.
 */
import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";

import { FilterCheckbox, FilterField } from "../../components/FilterPanel";
import { FilterSelect } from "../../components/FilterSelect";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { projectEngagementApi, projectPersonaApi, projectResearchApi, projectStakeholderApi, type EngagementListFilters } from "./api";
import { EngagementFormModal } from "./EngagementFormModal";
import { RecordListView } from "./RecordListView";
import type { Engagement, EngagementFieldValues } from "./types";
import { ENGAGEMENT_CHANNEL_LABEL } from "./types";
import { Badge } from "../../components/Badge";
import { useCommitQuickLinks } from "../../hooks/useCommitQuickLinks";
import { useCommitTags } from "../../hooks/useCommitTags";
import { useCreatedToast } from "../../hooks/useCreatedToast";
import { useMayCreateRecord } from "../../hooks/useMayCreateRecord";
import { rowProjectId } from "../../api/projectScope";
import { useProjectScope } from "../../hooks/useProjectScope";
import { useTagFilter } from "../../hooks/useTagFilter";
import { useStrings } from "../../context/TerminologyContext";

type Option = { value: string; label: string };

/** An engagement as the shared list reads it: `name` is its title. */
type EngagementRow = Engagement & { name: string };

export function ProjectEngagementsPage() {
  const strings = useStrings();
  const { projectId } = useParams<{ projectId: string }>();
  const [searchParams] = useSearchParams();
  const findingId = searchParams.get("finding");
  const navigate = useNavigate();
  const commitQuickLinks = useCommitQuickLinks(projectId ?? "", "engagement");
  const commitTags = useCommitTags(projectId ?? "", "engagement");
  const mayCreate = useMayCreateRecord({ projectId }, "engagement");
  const announceCreated = useCreatedToast(projectId ?? "", "engagement");
  const tagFilter = useTagFilter();
  const projectScope = useProjectScope(projectId);
  const [engagements, setEngagements] = useState<EngagementRow[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [filters, setFilters] = useState<EngagementListFilters>({});
  const [stakeholderOptions, setStakeholderOptions] = useState<Option[]>([]);
  const [personaOptions, setPersonaOptions] = useState<Option[]>([]);

  const [refreshKey, setRefreshKey] = useState(0);
  const reload = () => setRefreshKey((k) => k + 1);
  const setFilter = (patch: Partial<EngagementListFilters>) => setFilters((current) => ({ ...current, ...patch }));

  // A finding link lands here: send the viewer to the engagement the finding belongs to.
  useEffect(() => {
    if (!projectId || !findingId) return;
    projectResearchApi
      .getFinding(projectId, findingId)
      .then((finding) => navigate(`/projects/${projectId}/modules/stakeholders/engagements/${finding.engagement_id}#finding-${finding.id}`, { replace: true }))
      .catch((err) => setLoadError(toErrorMessage(err, "This finding could not be found, or research extras are not enabled for this project.")));
  }, [projectId, findingId, navigate]);

  useEffect(() => {
    if (!projectId || findingId) return;
    let active = true;
    projectEngagementApi
      .list(projectId, { ...filters, ...tagFilter.listFilters, project_scope: projectScope.scope })
      .then((list) => {
        if (!active) return;
        setEngagements(list.map((e) => ({ ...e, name: e.title })));
        setLoadError(null);
      })
      .catch((err) => {
        if (active) setLoadError(toErrorMessage(err, "The Stakeholders & Personas module is not enabled for this project, or you do not have access to its engagements."));
      });
    return () => {
      active = false;
    };
  }, [projectId, findingId, filters, refreshKey, tagFilter.listFilters, projectScope.scope]);

  useEffect(() => {
    if (!projectId) return;
    projectStakeholderApi.list(projectId).then((list) => setStakeholderOptions(list.map((s) => ({ value: s.id, label: s.name })))).catch(() => setStakeholderOptions([]));
    projectPersonaApi.list(projectId).then((list) => setPersonaOptions(list.map((p) => ({ value: p.id, label: p.name })))).catch(() => setPersonaOptions([]));
  }, [projectId]);

  if (!projectId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (engagements === null) return <Spinner />;

  const filterSelect = (label: string, value: string | undefined, options: Option[], onChange: (next: string | undefined) => void, allLabel: string) => (
    <FilterSelect
      label={label}
      value={value ?? ""}
      onChange={(v) => onChange(v || undefined)}
      allLabel={allLabel}
      options={options.map((o) => ({ value: o.value, label: o.label }))}
    />
  );

  return (
    <div className="stack">
      <RecordListView<EngagementRow, EngagementFieldValues>
        page={{ title: "Engagements" }}
        exportRecords={{
          projectId, recordType: "engagement", onImported: reload,
          extraParams: {
            ...(filters.stakeholder_id ? { stakeholder_id: filters.stakeholder_id } : {}),
            ...(filters.persona_id ? { persona_id: filters.persona_id } : {}),
            ...(filters.date_from ? { date_from: filters.date_from } : {}),
            ...(filters.date_to ? { date_to: filters.date_to } : {}),
            ...(filters.retention_due ? { retention_due: "true" } : {}),
          },
        }}
        records={engagements}
        ariaLabel="Engagements"
        sectionKey="stakeholders.engagements.list"
        noun="Engagement"
        newLabel="Log engagement"
        scopeLabel="project"
        emptyText="No engagements logged for this project yet."
        showScope={false}
        typeName={(e) => ENGAGEMENT_CHANNEL_LABEL[e.channel]}
        typeLabel="Channel"
        searchText={(e) => `${e.unique_code} ${e.title} ${e.summary}`}
        columnsBeforeType={[
          { key: "date", label: "Date", sortable: true, hideBelow: false, sortValue: (e) => e.engagement_date, render: (e) => e.engagement_date },
        ]}
        columnsAfterScope={[
          { key: "participants", label: "Participants", sortable: true, sortValue: (e) => e.participant_count + e.anonymous_participant_count, render: (e) => e.participant_count + e.anonymous_participant_count },
          {
            key: "retention", label: "Retention", sortable: true, sortValue: (e) => e.retain_until,
            render: (e) => (e.retention_due ? <Badge tone="warning">Review due</Badge> : e.retain_until ? `Until ${e.retain_until}` : "—"),
          },
        ]}
        extraFilters={
          <>
            {filterSelect("Participant", filters.stakeholder_id, stakeholderOptions, (next) => setFilter({ stakeholder_id: next }), "Anyone")}
            {filterSelect("Persona covered", filters.persona_id, personaOptions, (next) => setFilter({ persona_id: next }), "Any persona")}
            <FilterField label={strings.filters.from}>
              <input className="input" type="date" aria-label="From date" value={filters.date_from ?? ""} onChange={(e) => setFilter({ date_from: e.target.value || undefined })} />
            </FilterField>
            <FilterField label={strings.filters.to}>
              <input className="input" type="date" aria-label="To date" value={filters.date_to ?? ""} onChange={(e) => setFilter({ date_to: e.target.value || undefined })} />
            </FilterField>
            <FilterCheckbox label="Retention review due" checked={filters.retention_due === true} onChange={(next) => setFilter({ retention_due: next ? true : undefined })} />
          </>
        }
        onOpen={(e) => navigate(`/projects/${rowProjectId(e, projectId)}/modules/stakeholders/engagements/${e.id}`)}
        tagFilter={{ projectId, filter: tagFilter }}
        placementType="engagement"
        projectScope={projectScope}
        onCreate={mayCreate ? async (values, quickLinks, tags) => {
          const created = await projectEngagementApi.create(projectId, values);
          announceCreated("Engagement", created, "logged");
          // Read the list after the links, tags and places exist, so its extra columns include them.
          try {
            await commitQuickLinks(created.id, quickLinks);
            await commitTags(created.id, tags);
          } finally {
            reload();
          }
        } : undefined}
        renderCreateModal={(props) => (
          <EngagementFormModal projectId={projectId} error={props.error} onCancel={props.onCancel} onSave={props.onSave} />
        )}
      />
    </div>
  );
}
