import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { expectSearchNarrows } from "../../testing/listSearch";
import { expectHeaderOrdersText } from "../../testing/sortHelpers";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { DecisionTemplatesPanel } from "./DecisionTemplatesPanel";
import type { DecisionTemplate } from "./types";

const ORG_ID = "org-1";

function template(overrides: Partial<DecisionTemplate> = {}): DecisionTemplate {
  return {
    id: "template-1", organization_id: ORG_ID, name: "Nygard (Classic ADR)",
    description: "Michael Nygard's original minimal format.", context_prompt: "What is the issue?",
    options_considered_prompt: null, chosen_option_prompt: null, rationale_prompt: null,
    consequences_prompt: null, assumptions_prompt: null, constraints_prompt: null, sort_order: 0,
    ...overrides,
  };
}

function mockTemplateApis(initial: DecisionTemplate[]) {
  let items = initial;
  spyOn(api, "get").mockImplementation(async () => items);
  spyOn(api, "post").mockImplementation(async (_path: string, body?: unknown) => {
    const created = { id: `template-${items.length + 1}`, organization_id: ORG_ID, sort_order: items.length, ...(body as object) } as DecisionTemplate;
    items = [...items, created];
    return created;
  });
  spyOn(api, "patch").mockImplementation(async (path: string, body?: unknown) => {
    const id = path.split("/templates/")[1];
    items = items.map((t) => (t.id === id ? { ...t, ...(body as object) } as DecisionTemplate : t));
    return items.find((t) => t.id === id);
  });
  spyOn(api, "delete").mockImplementation(async (path: string) => {
    const id = path.split("/templates/")[1];
    items = items.filter((t) => t.id !== id);
  });
}

const meta: Meta<typeof DecisionTemplatesPanel> = {
  title: "Modules/Decisions/DecisionTemplatesPanel",
  component: DecisionTemplatesPanel,
  args: { orgId: ORG_ID },
  decorators: [withToast(), withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof DecisionTemplatesPanel>;

export const ListsExistingTemplates: Story = {
  beforeEach: () => mockTemplateApis([template(), template({ id: "template-2", name: "MADR" })]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Nygard (Classic ADR)")).toBeInTheDocument());
    await expect(canvas.getByText("MADR")).toBeInTheDocument();
  },
};

export const EmptyState: Story = {
  beforeEach: () => mockTemplateApis([]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No Decision templates yet.")).toBeInTheDocument());
  },
};

// `New decision template` and `Delete "..."` open a `Modal` / `ConfirmDialog` that portal to `document.body`: the
// opening button is queried from `canvas` and everything inside the dialog from `within(document.body)`, as in
// `DecisionFormModal.stories.tsx`.
export const CreateTemplate: Story = {
  beforeEach: () => mockTemplateApis([]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await waitFor(() => canvas.getByRole("button", { name: "New decision template" }));
    await userEvent.click(canvas.getByRole("button", { name: "New decision template" }));
    await userEvent.type(body.getByLabelText("Template name"), "Y-Statement");
    await userEvent.click(body.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/orgs/${ORG_ID}/modules/decisions/templates`,
      expect.objectContaining({ name: "Y-Statement" })
    ));
    await waitFor(() => expect(canvas.getByText("Y-Statement")).toBeInTheDocument());
  },
};

// Row actions (Edit, Delete) are a per-row `ActionMenu` (style guide "Pattern: action menu"): the kebab trigger is in
// the panel's DOM subtree, while the revealed menu and the `ConfirmDialog` portal to `document.body`.
export const DeleteTemplate: Story = {
  beforeEach: () => mockTemplateApis([template()]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await waitFor(() => canvas.getByRole("button", { name: 'Actions for "Nygard (Classic ADR)"' }));
    await userEvent.click(canvas.getByRole("button", { name: 'Actions for "Nygard (Classic ADR)"' }));
    await userEvent.click(body.getByRole("menuitem", { name: "Delete" }));
    await userEvent.click(body.getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(
      `/api/v1/orgs/${ORG_ID}/modules/decisions/templates/template-1`
    ));
    await waitFor(() => expect(canvas.queryByText("Nygard (Classic ADR)")).not.toBeInTheDocument());
  },
};

export const EditTemplateViaActionMenu: Story = {
  beforeEach: () => mockTemplateApis([template()]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await waitFor(() => canvas.getByRole("button", { name: 'Actions for "Nygard (Classic ADR)"' }));
    await userEvent.click(canvas.getByRole("button", { name: 'Actions for "Nygard (Classic ADR)"' }));
    await userEvent.click(body.getByRole("menuitem", { name: "Edit" }));
    await waitFor(() => expect(body.getByDisplayValue("Nygard (Classic ADR)")).toBeInTheDocument());
  },
};

export const LightTheme: Story = { ...ListsExistingTemplates };
export const DarkTheme: Story = { ...ListsExistingTemplates, globals: { theme: "dark" } };

/** The Name header orders the templates, ascending then descending. */
export const NameHeaderSortsTheTemplates: Story = {
  beforeEach: () => mockTemplateApis([template(), template({ id: "template-2", name: "MADR" })]),
  play: async ({ canvasElement }) => {
    const table = await within(canvasElement).findByRole("table");
    await expectHeaderOrdersText(table, "Name");
  },
};

/** A long list is searched by name or description. */
export const SearchNarrowsALongList: Story = {
  beforeEach: () => mockTemplateApis(Array.from({ length: 14 }, (_, index) => template({
    id: `template-${index + 1}`, name: `Template ${index + 1}`, description: index === 6 ? "For supplier selection" : null,
  }))),
  play: async ({ canvasElement }) => expectSearchNarrows(canvasElement, "Search by name or description", "Decision templates", "supplier", ["Template 7"]),
};
