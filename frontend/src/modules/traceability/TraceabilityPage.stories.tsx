import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, within } from "storybook/test";

import { api } from "../../api/client";
import { buildRecordColumns } from "../../testing/recordTablesFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { buildException } from "./exceptionFixtures";
import { buildCoverage, buildHierarchy, RULE_PROJECT_ID } from "./ruleFixtures";
import { TraceabilityPage } from "./TraceabilityPage";

function mockApis(parts: Record<string, boolean>) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/subcomponents")) {
      return Object.entries(parts).map(([subcomponent_key, effective_enabled]) => ({ subcomponent_key, effective_enabled }));
    }
    if (path.includes("/coverage?include=")) return buildCoverage();
    if (path.endsWith("/rules")) return { can_manage: false, rules: [] };
    if (path.endsWith("/rules/hierarchy")) return buildHierarchy();
    if (path.split("?")[0].endsWith("/modules/traceability/exceptions")) return [buildException()];
    if (path.endsWith("/records/traceability_exception/columns")) return buildRecordColumns({ label: "Traceability exceptions" });
    if (path.endsWith(`/projects/${RULE_PROJECT_ID}`)) return { id: RULE_PROJECT_ID, organization_id: "org-1" };
    if (path.endsWith("/comments") || path.endsWith("/files")) return [];
    throw new Error(`Unmocked GET: ${path}`);
  });
}

/** The router a story starts in: the page at an address with the given query. Each story has its own, since routers do not nest. */
const at = (query = "") =>
  withRouter(`/projects/${RULE_PROJECT_ID}/modules/traceability/overview${query}`, "/projects/:projectId/modules/traceability/overview");

const meta: Meta<typeof TraceabilityPage> = {
  title: "Modules/Traceability/TraceabilityPage",
  component: TraceabilityPage,
  decorators: [
    withStatefulAuth(buildUser({ ui_preferences: {} })),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof TraceabilityPage>;

const ALL_ON = { traceability_rules: true, traceability_matrices: true, traceability_exceptions: true };

export const AllTabs: Story = {
  decorators: [at()],
  beforeEach: () => { mockApis(ALL_ON); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "Coverage" })).toBeInTheDocument();
    await expect(canvas.getByRole("tab", { name: "Matrices" })).toBeInTheDocument();
    await expect(canvas.getByRole("tab", { name: "Rules" })).toBeInTheDocument();
    await expect(canvas.getByRole("tab", { name: "Exceptions" })).toBeInTheDocument();
  },
};

/** The Exceptions tab shows the list under the page's title, with its filter panel and New exception. */
export const ExceptionsTabChosen: Story = {
  decorators: [at()],
  beforeEach: () => { mockApis(ALL_ON); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("tab", { name: "Exceptions" }));
    await expect(await canvas.findByRole("table", { name: "Traceability exceptions" })).toBeInTheDocument();
    await expect(canvas.getByRole("heading", { level: 1, name: "Traceability" })).toBeInTheDocument();
    await expect(canvas.getByRole("tab", { name: "Exceptions" })).toHaveAttribute("aria-selected", "true");
    await expect(canvas.getByRole("button", { name: "New exception" })).toBeInTheDocument();
    await expect(canvas.getByRole("textbox", { name: "Search exceptions" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("tab", { name: "Rules" }));
    await expect(canvas.queryByRole("table", { name: "Traceability exceptions" })).not.toBeInTheDocument();
  },
};

/** A tab of a part that is off is left out. */
export const MatricesOff: Story = {
  decorators: [at()],
  beforeEach: () => { mockApis({ ...ALL_ON, traceability_matrices: false }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "Rules" })).toBeInTheDocument();
    await expect(canvas.queryByRole("tab", { name: "Matrices" })).not.toBeInTheDocument();
  },
};

/** The address `view=hierarchy`, kept in bookmarks, opens the tree of the Rules tab. */
export const TheHierarchyAddressOpensTheTree: Story = {
  decorators: [at("?view=hierarchy")],
  beforeEach: () => { mockApis(ALL_ON); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "Rules" })).toHaveAttribute("aria-selected", "true");
    await expect(await canvas.findByRole("button", { name: "Tree" })).toHaveAttribute("aria-pressed", "true");
    await expect(await canvas.findByText("Requirement: Stakeholder Requirement")).toBeInTheDocument();
  },
};

/** With exceptions off there is no Exceptions tab, and an address naming it opens the first tab offered. */
export const ExceptionsOff: Story = {
  decorators: [at("?view=exceptions")],
  beforeEach: () => { mockApis({ ...ALL_ON, traceability_exceptions: false }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "Coverage" })).toHaveAttribute("aria-selected", "true");
    await expect(canvas.queryByRole("tab", { name: "Exceptions" })).not.toBeInTheDocument();
  },
};
