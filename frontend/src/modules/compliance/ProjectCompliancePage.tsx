/**
 * Module: modules/compliance/ProjectCompliancePage
 *
 * The Compliance module's project-scoped view for a Project Manager or Compliance Officer (requirements doc §21 and the UI
 * parts of §7-§10, §12, §13), the route component mounted at `/projects/:projectId/modules/compliance` (`modules/registry.ts`).
 * Three `Tabs`: "Standards" (`ProjectStandardsList`, §7, drilling into `ProjectComplianceDetail`), "Evidence"
 * (`EvidencePanel`, project-wide per §13) and "Outstanding" (`OutstandingPanel`, §20/§21). The tab is in the
 * address (`?tab=evidence|outstanding`; the evidence detail page's Back link uses it) beside the tab's own search and filters,
 * which a change of tab clears. Each tab draws its own `ListPageLayout` from the frame the page gives it.
 * - Assigning a standard to the project is a Compliance Manager action on the *org* router (`router.py::create_project_compliance`),
 *   so the page fetches the project's `organization_id` once and passes it to org-router calls (as `RequirementsPage.tsx` does;
 *   no `ProjectContext` provider exists for it).
 * - Every mutating control always renders; the backend enforces `require_module_role("compliance", "compliance_officer")` and
 *   `_require_manage` and a 403 surfaces as a toast, because no endpoint gives the person's effective roles including module roles.
 * - The compliance report (§29) is read from `GET .../modules/compliance/reports?format=...` through `api.getForBlob` and
 *   `downloadBlob`, as `pages/ReportsPage.tsx` does, using the shared `ReportExportButton` (one trigger opening a PDF/CSV `Popover`).
 */
import { useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";

import type { OrgUser, Project } from "../../api/types";
import { api } from "../../api/client";
import { Spinner } from "../../components/Spinner";
import { Tabs, tabPanelProps } from "../../components/Tabs";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { downloadBlob } from "../../utils/download";
import * as complianceApi from "./api";
import { AssignStandardModal } from "./AssignStandardModal";
import { EvidencePanel } from "./EvidencePanel";
import { OutstandingPanel } from "./OutstandingPanel";
import { ProjectComplianceDetail } from "./ProjectComplianceDetail";
import type { ProjectComplianceFrame } from "./projectPageFrame";
import { ProjectStandardsList } from "./ProjectStandardsList";
import type { AssignmentRow } from "./standardFilters";
import type { ListedProjectCompliance, ProjectCompliance, ProjectComplianceStatus } from "./types";

const COMPLIANCE_TABS = ["standards", "evidence", "outstanding"] as const;
type ComplianceTabKey = (typeof COMPLIANCE_TABS)[number];

export function ProjectCompliancePage() {
  const { projectId } = useParams<{ projectId: string }>();
  const { showToast } = useToast();
  const [params, setParams] = useSearchParams();
  const tab = COMPLIANCE_TABS.find((key) => key === params.get("tab")) ?? "standards";
  const [project, setProject] = useState<Project | null>(null);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [assignments, setAssignments] = useState<ListedProjectCompliance[] | null>(null);
  const [statuses, setStatuses] = useState<ProjectComplianceStatus[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selected, setSelected] = useState<ProjectCompliance | null>(null);
  const [assigning, setAssigning] = useState(false);

  async function downloadReport(kind: complianceApi.ComplianceReportKind) {
    if (!projectId || !project) return;
    try {
      const blob = await api.getForBlob(`/api/v1/projects/${projectId}/modules/compliance/reports?format=${kind}`);
      const safeName = project.name.replace(/[\\/"\r\n\t]/g, "") || "project";
      downloadBlob(blob, `${safeName}-compliance-report.${kind}`);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not generate the compliance report."), "error");
    }
  }

  async function reload() {
    if (!projectId) return;
    try {
      const [assignmentList, statusList] = await Promise.all([
        complianceApi.listProjectCompliance(projectId),
        complianceApi.getProjectComplianceStatus(projectId),
      ]);
      setAssignments(assignmentList);
      setStatuses(statusList);
      setLoadError(null);
    } catch (err) {
      setLoadError(
        toErrorMessage(err, "The Compliance module is not enabled for this project's organisation, or you do not have access to it.")
      );
    }
  }

  useLoadOnChange(() => {
    if (!projectId) return;
    api.get<Project>(`/api/v1/projects/${projectId}`).then((proj) => {
      setProject(proj);
      api.get<OrgUser[]>(`/api/v1/orgs/${proj.organization_id}/users`).then(setOrgUsers);
    });
    void reload();
  }, [projectId]);

  if (!projectId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (assignments === null || project === null) return <Spinner />;

  if (selected) {
    const status = statuses.find((s) => s.project_compliance_id === selected.id) ?? null;
    return (
      <div className="stack">
        <ProjectComplianceDetail
          orgId={project.organization_id}
          projectId={projectId}
          assignment={selected}
          status={status}
          orgUsers={orgUsers}
          onBack={() => setSelected(null)}
          onArchiveToggled={async (updated) => {
            setSelected(updated);
            await reload();
          }}
          onMigrated={async (result) => {
            setSelected(result.new_project_compliance);
            await reload();
          }}
        />
      </div>
    );
  }

  const rows: AssignmentRow[] = assignments.map((assignment) => ({
    assignment,
    status: statuses.find((s) => s.project_compliance_id === assignment.id) ?? null,
  }));

  const frame: ProjectComplianceFrame = {
    title: "Compliance",
    tabs: (
      <Tabs<ComplianceTabKey>
        idPrefix="project-compliance"
        active={tab}
        // The filters in the address belong to the tab being left.
        onChange={(next) => setParams(next === "standards" ? {} : { tab: next }, { replace: true })}
        tabs={[
          { key: "standards", label: "Standards" },
          { key: "evidence", label: "Evidence" },
          { key: "outstanding", label: "Outstanding" },
        ]}
      />
    ),
    contentProps: tabPanelProps("project-compliance", tab),
  };

  return (
    <div className="stack">
      {tab === "standards" && (
        <ProjectStandardsList
          frame={frame} rows={rows} onOpen={setSelected} onAssign={() => setAssigning(true)} onDownload={downloadReport}
        />
      )}
      {tab === "evidence" && <EvidencePanel projectId={projectId} frame={frame} />}
      {tab === "outstanding" && <OutstandingPanel projectId={projectId} orgId={project.organization_id} frame={frame} />}

      {assigning && (
        <AssignStandardModal
          orgId={project.organization_id}
          onCancel={() => setAssigning(false)}
          onSave={async (values) => {
            try {
              // The default, primary assignment path — works for a
              // plain Project Manager with no `compliance_officer` grant,
              // not gated behind it.
              await complianceApi.createProjectComplianceAsProjectManager(projectId, values);
              showToast("Standard assigned to project.");
              setAssigning(false);
              await reload();
            } catch (err) {
              showToast(toErrorMessage(err, "Could not assign standard."), "error");
            }
          }}
        />
      )}
    </div>
  );
}
