import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { ApiError, api } from "../../api/client";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { openAddDialog, withToast } from "../../testing/storybook-helpers";
import { OrgStrategyTypesPanel } from "./OrgStrategyTypesPanel";
import { strategyTypeDefinitions } from "./strategyFixtures";
import type { StrategyTypeDefinition } from "./types";

const ORG_ID = "org-1";
const BASE = `/api/v1/orgs/${ORG_ID}/modules/context_strategy/strategy-types`;

/** A stateful in-memory list behind mocked `api.*` calls; a type named "In use" refuses deletion as the backend does. */
function mockOrgTypeApis(initial: StrategyTypeDefinition[]) {
  let items = initial;
  spyOn(api, "get").mockImplementation(async () => items);
  spyOn(api, "post").mockImplementation(async (path: string, body?: unknown) => {
    if (path === BASE) {
      const payload = body as { name: string; code_prefix: string | null };
      const created: StrategyTypeDefinition = {
        id: `type-${items.length + 1}`, organization_id: ORG_ID, name: payload.name, sort_order: items.length, is_active: true,
        code_prefix: payload.code_prefix,
      };
      items = [...items, created];
      return created;
    }
    throw new Error(`unmocked POST: ${path}`);
  });
  spyOn(api, "patch").mockImplementation(async (path: string, body?: unknown) => {
    const id = path.split("/strategy-types/")[1];
    items = items.map((i) => (i.id === id ? { ...i, ...(body as Partial<StrategyTypeDefinition>) } : i));
    return items.find((i) => i.id === id);
  });
  spyOn(api, "delete").mockImplementation(async (path: string) => {
    const id = path.split("/strategy-types/")[1];
    if (items.find((i) => i.id === id)?.name === "In use") throw new ApiError(409, "1 Strategy still references this type.");
    items = items.filter((i) => i.id !== id);
  });
}

const meta: Meta<typeof OrgStrategyTypesPanel> = {
  title: "Modules/ContextStrategy/OrgStrategyTypesPanel",
  component: OrgStrategyTypesPanel,
  args: { orgId: ORG_ID },
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj<typeof OrgStrategyTypesPanel>;

export const ListsTheDefaultTypesWithTheirPrefixes: Story = {
  beforeEach: () => mockOrgTypeApis(strategyTypeDefinitions(ORG_ID)),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByDisplayValue("Strategy")).toBeInTheDocument());
    await expect(canvas.getByDisplayValue("Future state")).toBeInTheDocument();
    await expect(canvas.getByDisplayValue("FUT")).toBeInTheDocument();
    await expect(canvas.getAllByRole("textbox", { name: "Strategy type code prefix" })).toHaveLength(2);
  },
};

/** A new type is saved with its name and a prefix in capitals. */
export const AddATypeWithAPrefix: Story = {
  beforeEach: () => mockOrgTypeApis(strategyTypeDefinitions(ORG_ID)),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await openAddDialog(canvas, "Add Strategy type");
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Vision");
    await userEvent.type(dialog.getByRole("textbox", { name: "Code prefix" }), "vis");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(BASE, { name: "Vision", code_prefix: "VIS" }));
    await waitFor(() => expect(canvas.getByDisplayValue("Vision")).toBeInTheDocument());
  },
};

/** Changing a prefix saves it with the pencil; clearing it sends null so the type takes the Strategy prefix. */
export const ClearAPrefix: Story = {
  beforeEach: () => mockOrgTypeApis(strategyTypeDefinitions(ORG_ID)),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const box = await canvas.findByDisplayValue("FUT");
    await userEvent.clear(box);
    await userEvent.click(canvas.getByRole("button", { name: "Rename" }));

    await waitFor(() => expect(api.patch).toHaveBeenCalledWith(`${BASE}/type-future-state`, { name: "Future state", code_prefix: null }));
  },
};

export const DeletingATypeInUseShowsAPlainError: Story = {
  beforeEach: () => mockOrgTypeApis([...strategyTypeDefinitions(ORG_ID), { id: "type-3", organization_id: ORG_ID, name: "In use", sort_order: 2, is_active: true, code_prefix: null }]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByDisplayValue("In use");
    const deletes = canvas.getAllByRole("button", { name: "Delete Strategy type" });
    await userEvent.click(deletes[2]);
    await waitFor(() => expect(canvas.getByText(/still used by at least one project/)).toBeInTheDocument());
  },
};

export const DarkTheme: Story = { ...ListsTheDefaultTypesWithTheirPrefixes, globals: { theme: "dark" } };

/** Long and unbroken names and prefixes in several rows leave the columns, switches and buttons where they are. */
export const LongText: Story = {
  render: () => (
    <TextStress
      width={960}
      render={(long) => (
        <OrgStrategyTypesPanel orgId={long ? "org-long" : "org-short"} />
      )}
    />
  ),
  beforeEach: () => {
    const rows = (long: boolean): StrategyTypeDefinition[] => [
      { id: "a", organization_id: ORG_ID, name: stressText(long, "Strategy"), sort_order: 0, is_active: true, code_prefix: long ? "ABCDE" : null },
      { id: "b", organization_id: ORG_ID, name: "Future state", sort_order: 1, is_active: false, code_prefix: "FUT" },
      { id: "c", organization_id: ORG_ID, name: stressText(long, "Vision", "word"), sort_order: 2, is_active: true, code_prefix: null },
    ];
    spyOn(api, "get").mockImplementation(async (path: string) => rows(path.includes("org-long")));
  },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(canvasElement.querySelectorAll("[data-stress] .definition-grid__row").length).toBe(6));
    await expectStressStable(canvasElement);
  },
};
