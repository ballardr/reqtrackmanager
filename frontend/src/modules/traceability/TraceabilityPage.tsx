/**
 * Module: modules/traceability/TraceabilityPage
 *
 * A project's Traceability page (`/projects/:projectId/modules/traceability/overview`): Coverage, Matrices, Hierarchy and
 * Exceptions tabs, each offered only while its part is in effect.
 *
 * Responsibilities:
 * - Offer Coverage while rules or matrices are on, Matrices while matrices are on, Hierarchy while rules are on and
 *   Exceptions while exceptions are on.
 * - Keep the tab in the address.
 *
 * Design decisions: Exceptions is a record list, so that tab draws its own list layout and is given the page's title and
 * tab strip; the other tabs sit under them.
 *
 * Dependencies: `useProjectSubComponentEnabled`, `Tabs`, the four tab components.
 */
import { useId } from "react";
import { useParams } from "react-router-dom";

import { Spinner } from "../../components/Spinner";
import { Tabs, tabPanelProps, type TabDef } from "../../components/Tabs";
import { useCurrentNavLabelOverride } from "../../context/NavLabelValue";
import { useProjectSubComponentEnabled } from "../../hooks/useSubComponentEnabled";
import { useUrlChoice } from "../../hooks/useUrlFilter";
import { CoverageTab } from "./CoverageTab";
import { ExceptionsTab } from "./ExceptionsTab";
import { HierarchyTab } from "./HierarchyTab";
import { MatricesTab } from "./MatricesTab";

type TabKey = "coverage" | "matrices" | "hierarchy" | "exceptions";

const TAB_KEYS: readonly TabKey[] = ["coverage", "matrices", "hierarchy", "exceptions"];

const TAB_LABEL: Record<TabKey, string> = {
  coverage: "Coverage", matrices: "Matrices", hierarchy: "Hierarchy", exceptions: "Exceptions",
};

export function TraceabilityPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const idPrefix = useId();
  const navName = useCurrentNavLabelOverride();
  const rulesOn = useProjectSubComponentEnabled(projectId, "traceability", "traceability_rules");
  const matricesOn = useProjectSubComponentEnabled(projectId, "traceability", "traceability_matrices");
  const exceptionsOn = useProjectSubComponentEnabled(projectId, "traceability", "traceability_exceptions");
  const [tabParam, setTab] = useUrlChoice("view", TAB_KEYS);

  if (!projectId) return null;
  if (rulesOn === null || matricesOn === null || exceptionsOn === null) return <Spinner />;
  const on: Record<TabKey, boolean> = {
    coverage: rulesOn || matricesOn, matrices: matricesOn, hierarchy: rulesOn, exceptions: exceptionsOn,
  };
  const offered = TAB_KEYS.filter((key) => on[key]);
  if (offered.length === 0) {
    return <p className="container text-muted">Traceability rules and matrices are not enabled for this project.</p>;
  }
  const tabs: TabDef<TabKey>[] = offered.map((key) => ({ key, label: TAB_LABEL[key] }));
  const active: TabKey = tabParam !== "" && offered.includes(tabParam) ? tabParam : offered[0];
  const tabStrip = <Tabs idPrefix={idPrefix} tabs={tabs} active={active} onChange={setTab} />;

  if (active === "exceptions") {
    return (
      <div className="container stack">
        <ExceptionsTab projectId={projectId} title="Traceability" tabs={tabStrip} contentProps={tabPanelProps(idPrefix, active)} />
      </div>
    );
  }

  return (
    <div className="container stack">
      <h1 style={{ margin: 0 }}>{navName ?? "Traceability"}</h1>
      {tabStrip}
      <div {...tabPanelProps(idPrefix, active)} className="stack">
        {active === "coverage" && <CoverageTab projectId={projectId} rulesOn={rulesOn} matricesOn={matricesOn} />}
        {active === "matrices" && <MatricesTab projectId={projectId} />}
        {active === "hierarchy" && <HierarchyTab projectId={projectId} />}
      </div>
    </div>
  );
}
