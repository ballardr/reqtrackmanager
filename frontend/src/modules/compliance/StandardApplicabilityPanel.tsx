/**
 * Module: modules/compliance/StandardApplicabilityPanel
 *
 * The "applies to all projects by default, except..." UI, Compliance-Manager-only, rendered in `StandardWorkspacePage.tsx`'s
 * Overview section. It is the secondary, org-wide-mandate surface: a project normally acquires a standard through
 * `ProjectCompliancePage.tsx`'s "Assign standard" flow (`createProjectComplianceAsProjectManager`, available to a plain Project
 * Manager), which this panel does not affect.
 * - A `ToggleSwitch` for `ComplianceStandard.applicability_default`, the control `MappingTypesPanel.tsx` uses for
 *   `implies_equivalence` (one component per pattern).
 * - An excluded-projects `DirectoryTable` (small caller-owned rows, with no search or pagination because an exclusion list stays
 *   small), plus a Modal "Exclude a project" flow requiring a reason, in the shape of `EvidencePanel.tsx`'s `RevalidateModal`
 *   (reason textarea, Cancel and Confirm) for a justification-carrying action, not the `ConfirmDialog` tiers of an irreversible delete.
 */
import { useState } from "react";

import type { OrgUser, ProjectListItem } from "../../api/types";
import { api } from "../../api/client";
import { DEFAULT_LIST_CAP } from "../../components/CappedList";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { Modal } from "../../components/Modal";
import { Spinner } from "../../components/Spinner";
import { ToggleSwitch } from "../../components/ToggleSwitch";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import * as complianceApi from "./api";
import type { ComplianceStandard, ComplianceStandardDefaultExclusion } from "./types";
import { userDisplayName } from "./types";
import { TextAreaField } from "../../components/FormFields";
import { FormActions } from "../../components/FormActions";
import { LabeledSelect } from "../../components/LabeledSelect";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useTableSort } from "../../hooks/useTableSort";
import { useUrlText } from "../../hooks/useUrlFilter";
import { useStrings } from "../../context/TerminologyContext";
import { markdownPlainText } from "../../utils/markdownPlain";

const NO_EXCLUSIONS: ComplianceStandardDefaultExclusion[] = [];

export function StandardApplicabilityPanel({
  standard,
  onStandardChanged,
}: {
  standard: ComplianceStandard;
  onStandardChanged: (updated: ComplianceStandard) => void;
}) {
  const { showToast } = useToast();
  const [exclusions, setExclusions] = useState<ComplianceStandardDefaultExclusion[] | null>(null);
  const [projects, setProjects] = useState<ProjectListItem[] | null>(null);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [toggling, setToggling] = useState(false);
  const [excluding, setExcluding] = useState(false);
  const [search, setSearch] = useUrlText("excluded_search");

  const appliesToAll = standard.applicability_default === "applies_to_all_projects";

  async function reload() {
    const [loadedExclusions, loadedProjects, loadedUsers] = await Promise.all([
      complianceApi.listStandardDefaultExclusions(standard.organization_id, standard.id),
      api.get<ProjectListItem[]>(`/api/v1/projects?organization_id=${standard.organization_id}`),
      api.get<OrgUser[]>(`/api/v1/orgs/${standard.organization_id}/users`),
    ]);
    setExclusions(loadedExclusions);
    setProjects(loadedProjects);
    setOrgUsers(loadedUsers);
  }

  useLoadOnChange(reload, [standard.organization_id, standard.id]);

  async function handleToggle(next: boolean) {
    setToggling(true);
    try {
      const updated = await complianceApi.updateStandardApplicabilityDefault(
        standard.organization_id, standard.id, next ? "applies_to_all_projects" : "opt_in"
      );
      onStandardChanged(updated);
      showToast(
        next
          ? "This standard now applies to all projects by default."
          : "This standard is back to opt-in, per-project assignment."
      );
      await reload();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update the applicability default."), "error");
    } finally {
      setToggling(false);
    }
  }

  async function handleRemoveExclusion(projectId: string) {
    try {
      await complianceApi.removeStandardDefaultExclusion(standard.organization_id, standard.id, projectId);
      showToast("Project removed from the exclusion list.");
      await reload();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not remove the exclusion."), "error");
    }
  }

  const excludedProjectIds = new Set((exclusions ?? []).map((e) => e.project_id));
  const projectName = (projectId: string) => projects?.find((p) => p.id === projectId)?.name ?? projectId;
  const table = useTableSort(exclusions ?? NO_EXCLUSIONS, {
    project: (row) => projectName(row.project_id),
    reason: (row) => row.reason,
    excluded_by: (row) => userDisplayName(orgUsers, row.excluded_by),
  });

  const columns: DirectoryColumn<ComplianceStandardDefaultExclusion>[] = [
    { key: "project", label: "Project", sortable: true, render: (row) => projectName(row.project_id) },
    { key: "reason", label: "Reason", sortable: true, render: (row) => markdownPlainText(row.reason) },
    { key: "excluded_by", label: "Excluded by", sortable: true, render: (row) => userDisplayName(orgUsers, row.excluded_by) },
    {
      key: "actions",
      label: "",
      render: (row) => (
        <button className="btn" onClick={() => handleRemoveExclusion(row.project_id)}>
          Remove
        </button>
      ),
    },
  ];

  return (
    <div className="card stack">
      <h2 style={{ margin: 0, fontSize: "1rem" }}>Applicability default</h2>
      <p className="text-muted" style={{ margin: 0 }}>
        By default, projects opt in to this standard one at a time (the ordinary, everyday path — see "Assign
        standard" on a project's own Compliance page). Switch this on to make it a centrally-mandated standard that
        applies to every project in this organisation by default, except any you explicitly exclude below.
      </p>
      <ToggleSwitch
        checked={appliesToAll}
        onChange={handleToggle}
        disabled={toggling}
        label="Applies to all projects by default"
      />
      {appliesToAll && (
        <div className="stack">
          <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <h3 style={{ margin: 0, fontSize: "0.9rem" }}>Excluded projects</h3>
            <button className="btn" onClick={() => setExcluding(true)} disabled={projects === null}>
              Exclude a project
            </button>
          </div>
          {exclusions === null ? (
            <Spinner />
          ) : (
            <FilteredRows
              sectionKey="compliance.standardExclusions" rows={table.rows} noun="excluded projects" search={search} onSearch={setSearch} searchAbove={DEFAULT_LIST_CAP}
              searchPlaceholder="Search by project or reason" searchText={(row) => [projectName(row.project_id), markdownPlainText(row.reason)]}
            >
              {(matching) => (
                <DirectoryTable
                  ariaLabel="Projects excluded from this standard's default"
                  columns={columns}
                  rows={matching}
                  sort={table.sort}
                  onSort={table.onSort}
                  rowKey={(row) => row.id}
                  emptyState={<p className="text-muted">No projects are excluded — every project in this organisation is in scope.</p>}
                />
              )}
            </FilteredRows>
          )}
        </div>
      )}
      {excluding && projects && (
        <ExcludeProjectModal
          candidateProjects={projects.filter((p) => !excludedProjectIds.has(p.id))}
          onCancel={() => setExcluding(false)}
          onSave={async (values) => {
            try {
              await complianceApi.excludeProjectFromStandardDefault(standard.organization_id, standard.id, values);
              showToast("Project excluded.");
              setExcluding(false);
              await reload();
            } catch (err) {
              showToast(toErrorMessage(err, "Could not exclude this project."), "error");
            }
          }}
        />
      )}
    </div>
  );
}

function ExcludeProjectModal({
  candidateProjects,
  onCancel,
  onSave,
}: {
  candidateProjects: ProjectListItem[];
  onCancel: () => void;
  onSave: (values: { project_id: string; reason: string }) => void;
}) {
  const strings = useStrings();
  const [projectId, setProjectId] = useState("");
  const [reason, setReason] = useState("");

  return (
    <Modal title="Exclude a project" onClose={onCancel}>
      <div className="stack">
        {candidateProjects.length === 0 ? (
          <p className="text-muted">Every project in this organisation is already excluded, or none exist.</p>
        ) : (
          <LabeledSelect helpNotNeeded required
            label={strings.filters.project}
            value={projectId}
            onChange={setProjectId}
            options={candidateProjects.map((p) => ({ value: p.id, label: p.name }))}
            placeholder="Select a project…"
          />
        )}
        <TextAreaField markdown="simple" helpNotNeeded required label="Reason" value={reason} onChange={setReason} />
        <FormActions
          onCancel={onCancel}
          onSave={() => onSave({ project_id: projectId, reason })}
          saveLabel="Exclude"
          saveDisabled={!projectId || !reason.trim()}
        />
      </div>
    </Modal>
  );
}
