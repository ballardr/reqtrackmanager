import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { fieldWidthViolations } from "../../testing/fieldWidths";
import { buildUser, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import type { WorkflowStepTypeSettingsApi } from "./api";
import { DEFAULT_COMMON_STEP_TYPES, STEP_TYPE_MEANING } from "./stepTypes";
import type { ProjectStepTypeSettings } from "./types";
import { OrgWorkflowStepTypePanel, ProjectWorkflowStepTypePanel } from "./WorkflowStepTypePanel";
import { withOpenSettingCards } from "./settingCardsStory";
import { ORG_ID, PROJECT_ID } from "./workflowFixtures";

const project = (overrides: Partial<ProjectStepTypeSettings> = {}): ProjectStepTypeSettings => ({
  common_step_types: [...DEFAULT_COMMON_STEP_TYPES], source: "default", own_common_step_types: null,
  organization_default: [...DEFAULT_COMMON_STEP_TYPES], locked: false, ...overrides,
});

const client = (settings: ProjectStepTypeSettings, locked = false): WorkflowStepTypeSettingsApi => ({
  project: async () => settings,
  setProject: fn(async (_id: string, value: string[] | null) => project({
    common_step_types: (value ?? DEFAULT_COMMON_STEP_TYPES) as ProjectStepTypeSettings["common_step_types"],
    source: value ? "project" : "default", own_common_step_types: value as ProjectStepTypeSettings["own_common_step_types"],
  })),
  organization: async () => ({ common_step_types: [...DEFAULT_COMMON_STEP_TYPES], locked }),
  setOrganization: fn(async (_id: string, next) => next),
});

const readCounted = { ...client(project()), project: fn(async () => project()) };

/** The Workflow settings group that chooses which step types the type chooser lists first. */
const meta: Meta = {
  title: "Modules/WorkflowCapture/WorkflowStepTypePanel",
  decorators: [withOpenSettingCards, withToast()],
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj;

const checked = (root: HTMLElement) =>
  Array.from(root.querySelectorAll<HTMLInputElement>("input[type=checkbox]")).filter((box) => box.checked).map((box) => box.getAttribute("aria-label"));

/** A project with no list of its own shows the default, grouped as the chooser groups the types, with its source named. */
export const ProjectFollowsTheDefault: Story = {
  render: () => <ProjectWorkflowStepTypePanel projectId={PROJECT_ID} client={client(project())} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("checkbox", { name: "Task is a common type" });
    await expect(canvas.getByRole("heading", { name: "Common step types" })).toBeInTheDocument();
    await expect(checked(canvasElement)).toHaveLength(DEFAULT_COMMON_STEP_TYPES.length);
    const categories = Array.from(canvasElement.querySelectorAll(".directory-table-group > th")).map((th) => th.textContent);
    await expect(categories).toEqual(["Activities", "Events", "Gateways", "Data and notes"]);
    await expect(canvas.getByRole("columnheader", { name: /Common/ })).toBeInTheDocument();
    await expect(canvas.getByText(STEP_TYPE_MEANING.task)).toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Task is a common type" }).closest("tr")).toContainElement(canvas.getByText("Task", { selector: ".cell-text" }));
    await expect(canvas.getByText("Module default")).toBeInTheDocument();
    await expect(fieldWidthViolations(canvasElement)).toEqual([]);
  },
};

/** Turning a type on saves the list at once and confirms. */
export const ChoosingATypeSavesTheList: Story = {
  render: () => <ProjectWorkflowStepTypePanel projectId={PROJECT_ID} client={client(project())} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("checkbox", { name: "Manual task is a common type" }));
    await expect(await within(document.body).findByText("Common step types saved.")).toBeInTheDocument();
    await waitFor(() => expect(canvas.getByRole("checkbox", { name: "Manual task is a common type" })).toBeChecked());
    await expect(await canvas.findByRole("button", { name: "Use inherited value" })).toBeInTheDocument();
  },
};

/** The last chosen type cannot be turned off, so the first level is never empty. */
export const TheLastTypeStaysOn: Story = {
  render: () => (
    <ProjectWorkflowStepTypePanel
      projectId={PROJECT_ID} client={client(project({ common_step_types: ["task"], source: "project", own_common_step_types: ["task"] }))}
    />
  ),
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("checkbox", { name: "Task is a common type" })).toBeDisabled();
  },
};

/** A project the organisation has locked sees the list but cannot change it. */
export const LockedByTheOrganisation: Story = {
  render: () => <ProjectWorkflowStepTypePanel projectId={PROJECT_ID} client={client(project({ source: "organization", locked: true }))} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("checkbox", { name: "Task is a common type" });
    for (const box of canvas.getAllByRole("checkbox")) await expect(box).toBeDisabled();
    await expect(canvas.getByText(/does not let projects change the common step types/)).toBeInTheDocument();
  },
};

/** The organisation sets the default list and the lock that stops projects choosing. */
export const OrganisationSetsTheDefaultAndLock: Story = {
  render: () => <OrgWorkflowStepTypePanel orgId={ORG_ID} client={client(project())} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("checkbox", { name: "Task is a common type" });
    await userEvent.click(canvas.getByRole("checkbox", { name: "Annotation is a common type" }));
    await expect(await within(document.body).findByText("Common step types saved.")).toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Projects cannot change the common step types" })).not.toBeChecked();
    await expect(fieldWidthViolations(canvasElement)).toEqual([]);
  },
};

/** In the room a Configuration-style page gives a table beside its menu (44rem), no row scrolls the table sideways or splits a row. */
export const TableInANarrowRoom: Story = {
  render: () => <div style={{ width: 710 }}><ProjectWorkflowStepTypePanel projectId={PROJECT_ID} client={client(project())} /></div>,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("checkbox", { name: "Task is a common type" });
    const table = canvas.getByRole("table", { name: "Common step types" });
    await expect(table.scrollWidth).toBeLessThanOrEqual(table.parentElement!.clientWidth);
    const rows = Array.from(table.querySelectorAll("tbody tr:not(.directory-table-group)")) as HTMLElement[];
    await expect(new Set(rows.map((row) => Math.round(row.getBoundingClientRect().height))).size).toBeLessThanOrEqual(2);
    await expect(fieldWidthViolations(canvasElement)).toEqual([]);
  },
};

/** A closed card makes no request: the list is read when it is opened. */
export const ClosedCardReadsNothingUntilOpened: Story = {
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} }))],
  render: () => <ProjectWorkflowStepTypePanel projectId={PROJECT_ID} client={readCounted} />,
  beforeEach: () => { readCounted.project.mockClear(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const bar = canvas.getByRole("button", { name: "Common step types section" });
    await expect(bar).toHaveAttribute("aria-expanded", "false");
    await expect(canvas.queryByRole("checkbox", { name: "Task is a common type" })).not.toBeInTheDocument();
    await expect(readCounted.project).not.toHaveBeenCalled();
    await userEvent.click(bar);
    await expect(await canvas.findByRole("checkbox", { name: "Task is a common type" })).toBeInTheDocument();
    await expect(readCounted.project).toHaveBeenCalledTimes(1);
  },
};
