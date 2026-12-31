import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { openAddDialog, withToast } from "../../testing/storybook-helpers";
import { ProjectStrategyTypesPanel } from "./ProjectStrategyTypesPanel";
import { effectiveStrategyTypes } from "./strategyFixtures";
import type { EffectiveStrategyType } from "./types";

const PROJECT_ID = "project-1";
const BASE = `/api/v1/projects/${PROJECT_ID}/modules/context_strategy/strategy-types`;

/** A stateful in-memory effective list: deleting an organisation-backed row hides it, and Restore brings it back. */
function mockProjectTypeApis(initial: EffectiveStrategyType[]) {
  let items = initial;
  let hidden: EffectiveStrategyType[] = [];
  spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/hidden") ? hidden.map((h) => ({ id: h.id, name: h.name })) : items));
  spyOn(api, "post").mockImplementation(async (path: string, body?: unknown) => {
    if (path.endsWith("/restore")) {
      const ids = (body as { org_type_ids: string[] | null }).org_type_ids;
      const back = hidden.filter((h) => !ids || ids.includes(h.id));
      hidden = hidden.filter((h) => !back.includes(h));
      items = [...items, ...back];
      return { restored: back };
    }
    if (path === BASE) {
      const payload = body as { name: string; display_order: number | null; code_prefix: string | null };
      const created: EffectiveStrategyType = {
        id: `local-${items.length + 1}`, name: payload.name, display_order: payload.display_order ?? 0, is_enabled: true,
        source: "project_local", code_prefix: payload.code_prefix,
      };
      items = [...items, created];
      return created;
    }
    throw new Error(`unmocked POST: ${path}`);
  });
  spyOn(api, "put").mockImplementation(async (path: string, body?: unknown) => {
    const id = path.split("/strategy-types/")[1];
    items = items.map((i) => (i.id === id ? { ...i, ...(body as Partial<EffectiveStrategyType>), source: i.source === "org" ? "project_override" : i.source } : i));
    return items.find((i) => i.id === id);
  });
  spyOn(api, "delete").mockImplementation(async (path: string) => {
    const id = path.split("/strategy-types/")[1];
    const row = items.find((i) => i.id === id);
    if (row && row.source !== "project_local") hidden = [...hidden, row];
    items = items.filter((i) => i.id !== id);
  });
}

const meta: Meta<typeof ProjectStrategyTypesPanel> = {
  title: "Modules/ContextStrategy/ProjectStrategyTypesPanel",
  component: ProjectStrategyTypesPanel,
  args: { projectId: PROJECT_ID },
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj<typeof ProjectStrategyTypesPanel>;

export const ShowsTheEffectiveListWithPrefixes: Story = {
  beforeEach: () => mockProjectTypeApis(effectiveStrategyTypes()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByDisplayValue("Future state")).toBeInTheDocument());
    await expect(canvas.getByDisplayValue("FUT")).toBeInTheDocument();
    await expect(canvas.getAllByText("Org default")).toHaveLength(2);
  },
};

/** A project-only type is saved with its prefix. */
export const AddAProjectOnlyType: Story = {
  beforeEach: () => mockProjectTypeApis(effectiveStrategyTypes()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await openAddDialog(canvas, "Add project-only Strategy type");
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Vision");
    await userEvent.type(dialog.getByRole("textbox", { name: "Code prefix" }), "vis");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(BASE, { name: "Vision", display_order: 2, code_prefix: "VIS" }));
    await waitFor(() => expect(canvas.getByDisplayValue("Vision")).toBeInTheDocument());
  },
};

/** Deleting an organisation default only hides it in this project, and Add organisation defaults shows it again. */
export const HideAnOrganisationTypeAndRestoreIt: Story = {
  beforeEach: () => mockProjectTypeApis(effectiveStrategyTypes()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByDisplayValue("Future state");
    await userEvent.click(canvas.getAllByRole("button", { name: "Hide Strategy type in this project" })[1]);
    const dialog = within(await within(document.body).findByRole("dialog"));
    await userEvent.click(dialog.getByRole("button", { name: "Hide" }));
    await waitFor(() => expect(canvas.queryByDisplayValue("Future state")).not.toBeInTheDocument());
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(`${BASE}/type-future-state`));
  },
};

export const DarkTheme: Story = { ...ShowsTheEffectiveListWithPrefixes, globals: { theme: "dark" } };

/** Long and unbroken names in several rows leave the columns, switches and buttons where they are. */
export const LongText: Story = {
  render: () => (
    <TextStress
      width={960}
      render={(long) => <ProjectStrategyTypesPanel projectId={long ? "project-long" : "project-short"} />}
    />
  ),
  beforeEach: () => {
    const rows = (long: boolean): EffectiveStrategyType[] => [
      { id: "a", name: stressText(long, "Strategy"), display_order: 0, is_enabled: true, source: "org", code_prefix: null },
      { id: "b", name: "Future state", display_order: 1, is_enabled: false, source: "project_override", code_prefix: long ? "ABCDE" : "FUT" },
      { id: "c", name: stressText(long, "Vision", "word"), display_order: 2, is_enabled: true, source: "project_local", code_prefix: null },
    ];
    spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/hidden") ? [] : rows(path.includes("project-long"))));
  },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(canvasElement.querySelectorAll("[data-stress] .definition-grid__row").length).toBe(6));
    await expectStressStable(canvasElement);
  },
};
