import type { Meta, StoryObj } from "@storybook/react-vite";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { CoverageTab } from "./CoverageTab";
import { buildCoverage, buildEvaluation, buildRule, buildTypeStatus, RULE_PROJECT_ID } from "./ruleFixtures";

/** One part of the coverage, as the server answers `include`. */
function coveragePart(path: string, found = buildCoverage({ cross_project_counting: "viewer" })) {
  return path.endsWith("=types") ? { ...found, matrices: [] } : { ...found, types: [] };
}

function mockApis() {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.includes("/coverage?include=")) return coveragePart(path);
    if (path.endsWith("/rules")) return { can_manage: false, rules: [buildRule()] };
    if (path.includes("/evaluation")) return buildEvaluation();
    if (path.includes("/status/requirement")) return buildTypeStatus();
    if (path.endsWith("/scope-options")) return { has_parents: false, has_children: true, truncated: false };
    if (path.endsWith(`/projects/${RULE_PROJECT_ID}`)) return { id: RULE_PROJECT_ID, parent_project_id: null, can_be_parent: true };
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const meta: Meta<typeof CoverageTab> = {
  title: "Modules/Traceability/CoverageTab",
  component: CoverageTab,
  args: { projectId: RULE_PROJECT_ID, rulesOn: true, matricesOn: true },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/"), withToast()],
  beforeEach: () => { mockApis(); },
};
export default meta;

type Story = StoryObj<typeof CoverageTab>;

/** Excepted records are counted apart, the orphan count leads to the filtered list and a type's statuses open. */
export const ShowsCoverageAndRecordStatus: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Coverage by record type" });
    await expect(await canvas.findByText(/counted only for projects you can open/)).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Show 1 orphan Requirement records" })).toHaveAttribute(
      "href", `/projects/${RULE_PROJECT_ID}/requirements?record_filter=orphans`,
    );
    await userEvent.click(canvas.getByRole("button", { name: "Actions for Requirement" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Show record status" }));
    const records = within(await canvas.findByRole("table", { name: "Record status" }));
    await expect(records.getByText("Excepted")).toBeInTheDocument();
    await expect(records.getByText("From Child", { exact: false })).toBeInTheDocument();
  },
};

/** A rule's results show per-project figures for a widened scope. */
export const ShowsARulesResults: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Actions for Project requirements derive from stakeholders" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Show results" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: /Results:/ }));
    await expect(await dialog.findByRole("heading", { name: "Child" })).toBeInTheDocument();
  },
};

/** Each part is shown when it arrives: one still loading says so and does not hold the others back. */
export const ShowsEachPartAsItArrives: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/coverage?include=types")) return coveragePart(path);
      if (path.endsWith("/coverage?include=matrices")) return new Promise(() => {});
      if (path.endsWith("/rules")) return { can_manage: false, rules: [buildRule()] };
      throw new Error(`Unmocked GET: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Coverage by record type" });
    await expect(canvas.getByRole("table", { name: "Rules in effect" })).toBeInTheDocument();
    await expect(within(canvas.getByRole("region", { name: "Matrices" })).getByRole("status")).toHaveTextContent("Measuring matrices");
  },
};

/** A part that fails says so with a retry, and the retry loads it. */
export const APartThatFailsCanBeRetried: Story = {
  beforeEach: () => {
    let attempts = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/coverage?include=types")) {
        if (attempts++ === 0) throw new Error("Timed out");
        return coveragePart(path);
      }
      if (path.endsWith("/coverage?include=matrices")) return coveragePart(path);
      if (path.endsWith("/rules")) return { can_manage: false, rules: [buildRule()] };
      throw new Error(`Unmocked GET: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Coverage by matrix" });
    await userEvent.click(within(await canvas.findByRole("region", { name: "Record types" })).getByRole("button", { name: "Retry" }));
    await canvas.findByRole("table", { name: "Coverage by record type" });
  },
};

/** With matrices off only the rules are listed; no coverage is read. */
export const RulesOnly: Story = {
  args: { matricesOn: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Rules in effect" });
    await expect(canvas.queryByRole("table", { name: "Coverage by record type" })).not.toBeInTheDocument();
  },
};

/** Long and unbroken names in every table leave their shapes unchanged. */
export const LongText: Story = {
  beforeEach: () => {
    // The first copy mounted reads the short rows, the second the long ones.
    const coverageReads: Record<string, number> = {};
    let ruleReads = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.includes("/coverage?include=")) {
        const long = (coverageReads[path] = (coverageReads[path] ?? 0) + 1) > 1;
        const found = buildCoverage();
        return coveragePart(path, {
          ...found,
          types: found.types.map((type) => ({ ...type, label: stressText(long, type.label) })),
          matrices: found.matrices.map((matrix) => ({
            ...matrix, name: stressText(long, matrix.name, "word"),
            columns: matrix.columns.map((column) => ({ ...column, label: stressText(long, column.label) })),
          })),
        });
      }
      if (path.endsWith("/rules")) {
        const long = ruleReads++ > 0;
        return { can_manage: false, rules: [buildRule({ name: stressText(long, "Rule"), source_type_label: stressText(long, "Requirement", "word") })] };
      }
      throw new Error(`Unmocked GET: ${path}`);
    });
  },
  render: (args) => <TextStress width={1000} render={() => <CoverageTab {...args} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table", { name: "Coverage by matrix" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
