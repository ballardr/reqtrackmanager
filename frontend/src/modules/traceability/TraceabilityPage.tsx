/**
 * Module: modules/traceability/TraceabilityPage
 *
 * A project's Traceability page (`/projects/:projectId/modules/traceability/overview`): Coverage, Matrices and
 * Hierarchy tabs, each offered only while its part is in effect.
 *
 * Responsibilities:
 * - Offer Coverage while rules or matrices are on, Matrices while matrices are on and Hierarchy while rules are on.
 * - Keep the tab in the address.
 *
 * Dependencies: `useProjectSubComponentEnabled`, `Tabs`, the three tab components.
 */
import { useId } from "react";
import { useParams } from "react-router-dom";

import { Spinner } from "../../components/Spinner";
import { Tabs, tabPanelProps, type TabDef } from "../../components/Tabs";
import { useCurrentNavLabelOverride } from "../../context/NavLabelValue";
import { useProjectSubComponentEnabled } from "../../hooks/useSubComponentEnabled";
import { useUrlChoice } from "../../hooks/useUrlFilter";
import { CoverageTab } from "./CoverageTab";
import { HierarchyTab } from "./HierarchyTab";
import { MatricesTab } from "./MatricesTab";

type TabKey = "coverage" | "matrices" | "hierarchy";

const TAB_KEYS: readonly TabKey[] = ["coverage", "matrices", "hierarchy"];

const TAB_LABEL: Record<TabKey, string> = { coverage: "Coverage", matrices: "Matrices", hierarchy: "Hierarchy" };

export function TraceabilityPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const idPrefix = useId();
  const navName = useCurrentNavLabelOverride();
  const rulesOn = useProjectSubComponentEnabled(projectId, "traceability", "traceability_rules");
  const matricesOn = useProjectSubComponentEnabled(projectId, "traceability", "traceability_matrices");
  const [tabParam, setTab] = useUrlChoice("view", TAB_KEYS);

  if (!projectId) return null;
  if (rulesOn === null || matricesOn === null) return <Spinner />;
  const offered = TAB_KEYS.filter((key) => (key === "coverage" ? rulesOn || matricesOn : key === "matrices" ? matricesOn : rulesOn));
  if (offered.length === 0) {
    return <p className="container text-muted">Traceability rules and matrices are not enabled for this project.</p>;
  }
  const tabs: TabDef<TabKey>[] = offered.map((key) => ({ key, label: TAB_LABEL[key] }));
  const active: TabKey = tabParam !== "" && offered.includes(tabParam) ? tabParam : offered[0];

  return (
    <div className="container stack">
      <h1 style={{ margin: 0 }}>{navName ?? "Traceability"}</h1>
      <Tabs idPrefix={idPrefix} tabs={tabs} active={active} onChange={setTab} />
      <div {...tabPanelProps(idPrefix, active)} className="stack">
        {active === "coverage" && <CoverageTab projectId={projectId} rulesOn={rulesOn} matricesOn={matricesOn} />}
        {active === "matrices" && <MatricesTab projectId={projectId} />}
        {active === "hierarchy" && <HierarchyTab projectId={projectId} />}
      </div>
    </div>
  );
}
