/**
 * Module: pages/ProjectStatusPage
 *
 * A project's status (`/projects/:projectId/stage-phases`): its stages, and the tabs modules add beside them
 * (`TierAModuleDefinition.projectPageTabs`, such as Governance health).
 *
 * Responsibilities:
 * - Draw the stages alone while no module adds a tab; otherwise draw the tab strip, with Stages first.
 * - Keep the tab in the address (`?view=`). With none named, open Stages once the project uses its stages and the first
 *   module tab until then.
 * - Offer a module's tab only to a person with a role in the project, which the stage usage read establishes.
 * - Title the page with the name given to its navigation entry, else "Project status".
 *
 * Design decisions: only the selected tab is mounted, so a tab that is not open reads nothing. The page names no module.
 *
 * Dependencies: `ProjectStagesTab`, `modules/projectPageTabs`, `useProjectStageUsage`, `useProjectEnabledModules`.
 */
import { useId } from "react";
import { useParams } from "react-router-dom";

import { ProjectStagesTab } from "../components/ProjectStagesTab";
import { Spinner } from "../components/Spinner";
import { Tabs, tabPanelProps, type TabDef } from "../components/Tabs";
import { useCurrentNavLabelOverride } from "../context/NavLabelValue";
import { useStrings } from "../context/TerminologyContext";
import { useProjectEnabledModules } from "../hooks/useProjectEnabledModules";
import { useProjectStageUsage } from "../hooks/useProjectStageUsage";
import { useUrlChoice } from "../hooks/useUrlFilter";
import { declaredProjectPageTabKeys, projectPageTabs } from "../modules/projectPageTabs";

/** The core tab's value in the address. */
const STAGES_TAB = "stages";

export function ProjectStatusPage() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const strings = useStrings();
  const idPrefix = useId();
  const title = useCurrentNavLabelOverride() ?? strings.stagePhases.title;
  const { modules, loaded } = useProjectEnabledModules(projectId);
  const usage = useProjectStageUsage(projectId);
  const [tabParam, setTab] = useUrlChoice("view", [STAGES_TAB, ...declaredProjectPageTabKeys("project_status")]);

  const waiting = !loaded || usage === "loading";
  const moduleTabs = waiting || usage === "unavailable" ? [] : projectPageTabs(modules, "project_status");
  const tabs: TabDef<string>[] = [{ key: STAGES_TAB, label: strings.stagePhases.stagesTab }, ...moduleTabs];
  const first = usage === "unused" && moduleTabs.length > 0 ? moduleTabs[0].key : STAGES_TAB;
  const active = tabs.some((tab) => tab.key === tabParam) ? tabParam : first;
  const moduleTab = moduleTabs.find((tab) => tab.key === active);
  const content = moduleTab ? moduleTab.render({ projectId }) : <ProjectStagesTab key={projectId} projectId={projectId} />;

  return (
    <div className="stack">
      <h1 style={{ margin: 0 }}>{title}</h1>
      {waiting ? (
        <Spinner />
      ) : moduleTabs.length === 0 ? (
        content
      ) : (
        <>
          <Tabs idPrefix={idPrefix} tabs={tabs} active={active} onChange={setTab} />
          <div key={active} {...tabPanelProps(idPrefix, active)} className="stack">{content}</div>
        </>
      )}
    </div>
  );
}
