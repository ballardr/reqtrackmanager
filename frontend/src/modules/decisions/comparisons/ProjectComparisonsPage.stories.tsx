import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../../testing/storybook-helpers";
import { expectTilesShowTheRows } from "../../../testing/tileView";
import { buildComparison, mockComparisonReads } from "./fixtures";
import { ProjectComparisonsPage } from "./ProjectComparisonsPage";

const meta: Meta<typeof ProjectComparisonsPage> = {
  title: "Modules/Decisions/Comparisons/ProjectComparisonsPage",
  component: ProjectComparisonsPage,
  decorators: [
    (Story, context) => withRouter(
      `/projects/project-1/modules/decisions/comparisons${context.parameters.query ?? ""}`, "/projects/:projectId/modules/decisions/comparisons",
    )(Story, context),
    withToast(),
    withStatefulAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
  ],
};
export default meta;

type Story = StoryObj<typeof ProjectComparisonsPage>;

const LIST = [
  buildComparison({ is_overdue: true }),
  buildComparison({ id: "comparison-2", unique_code: "CMP-002", title: "Choose a host", status: "concluded", due_date: null }),
];

/** The list opens on the comparisons still being worked on. */
export const OpensOnUnfinished: Story = {
  beforeEach: () => mockComparisonReads({ list: LIST }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("link", { name: "CMP-001" })).toHaveAttribute("href", "/projects/project-1/modules/decisions/comparisons/comparison-1");
    await expect(canvas.getAllByText("Overdue").length).toBeGreaterThan(1);
    await expect(canvas.queryByText("Choose a host")).not.toBeInTheDocument();
  },
};

export const RowsAsTiles: Story = {
  parameters: { query: "?open=0" },
  beforeEach: () => mockComparisonReads({ list: LIST }),
  play: async ({ canvasElement }) => expectTilesShowTheRows(canvasElement, "Options comparisons"),
};

/** Every filter reaches the server, so the export holds the same rows. */
export const FiltersAreSent: Story = {
  parameters: { query: "?status=concluded&type=ct-1&overdue=1&mine=1" },
  beforeEach: () => mockComparisonReads({ list: LIST }),
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByText("Choose a host");
    await expect(api.get).toHaveBeenCalledWith(expect.stringMatching(/comparisons\?comparison_type_id=ct-1&status=concluded&owner_mine=true&overdue=true/));
  },
};

export const CreatesAComparison: Story = {
  beforeEach: () => {
    mockComparisonReads({ list: [] });
    spyOn(api, "post").mockResolvedValue(buildComparison({ title: "Choose a cache" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const button = await canvas.findByRole("button", { name: "New comparison" });
    await waitFor(() => expect(button).toBeEnabled());
    await userEvent.click(button);
    const dialog = within(await screen.findByRole("dialog"));
    await userEvent.type(dialog.getByRole("textbox", { name: "Title" }), "Choose a cache");
    await waitFor(() => expect(dialog.getByRole("button", { name: "Save" })).toBeEnabled());
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      "/api/v1/projects/project-1/modules/decisions/comparisons", expect.objectContaining({ title: "Choose a cache", apply_template: true }),
    ));
    await expect(await screen.findByText(/CMP-001 created/)).toBeInTheDocument();
  },
};

/** A person who may not create a comparison reads the list without "New comparison". */
export const ReaderMayNotCreate: Story = {
  beforeEach: () => mockComparisonReads({ list: LIST, mayCreate: false }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: "CMP-001" });
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(expect.stringMatching(/records\/options_comparison\/columns$/)));
    await expect(canvas.queryByRole("button", { name: "New comparison" })).not.toBeInTheDocument();
  },
};

export const Unavailable: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Options comparisons are turned off."));
  },
  play: async ({ canvasElement }) => expect(await within(canvasElement).findByText("Options comparisons are turned off.")).toBeInTheDocument(),
};
