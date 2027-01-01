import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, userEvent, waitFor, within } from "storybook/test";

import { CollapsibleSection } from "./CollapsibleSection";
import { ApiError } from "../api/client";
import { moveItem } from "./reorderSlots";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import {withToast, openAddDialog } from "../testing/storybook-helpers";
import {
  type EffectiveTypeRow,
  type OrgTypeRow,
  OrgTypeVocabularyPanel,
  ProjectTypeVocabularyPanel,
} from "./TypeVocabularyPanels";

/** A stateful in-memory org-tier API: `create`/`update`/`move` mutate `items`,
 * and a type named "In use" refuses deletion with a 409 like the real backend. */
function orgApi(initial: OrgTypeRow[]) {
  let items = initial;
  return {
    async list() {
      return items;
    },
    async create(_orgId: string, name: string) {
      items = [...items, { id: `type-${items.length + 1}`, name, is_active: true }];
    },
    async move(_orgId: string, id: string, position: number) {
      items = moveItem(items, items.findIndex((i) => i.id === id), position - 1);
    },
    async update(_orgId: string, id: string, values: { name?: string; is_active?: boolean }) {
      items = items.map((i) => (i.id === id ? { ...i, ...values } : i));
    },
    async delete(_orgId: string, id: string) {
      if (items.find((i) => i.id === id)?.name === "In use") throw new ApiError(409, "Referenced.");
      items = items.filter((i) => i.id !== id);
    },
  };
}

/** A stateful in-memory project-tier API: deleting an org-backed row hides it
 * (listed by `listHidden`, shown again by `restore`), a project-only row is removed. */
function projectApi(initial: EffectiveTypeRow[]) {
  let items = initial;
  let hidden: EffectiveTypeRow[] = [];
  return {
    async list() {
      return items;
    },
    async listHidden() {
      return hidden.map((h) => ({ id: h.id, name: h.name }));
    },
    async restore(_projectId: string, ids?: string[]) {
      const back = hidden.filter((h) => !ids || ids.includes(h.id));
      hidden = hidden.filter((h) => !back.includes(h));
      items = [...items, ...back];
    },
    async createLocal(_projectId: string, name: string, displayOrder?: number) {
      items = [...items, { id: `local-${items.length + 1}`, name, display_order: displayOrder ?? 0, is_enabled: true, source: "project_local" as const }];
    },
    async override(_projectId: string, id: string, values: { name?: string | null; display_order?: number | null; is_enabled?: boolean | null }) {
      items = items.map((i) =>
        i.id === id
          ? {
              ...i,
              name: values.name ?? i.name,
              display_order: values.display_order ?? i.display_order,
              is_enabled: values.is_enabled ?? i.is_enabled,
              source: i.source === "org" ? ("project_override" as const) : i.source,
            }
          : i,
      );
    },
    async move(_projectId: string, id: string, position: number) {
      items = moveItem(items, items.findIndex((i) => i.id === id), position - 1);
    },
    async delete(_projectId: string, id: string) {
      const row = items.find((i) => i.id === id);
      if (row?.name === "In use") throw new ApiError(409, "Referenced.");
      if (row && row.source !== "project_local") hidden = [...hidden, row];
      items = items.filter((i) => i.id !== id);
    },
  };
}

const meta: Meta = {
  title: "Components/TypeVocabularyPanels",
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj;

export const OrgTierLabelsComeFromTheNoun: Story = {
  render: () => (
    <OrgTypeVocabularyPanel
      orgId="org-1"
      noun="Widget"
      help="Org-level Widget types."
      api={orgApi([{ id: "t1", name: "Alpha", is_active: true }])}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByDisplayValue("Alpha")).toBeInTheDocument());
    const dialog = await openAddDialog(canvas, "Add Widget type");
    await expect(dialog.getByRole("textbox", { name: "Name" })).toBeInTheDocument();
  },
};

export const OrgTierAddAndToggle: Story = {
  render: () => (
    <OrgTypeVocabularyPanel orgId="org-1" noun="Widget" help="d" api={orgApi([{ id: "t1", name: "Alpha", is_active: true }])} />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await openAddDialog(canvas, "Add Widget type");
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Beta");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(canvas.getByDisplayValue("Beta")).toBeInTheDocument());

    const toggle = await canvas.findByRole("switch", { name: "Active: Alpha" });
    await userEvent.click(toggle);
    await waitFor(() => expect(canvas.getByRole("switch", { name: "Active: Alpha" })).toHaveAttribute("aria-checked", "false"));
  },
};

export const OrgTierDeleteInUseShowsPlainError: Story = {
  render: () => (
    <OrgTypeVocabularyPanel
      orgId="org-1" noun="Widget" help="d" inUseMessage="Still used somewhere."
      api={orgApi([{ id: "t1", name: "In use", is_active: true }, { id: "t2", name: "Spare", is_active: true }])}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByDisplayValue("In use"));
    const row = canvas.getByDisplayValue("In use").closest("div")!.parentElement!;
    await userEvent.click(within(row).getByRole("button", { name: "Delete Widget type" }));
    await waitFor(() => expect(canvas.getByText("Still used somewhere.")).toBeInTheDocument());
    await expect(canvas.queryByText(/Reassign/)).not.toBeInTheDocument();
  },
};

export const OrgTierLoadErrorShowsInlineMessage: Story = {
  render: () => (
    <OrgTypeVocabularyPanel
      orgId="org-1" noun="Widget" help="d"
      api={{ ...orgApi([]), list: async () => { throw new ApiError(404, "Module is not enabled."); } }}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByText("Module is not enabled.")).toBeInTheDocument());
  },
};

export const ProjectTierShowsSourcesAndOverrides: Story = {
  render: () => (
    <ProjectTypeVocabularyPanel
      projectId="project-1" noun="Widget" help="d"
      api={projectApi([
        { id: "a", name: "Alpha", display_order: 0, is_enabled: true, source: "org" },
        { id: "b", name: "Beta", display_order: 1, is_enabled: true, source: "project_override" },
        { id: "c", name: "Gamma", display_order: 2, is_enabled: true, source: "project_local" },
      ])}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByDisplayValue("Alpha")).toBeInTheDocument());
    await expect(canvas.getByText("Org default")).toBeInTheDocument();
    await expect(canvas.getByText("Org default (overridden)")).toBeInTheDocument();
    await expect(canvas.getByText("Project only")).toBeInTheDocument();
  },
};

export const ProjectTierRenameAndDisable: Story = {
  render: () => (
    <ProjectTypeVocabularyPanel
      projectId="project-1" noun="Widget" help="d"
      api={projectApi([{ id: "a", name: "Alpha", display_order: 0, is_enabled: true, source: "org" }])}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const input = await canvas.findByDisplayValue("Alpha");
    await userEvent.clear(input);
    await userEvent.type(input, "Renamed");
    await userEvent.click(canvas.getByRole("button", { name: "Rename" }));
    await waitFor(() => expect(canvas.getByText("Org default (overridden)")).toBeInTheDocument());

    const toggle = canvas.getByRole("switch", { name: "Enabled: Renamed" });
    await userEvent.click(toggle);
    await waitFor(() => expect(canvas.getByRole("switch", { name: "Enabled: Renamed" })).toHaveAttribute("aria-checked", "false"));
  },
};

export const ProjectTierHidesAnOrgDefaultAndRestoresIt: Story = {
  render: () => (
    <ProjectTypeVocabularyPanel
      projectId="project-1" noun="Widget" help="d"
      api={projectApi([
        { id: "a", name: "Alpha", display_order: 0, is_enabled: true, source: "org" },
        { id: "c", name: "Gamma", display_order: 1, is_enabled: true, source: "project_local" },
      ])}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByDisplayValue("Alpha"));
    await expect(canvas.queryByRole("button", { name: /Add organisation defaults/ })).not.toBeInTheDocument();

    const row = canvas.getByDisplayValue("Alpha").closest("div")!.parentElement!;
    await userEvent.click(within(row).getByRole("button", { name: "Hide Widget type in this project" }));
    const dialog = within(await screen.findByRole("dialog"));
    await userEvent.click(dialog.getByRole("button", { name: "Hide" }));

    await waitFor(() => expect(canvas.queryByDisplayValue("Alpha")).not.toBeInTheDocument());
    await expect(canvas.getByDisplayValue("Gamma")).toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: /Add organisation defaults \(1\)/ }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Add 1 default" }));
    await waitFor(() => expect(canvas.getByDisplayValue("Alpha")).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: /Add organisation defaults/ })).not.toBeInTheDocument();
  },
};

export const ProjectTierHidingCanBeCancelledAndTheLastDefaultCanBeHidden: Story = {
  render: () => (
    <ProjectTypeVocabularyPanel
      projectId="project-1" noun="Widget" help="d"
      api={projectApi([{ id: "a", name: "Alpha", display_order: 0, is_enabled: true, source: "org" }])}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByDisplayValue("Alpha"));
    const row = canvas.getByDisplayValue("Alpha").closest("div")!.parentElement!;
    const hide = within(row).getByRole("button", { name: "Hide Widget type in this project" });
    await expect(hide).toBeEnabled();

    await userEvent.click(hide);
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Cancel" }));
    await expect(canvas.getByDisplayValue("Alpha")).toBeInTheDocument();

    await userEvent.click(hide);
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Hide" }));
    await waitFor(() => expect(canvas.queryByDisplayValue("Alpha")).not.toBeInTheDocument());
  },
};

export const ProjectTierRestoresOnlyTheTickedDefaults: Story = {
  render: () => (
    <ProjectTypeVocabularyPanel
      projectId="project-1" noun="Widget" help="d"
      api={projectApi([
        { id: "a", name: "Alpha", display_order: 0, is_enabled: true, source: "org" },
        { id: "b", name: "Beta", display_order: 1, is_enabled: true, source: "org" },
        { id: "c", name: "Gamma", display_order: 2, is_enabled: true, source: "project_local" },
      ])}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByDisplayValue("Alpha"));
    for (const name of ["Alpha", "Beta"]) {
      const row = canvas.getByDisplayValue(name).closest("div")!.parentElement!;
      await userEvent.click(within(row).getByRole("button", { name: "Hide Widget type in this project" }));
      await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Hide" }));
      await waitFor(() => expect(canvas.queryByDisplayValue(name)).not.toBeInTheDocument());
    }

    await userEvent.click(canvas.getByRole("button", { name: /Add organisation defaults \(2\)/ }));
    const dialog = within(await screen.findByRole("dialog"));
    await userEvent.click(dialog.getByRole("checkbox", { name: "Alpha" }));
    await userEvent.click(dialog.getByRole("button", { name: "Add 1 default" }));

    await waitFor(() => expect(canvas.getByDisplayValue("Beta")).toBeInTheDocument());
    await expect(canvas.queryByDisplayValue("Alpha")).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: /Add organisation defaults \(1\)/ })).toBeInTheDocument();
  },
};

export const ProjectTierDeleteInUseShowsPlainError: Story = {
  render: () => (
    <ProjectTypeVocabularyPanel
      projectId="project-1" noun="Widget" help="d"
      api={projectApi([
        { id: "c", name: "In use", display_order: 0, is_enabled: true, source: "project_local" },
        { id: "d", name: "Spare", display_order: 1, is_enabled: true, source: "project_local" },
      ])}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByDisplayValue("In use"));
    const row = canvas.getByDisplayValue("In use").closest("div")!.parentElement!;
    await userEvent.click(within(row).getByRole("button", { name: "Delete Widget type" }));
    await waitFor(() =>
      expect(canvas.getByText("This type is still used by at least one Widget in this project. Disable it instead of deleting it.")).toBeInTheDocument(),
    );
  },
};

export const DarkTheme: Story = { ...ProjectTierShowsSourcesAndOverrides, globals: { theme: "dark" } };


/** The project list under its own heading: the title with the explanation as its (?) and the Add control on the right, with
 * Source and Enabled as headed columns and no paragraph above the table. */
export const ProjectTierHeadingAndColumns: Story = {
  render: () => (
    <ProjectTypeVocabularyPanel
      projectId="project-1" noun="Widget" help="What the Widget types are made of."
      api={projectApi([
        { id: "a", name: "Alpha", display_order: 0, is_enabled: true, source: "org" },
        { id: "b", name: "Beta", display_order: 1, is_enabled: true, source: "project_local" },
      ])}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByDisplayValue("Alpha");
    const region = canvas.getByRole("region", { name: "Widget types" });
    await expect(within(region).getByRole("button", { name: "Help: Widget types" })).toBeInTheDocument();
    await expect(region).toHaveClass("card");
    const add = within(region).getByRole("button", { name: "Add project-only Widget type" });
    const heading = within(region).getByRole("heading", { name: "Widget types" });
    await expect(heading.closest(".row")!.parentElement).toContainElement(add);
    await expect(canvas.getByText("Source")).toBeInTheDocument();
    await expect(canvas.getByText("Enabled")).toBeInTheDocument();
    await expect(canvas.queryByText("What the Widget types are made of.")).not.toBeInTheDocument();
  },
};

/** In a card whose heading offers a place for its controls the list adds no card and no heading of its own. */
export const InACardThereIsNoSecondCard: Story = {
  render: () => (
    <CollapsibleSection sectionKey="story.widgets" title="Widgets" collapsible={false} headingActions>
      <OrgTypeVocabularyPanel orgId="org-1" noun="Widget" api={orgApi([{ id: "t1", name: "Alpha", is_active: true }])} />
    </CollapsibleSection>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByDisplayValue("Alpha");
    await expect(canvasElement.querySelectorAll(".card")).toHaveLength(1);
    await expect(canvas.getAllByRole("heading").map((h) => h.textContent)).toEqual(["Widgets"]);
  },
};

/** The organisation list has its Active switch under its own heading. */
export const OrgTierActiveColumn: Story = {
  render: () => <OrgTypeVocabularyPanel orgId="org-1" noun="Widget" api={orgApi([{ id: "t1", name: "Alpha", is_active: true }])} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByDisplayValue("Alpha");
    await expect(canvas.getByText("Active")).toBeInTheDocument();
    await expect(canvas.getByRole("switch", { name: "Active: Alpha" })).toBeInTheDocument();
  },
};

/** Long and unbroken names in several rows leave the columns, switches and buttons where they are. */
/** A module adds a column of its own, whose control can read the list again. */
export const AModulesOwnColumn: Story = {
  render: () => {
    const client = orgApi([{ id: "t1", name: "Alpha", is_active: true }]);
    return (
      <OrgTypeVocabularyPanel
        orgId="org-1" noun="Widget" api={client}
        columns={(reload) => [{
          key: "marker", label: "Marker", help: "What the marker is for.",
          render: (type) => (
            <button type="button" className="btn btn-sm" onClick={() => void client.update("org-1", type.id, { name: "Beta" }).then(reload)}>
              Mark {type.name}
            </button>
          ),
        }]}
      />
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Mark Alpha" }));
    await expect(await canvas.findByRole("button", { name: "Mark Beta" })).toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      width={960}
      render={(long) => (
        <ProjectTypeVocabularyPanel
          projectId="project-1" noun="Widget"
          api={projectApi([
            { id: "a", name: stressText(long, "Alpha"), display_order: 0, is_enabled: true, source: "org" },
            { id: "b", name: "Beta", display_order: 1, is_enabled: false, source: "project_override" },
            { id: "c", name: stressText(long, "Gamma", "word"), display_order: 2, is_enabled: true, source: "project_local" },
          ])}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(canvasElement.querySelectorAll("[data-stress] .definition-grid__row").length).toBe(6));
    await expectStressStable(canvasElement);
  },
};

/** In the room a card beside an administration menu gives (about 660px) the list flows into rows instead of running past its
 * card: every control stays inside the box. */
export const ProjectTierInANarrowCard: Story = {
  render: () => (
    <div style={{ width: 660 }} data-box>
      <ProjectTypeVocabularyPanel
        projectId="project-1" noun="Widget" withDefinition
        api={projectApi([
          { id: "a", name: "Alpha", display_order: 0, is_enabled: true, source: "org", definition: "How data moves between systems and stores." },
          { id: "b", name: "Beta", display_order: 1, is_enabled: true, source: "project_override" },
        ])}
      />
    </div>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByDisplayValue("Alpha");
    const box = canvasElement.querySelector("[data-box]")!.getBoundingClientRect();
    for (const control of canvasElement.querySelectorAll<HTMLElement>("button, input, textarea, [role=switch]")) {
      const rect = control.getBoundingClientRect();
      if (rect.width === 0) continue;
      await expect(rect.right).toBeLessThanOrEqual(box.right + 1);
    }
    await expect(canvas.getByRole("switch", { name: "Enabled: Alpha" })).toBeVisible();
  },
};
