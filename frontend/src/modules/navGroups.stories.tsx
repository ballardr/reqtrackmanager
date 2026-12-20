import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { groupedModules } from "../testing/navGroupFixtures";
import { moduleRailEntries, navGroupTabs } from "./navGroups";

/** Pure grouping logic for the rail and the tab strips, exercised as play functions. */
function Noop() {
  return <div>navGroups logic — see the play functions</div>;
}

const meta: Meta<typeof Noop> = { title: "Modules/navGroups", component: Noop };
export default meta;

type Story = StoryObj<typeof Noop>;

const P = "p1";
const BASE = `/projects/${P}/modules`;

const labels = (modules = groupedModules(P)) => moduleRailEntries(modules).map((entry) => entry.label);

/** Two groups and one standalone entry make three rail entries, the group standing where its first member stood. */
export const FoldsEachGroupIntoOneRailEntry: Story = {
  play: async () => {
    await expect(labels()).toEqual(["Decisions", "Strategy", "Pain points"]);
    const strategy = moduleRailEntries(groupedModules(P)).find((entry) => entry.label === "Strategy");
    await expect(strategy?.to).toBe(`${BASE}/context_strategy/strategies`);
    await expect(strategy?.nameKey).toBe("group:strategy");
    await expect(strategy?.memberPaths).toEqual([
      `${BASE}/context_strategy/strategies`, `${BASE}/context_strategy/future-states`, `${BASE}/context_strategy/guiding-principles`,
    ]);
  },
};

/** The group opens the first member in effect, and with one member left it is that member's own entry and name. */
export const OpensTheFirstMemberInEffect: Story = {
  play: async () => {
    const withoutStrategies = moduleRailEntries(groupedModules(P, ["strategy"])).find((entry) => entry.label === "Strategy");
    await expect(withoutStrategies?.to).toBe(`${BASE}/context_strategy/future-states`);
    const single = moduleRailEntries(groupedModules(P, ["strategy", "future_state"]));
    await expect(single.map((entry) => entry.label)).toEqual(["Decisions", "Pain points", "Guiding principles"]);
    const guiding = single.find((entry) => entry.label === "Guiding principles");
    await expect(guiding?.memberPaths).toEqual([]);
    await expect(guiding?.nameKey).toBe(`${BASE}/context_strategy/guiding-principles`);
  },
};

/** With Decisions off, Open questions stands alone under its own name. */
export const AGroupAcrossModulesNeedsBothModules: Story = {
  play: async () => {
    const rail = moduleRailEntries(groupedModules(P, [], false));
    await expect(rail.map((entry) => entry.label)).toEqual(["Strategy", "Pain points", "Open questions"]);
    await expect(navGroupTabs(groupedModules(P, [], false), `${BASE}/context_strategy/open-questions`)).toBeNull();
  },
};

/** A page's strip lists its group's members in the group's order and marks the page's own tab active, also on a detail page. */
export const TabsFollowTheGroupOrder: Story = {
  play: async () => {
    const found = navGroupTabs(groupedModules(P), `${BASE}/context_strategy/future-states`);
    await expect(found?.tabs.map((tab) => tab.label)).toEqual(["Strategies", "Future states", "Guiding principles"]);
    await expect(found?.active).toBe(`${BASE}/context_strategy/future-states`);
    const decisions = navGroupTabs(groupedModules(P), `${BASE}/context_strategy/open-questions/q1`);
    await expect(decisions?.tabs.map((tab) => tab.label)).toEqual(["Decisions", "Open questions"]);
    await expect(decisions?.active).toBe(`${BASE}/context_strategy/open-questions`);
  },
};

/** A page that is in no group has no strip. */
export const NoStripOutsideAGroup: Story = {
  play: async () => {
    await expect(navGroupTabs(groupedModules(P), `${BASE}/context_strategy/pain-points`)).toBeNull();
    await expect(navGroupTabs(groupedModules(P), `/projects/${P}/requirements`)).toBeNull();
  },
};
