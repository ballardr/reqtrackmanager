import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";
import { useState } from "react";

import { api } from "../../api/client";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { ORG_ID, ORG_PROJECTS } from "./profileFixtures";
import { ProfileTargetsField } from "./ProfileTargetsField";
import type { ProfileTarget, ProfileTargetKind } from "./types";

/** Holds the field's value so a story can edit it, and reports every change to `onChange`. */
function Harness({ initialKind, initialTargets, onChange, projectName, within: owner }: {
  initialKind: ProfileTargetKind; initialTargets: ProfileTarget[]; onChange: (kind: ProfileTargetKind, targets: ProfileTarget[]) => void; projectName?: string;
  within?: string;
}) {
  const [kind, setKind] = useState(initialKind);
  const [targets, setTargets] = useState(initialTargets);
  return (
    <ProfileTargetsField
      orgId={ORG_ID} within={owner} targetKind={kind} targets={targets} names={projectName ? { "proj-1": projectName } : {}}
      onChange={(k, t) => { setKind(k); setTargets(t); onChange(k, t); }}
    />
  );
}

const meta: Meta<typeof Harness> = {
  title: "Modules/Governance/ProfileTargetsField",
  component: Harness,
  args: { initialKind: "all_projects", initialTargets: [], onChange: fn() },
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(ORG_PROJECTS);
  },
};
export default meta;

type Story = StoryObj<typeof Harness>;

/** A project's own profile offers only the subtree: the kind reads as the project and its nested projects. */
export const OwnedByAProject: Story = {
  args: { within: "proj-2" },
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([...ORG_PROJECTS, { id: "proj-4", name: "Nested", code: "NST", parent_project_id: "proj-2" }]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Reaches" })).toHaveDisplayValue("This project and its nested projects");
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Reaches" }), "selected_projects");
    await userEvent.click(await canvas.findByRole("button", { name: "Projects" }));
    const body = within(document.body);
    await expect(await body.findByRole("checkbox", { name: "Reach SIG Signalling upgrade" })).toBeInTheDocument();
    await expect(body.getByRole("checkbox", { name: "Reach NST Nested" })).toBeInTheDocument();
    await expect(body.queryByRole("checkbox", { name: "Reach HBR Harbour crossing" })).toBeNull();
  },
};

/** For every project no project picker is drawn. */
export const AllProjects: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Reaches" })).toHaveValue("all_projects");
    await expect(canvas.queryByRole("button", { name: "Projects" })).not.toBeInTheDocument();
  },
};

/** Choosing selected projects reveals the picker; choosing a project adds a row with its nested-projects choice. */
export const SelectingProjects: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Reaches" }), "selected_projects");
    await expect(args.onChange).toHaveBeenLastCalledWith("selected_projects", []);
    await userEvent.click(await canvas.findByRole("button", { name: "Projects" }));
    await userEvent.click(await within(document.body).findByRole("checkbox", { name: "Reach HBR Harbour crossing" }));
    await waitFor(() => expect(args.onChange).toHaveBeenLastCalledWith("selected_projects", [{ project_id: "proj-1", include_children: false }]));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Includes nested projects of HBR Harbour crossing" }));
    await waitFor(() => expect(args.onChange).toHaveBeenLastCalledWith("selected_projects", [{ project_id: "proj-1", include_children: true }]));
  },
};

/** A chosen project can be removed from the row. */
export const RemovingAProject: Story = {
  args: { initialKind: "selected_projects", initialTargets: [{ project_id: "proj-1", include_children: true }] },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Remove HBR Harbour crossing" }));
    await waitFor(() => expect(args.onChange).toHaveBeenLastCalledWith("selected_projects", []));
  },
};

/** A long project name is cut inside its row; the checkbox and the remove control stay on the row. */
/** Past ten chosen projects the list is searchable and capped. */
export const ManyChosenProjects: Story = {
  args: {
    initialKind: "selected_projects",
    initialTargets: Array.from({ length: 14 }, (_, i) => ({ project_id: `p-${String(i).padStart(2, "0")}`, include_children: false })),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Show all 14 projects" })).toBeInTheDocument();
    await userEvent.type(canvas.getByRole("textbox", { name: "Search the chosen projects" }), "p-13");
    await waitFor(() => expect(canvas.getAllByRole("button", { name: /^Remove / })).toHaveLength(1));
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress render={(long) => (
      <Harness {...args} initialKind="selected_projects" initialTargets={[{ project_id: "proj-1", include_children: true }]} projectName={stressText(long, "HBR Harbour crossing")} />
    )} />
  ),
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([]);
  },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(canvasElement.querySelectorAll("li[data-stress-row]").length).toBe(2));
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { ...SelectingProjects, play: undefined, globals: { theme: "dark" } };
