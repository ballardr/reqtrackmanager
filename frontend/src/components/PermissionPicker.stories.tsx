import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import type { Permission } from "../api/types";
import { buildUser, withAuth } from "../testing/storybook-helpers";
import { PermissionPicker } from "./PermissionPicker";

const PERMISSIONS: Permission[] = [
  { key: "*:view:", label: "All record types: View", artefact_type: "*", level: "view", subtype: null },
  { key: "*:link:", label: "All record types: Link", artefact_type: "*", level: "link", subtype: null },
  { key: "requirement:link:", label: "Requirement: Link", artefact_type: "requirement", level: "link", subtype: null },
  { key: "requirement:view:", label: "Requirement: View", artefact_type: "requirement", level: "view", subtype: null },
  {
    key: "requirement:propose_create:",
    label: "Requirement: Propose/create",
    artefact_type: "requirement",
    level: "propose_create",
    subtype: null,
  },
  { key: "requirement:manage:", label: "Requirement: Manage", artefact_type: "requirement", level: "manage", subtype: null },
  { key: "decision:view:", label: "Decision: View", artefact_type: "decision", level: "view", subtype: null },
  {
    key: "decision:approve_baseline:",
    label: "Decision: Approve/baseline",
    artefact_type: "decision",
    level: "approve_baseline",
    subtype: null,
  },
  {
    key: "decision:approve_baseline:Architecture",
    label: "Decision: Approve/baseline (Architecture)",
    artefact_type: "decision",
    level: "approve_baseline",
    subtype: "Architecture",
  },
  { key: "grant_roles", label: "Grant Roles", artefact_type: null, level: null, subtype: null },
  { key: "manage_members", label: "Manage Members", artefact_type: null, level: null, subtype: null },
];

const meta: Meta<typeof PermissionPicker> = {
  title: "Components/PermissionPicker",
  component: PermissionPicker,
  // Each group renders as a `CollapsibleSection`, whose remembered
  // collapsed state reads/writes through `useAuth()` (`useUiPreference`) —
  // same reasoning as `CollapsibleSection.stories.tsx`'s own decorator.
  decorators: [withAuth(buildUser())],
  args: {
    permissions: PERMISSIONS,
    selected: ["requirement:view:", "grant_roles"],
    onChange: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof PermissionPicker>;

/** Options are grouped by artefact type (each its own collapsible section), with the short administrative list
 * (grant_roles, manage_members, ...) last under an "Administrative" heading, as `get_all_permissions` orders it. */
export const GroupedByArtefactType: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("checkbox", { name: "Requirement: View" })).toBeChecked();
    await expect(canvas.getByRole("checkbox", { name: "Decision: View" })).not.toBeChecked();
    await expect(canvas.getByRole("checkbox", { name: "Grant Roles" })).toBeChecked();
  },
};

/** The "every record type" atoms (`*:<level>:`) lead, under their own heading: one tick
 * grants a level on every type, including ones a module registers later. */
export const AllRecordTypesGroupLeads: Story = {
  args: { selected: ["*:link:"] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const headings = canvas.getAllByRole("button").map((b) => b.textContent ?? "");
    await expect(headings[0]).toContain("All record types");
    await expect(canvas.getByRole("checkbox", { name: "All record types: Link" })).toBeChecked();
    await expect(canvas.getByRole("checkbox", { name: "All record types: View" })).not.toBeChecked();
  },
};

/** A sub-type-scoped atom (e.g. "Decision: Approve/baseline (Architecture)") renders as its own checkbox beside
 * the wildcard ("Decision: Approve/baseline"); the two are independent options, not a nested pair. */
export const SubtypeScopedAtomIsItsOwnOption: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("checkbox", { name: "Decision: Approve/baseline" })).toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Decision: Approve/baseline (Architecture)" })).toBeInTheDocument();
  },
};

/** Toggling a checkbox calls `onChange` with the full next selection —
 * this component holds no state of its own, matching every other
 * controlled picker in this codebase. */
export const TogglingCallsOnChangeWithNextSelection: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("checkbox", { name: "Decision: View" }));
    await expect(args.onChange).toHaveBeenCalledWith(["requirement:view:", "grant_roles", "decision:view:"]);
  },
};

/** An empty vocabulary (e.g. still loading) shows a plain text hint
 * instead of an empty set of groups. */
export const EmptyVocabularyShowsHint: Story = {
  args: { permissions: [], selected: [] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("No permissions available.")).toBeInTheDocument();
  },
};

/** `disabled` renders every checkbox non-interactive — used while a
 * create/update request is in flight. */
export const Disabled: Story = {
  args: { disabled: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("checkbox", { name: "Requirement: View" })).toBeDisabled();
  },
};

export const LightTheme: Story = { globals: { theme: "light" } };
export const DarkTheme: Story = { globals: { theme: "dark" } };
