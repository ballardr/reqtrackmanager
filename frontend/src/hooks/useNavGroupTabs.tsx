/**
 * Module: hooks/useNavGroupTabs
 *
 * The tab strip of a page group, for the list page of one of its members (`modules/navGroups.ts`). Each tab is its own
 * route, so choosing one navigates; the list column of the page showing it is the strip's panel. A page that is in no
 * group, or whose group has one member in effect, gets no strip and no panel attributes.
 *
 * Dependencies: the project's enabled modules (`useProjectEnabledModules`), the navigation names (`useNavLabeler`).
 */
import { useMemo, type HTMLAttributes, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { Tabs, tabPanelProps } from "../components/Tabs";
import { useNavLabeler } from "../context/NavLabelValue";
import { navGroupTabs } from "../modules/navGroups";
import { useProjectEnabledModules } from "./useProjectEnabledModules";

/** What a list page hands to `ListPageLayout`: the strip (`tabs`) and the attributes of its list column (`contentProps`). */
export interface NavGroupTabsView {
  tabs: ReactNode;
  contentProps: HTMLAttributes<HTMLDivElement> | undefined;
}

/**
 * @param projectId The project whose pages the tabs link between.
 * @returns The strip and the panel attributes for the page being shown; both absent while there is no group to show.
 */
export function useNavGroupTabs(projectId: string): NavGroupTabsView {
  const { modules } = useProjectEnabledModules(projectId);
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const navLabel = useNavLabeler();
  const found = useMemo(() => navGroupTabs(modules, pathname), [modules, pathname]);
  if (!found) return { tabs: null, contentProps: undefined };
  const idPrefix = `nav-group-${found.group.key}`;
  return {
    tabs: (
      <Tabs
        idPrefix={idPrefix}
        tabs={found.tabs.map((tab) => ({ key: tab.path, label: navLabel(tab.path, tab.label) }))}
        active={found.active}
        onChange={(path) => navigate(path)}
      />
    ),
    contentProps: tabPanelProps(idPrefix, found.active),
  };
}
