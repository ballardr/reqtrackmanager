/**
 * Module: modules/architecture/SystemArchitecturePage
 *
 * The one System Architecture page, at `/projects/:projectId/modules/architecture` (the module's single navigation entry).
 * A shared `Tabs` strip switches between the Diagrams, Elements, Connections, States and Baselines lists; the `tab` query parameter
 * names the tab and each list keeps its filters in the same address.
 * - A tab whose sub-component is off for the project is not offered; an address naming one opens as an address with no tab does.
 * - An address with no tab opens the person's last chosen tab (`localStorage`, guarded), else the first tab offered; a link naming a tab
 *   does not change the remembered one.
 * - Leaving a tab saves its filters for the browser session (`sessionStorage`, guarded) and returning restores them.
 * - `?tab=diagrams&view=states` is a published address of the State list and opens the States tab with its filters.
 * - `ArchitectureListRedirect` sends the `/elements`, `/connections` and `/diagrams` addresses to their tabs.
 */
import { useEffect, useMemo } from "react";
import { Navigate, useLocation, useNavigate, useParams } from "react-router-dom";

import { Tabs, tabPanelProps } from "../../components/Tabs";
import { useProjectEnabledModules } from "../../hooks/useProjectEnabledModules";
import {
  ARCHITECTURE_TABS, architectureTabPath, type ArchitectureListChrome, type ArchitectureTab,
} from "./architectureTabs";
import { ProjectBaselinesPage } from "./ProjectBaselinesPage";
import { ProjectConnectionsPage } from "./ProjectConnectionsPage";
import { ProjectDiagramsPage } from "./ProjectDiagramsPage";
import { ProjectElementsPage } from "./ProjectElementsPage";
import { ProjectStatesList } from "./ProjectStatesList";

const MODULE_KEY = "architecture";
const ID_PREFIX = "architecture-page";
const SAVED_FILTERS_PREFIX = "architecture-tab-filters:";
const LAST_TAB_KEY = "architecture-last-tab";

/** The tab last chosen on the strip, or null; blocked storage or an unknown value reads as none. */
function readLastTab(): ArchitectureTab | null {
  try {
    const value = localStorage.getItem(LAST_TAB_KEY);
    return ARCHITECTURE_TABS.find((t) => t.key === value)?.key ?? null;
  } catch {
    return null;
  }
}

function writeLastTab(tab: ArchitectureTab): void {
  try {
    localStorage.setItem(LAST_TAB_KEY, tab);
  } catch {
    // Storage blocked or full: the page opens on the default tab next time.
  }
}

function savedFiltersKey(projectId: string, tab: ArchitectureTab): string {
  return `${SAVED_FILTERS_PREFIX}${projectId}:${tab}`;
}

/** The filters a tab was last left with, or an empty string; storage that is blocked reads as none. */
function readSavedFilters(projectId: string, tab: ArchitectureTab): string {
  try {
    return sessionStorage.getItem(savedFiltersKey(projectId, tab)) ?? "";
  } catch {
    return "";
  }
}

function writeSavedFilters(projectId: string, tab: ArchitectureTab, filters: string): void {
  try {
    sessionStorage.setItem(savedFiltersKey(projectId, tab), filters);
  } catch {
    // Storage blocked or full: the tab opens with no filters next time.
  }
}

/** Whether a query is the published address of the State list as a view of the Diagrams tab. */
function namesStatesView(params: URLSearchParams): boolean {
  return params.get("view") === "states";
}

/** A query string without the `tab` parameter: the filters that belong to the tab's list. */
function filtersOf(search: string): string {
  const params = new URLSearchParams(search);
  params.delete("tab");
  return params.toString();
}

/**
 * The System Architecture page: tab strip plus the chosen list.
 *
 * Args: none; the project comes from the route.
 *
 * Returns:
 *   The active list inside its tab panel, or a redirect that makes the tab explicit in the address.
 */
export function SystemArchitecturePage() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const { modules } = useProjectEnabledModules(projectId || null);

  const disabled = useMemo(
    () => modules.find((m) => m.module_key === MODULE_KEY)?.disabled_sub_components ?? [],
    [modules],
  );
  const tabs = useMemo(() => ARCHITECTURE_TABS.filter((t) => !disabled.includes(t.subComponent)), [disabled]);

  const query = new URLSearchParams(location.search);
  const statesView = query.get("tab") === "diagrams" && namesStatesView(query);
  const requested = statesView ? "states" : query.get("tab");
  const offered = (key: string | null) => tabs.find((t) => t.key === key)?.key;
  const active = offered(requested) ?? offered(readLastTab()) ?? tabs[0]?.key ?? "elements";

  // Keep the shown tab's filters current so leaving the tab by any route (a record link, another tab) saves them.
  const filters = filtersOf(location.search);
  useEffect(() => {
    if (projectId && requested === active && !statesView) writeSavedFilters(projectId, active, filters);
  }, [projectId, requested, active, filters, statesView]);

  if (!projectId) return null;
  // The address always names its tab, so the list's saved position and back link are keyed per tab.
  if (requested !== active || statesView) {
    const params = new URLSearchParams(location.search);
    if (statesView) params.delete("view");
    params.set("tab", active);
    return <Navigate replace to={`${location.pathname}?${params.toString()}`} />;
  }

  function switchTab(next: ArchitectureTab) {
    writeLastTab(next);
    const stored = readSavedFilters(projectId, next);
    // Diagram filters saved while the State list was a view of that tab would open the States tab instead.
    const saved = namesStatesView(new URLSearchParams(stored)) ? "" : stored;
    navigate(saved ? `${architectureTabPath(projectId, next)}&${saved}` : architectureTabPath(projectId, next));
  }

  const chrome: ArchitectureListChrome = {
    tabs: <Tabs idPrefix={ID_PREFIX} tabs={tabs} active={active} onChange={switchTab} />,
    contentProps: tabPanelProps(ID_PREFIX, active),
  };

  if (active === "connections") return <ProjectConnectionsPage chrome={chrome} />;
  if (active === "diagrams") return <ProjectDiagramsPage chrome={chrome} />;
  if (active === "states") return <ProjectStatesList chrome={chrome} />;
  if (active === "baselines") return <ProjectBaselinesPage chrome={chrome} />;
  return <ProjectElementsPage chrome={chrome} />;
}

/**
 * Sends a list address to its tab of the System Architecture page, keeping the filters in its query.
 *
 * Args:
 *   tab: The tab the address means.
 *
 * Returns:
 *   A replacing redirect.
 */
export function ArchitectureListRedirect({ tab }: { tab: ArchitectureTab }) {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const { search } = useLocation();
  const params = new URLSearchParams(search);
  params.set("tab", tab);
  return <Navigate replace to={`/projects/${projectId}/modules/architecture?${params.toString()}`} />;
}
