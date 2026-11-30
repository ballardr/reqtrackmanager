import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { ApiError, api } from "../api/client";
import { buildProjectListItem, buildUser, withRouter, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { FavouritesPage } from "./FavouritesPage";

const meta: Meta<typeof FavouritesPage> = {
  title: "Pages/FavouritesPage",
  component: FavouritesPage,
  // `withStatefulAuth`: `ViewToggle`'s `useViewMode` reads/writes the view
  // mode through `useUiPreference`, which needs a real `useAuth()` user.
  decorators: [withStatefulAuth(buildUser({ is_server_admin: false })), withRouter("/favourites"), withToast()],
};
export default meta;

type Story = StoryObj<typeof FavouritesPage>;

export const FavouritedProjects: Story = {
  beforeEach: () => {
    // The server filters (`favorite_only` on `GET /projects`), so the mock returns only favourited projects.
    spyOn(api, "getPage").mockResolvedValue({
      items: [buildProjectListItem({ id: "p1", name: "Atlas Platform", is_favorite: true })],
      total: 1,
    });
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Atlas Platform")).toBeInTheDocument();
  },
};

export const Unfavorite: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: [buildProjectListItem({ id: "p1", name: "Atlas Platform", is_favorite: true })],
      total: 1,
    });
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Atlas Platform")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Remove from favourites" }));
    await expect(api.delete).toHaveBeenCalledWith("/api/v1/projects/p1/favorite");
  },
};

/** A failed unfavourite call shows an error toast; the card leaving the grid is the only success signal. */
export const UnfavoriteErrorShowsToast: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: [buildProjectListItem({ id: "p1", name: "Atlas Platform", is_favorite: true })],
      total: 1,
    });
    spyOn(api, "delete").mockRejectedValue(new ApiError(500, "Something went wrong."));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Atlas Platform")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Remove from favourites" }));
    await waitFor(() => expect(within(document.body).getByText("Something went wrong.")).toBeInTheDocument());
    // The card is still there — the mutation genuinely failed.
    await expect(canvas.getByText("Atlas Platform")).toBeInTheDocument();
  },
};

export const SearchNarrowsTheList: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: [buildProjectListItem({ id: "p1", name: "Atlas Platform", is_favorite: true })],
      total: 1,
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Atlas Platform")).toBeInTheDocument();
    await userEvent.type(canvas.getByPlaceholderText("Search projects"), "atlas");
    await waitFor(() =>
      expect(api.getPage).toHaveBeenLastCalledWith(expect.stringContaining("search=atlas"))
    );
  },
};

export const LoadMoreAppendsTheNextPage: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: Array.from({ length: 30 }, (_, i) => buildProjectListItem({ id: `p${i}`, name: `Project ${i}`, is_favorite: true })),
      total: 35,
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: /30\/35/ })).toBeInTheDocument();
  },
};

export const Empty: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({ items: [], total: 0 });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("No projects to show.")).toBeInTheDocument();
  },
};

/** `Pattern: view toggle`: the page uses the shared `useViewMode`/`ViewToggle`. */
export const ListView: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: [buildProjectListItem({ id: "p1", name: "Atlas Platform", is_favorite: true })],
      total: 1,
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await expect(canvas.getByRole("columnheader", { name: "Name" })).toBeInTheDocument();
  },
};

// Hierarchical projects (docs/decisions.md): the same visibility-boundary-filtered fields as ProjectListPage.
export const HierarchyLabelsShown: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: [
        buildProjectListItem({
          id: "p1", name: "Authentication", is_favorite: true,
          parent_project_id: "parent1", parent_project_name: "Platform",
        }),
      ],
      total: 1,
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Child of:")).toBeInTheDocument());
    await expect(canvas.getByRole("link", { name: "Platform" })).toBeInTheDocument();
  },
};

export const TreeToggleHiddenWithoutHierarchy: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: [buildProjectListItem({ id: "p1", name: "Atlas Platform", is_favorite: true })],
      total: 1,
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: "Tree view" })).not.toBeInTheDocument();
  },
};

export const TreeViewRendersHierarchy: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: [
        buildProjectListItem({
          id: "p1", name: "Authentication", is_favorite: true, organization_id: "org-1",
          parent_project_id: "parent1", parent_project_name: "Platform",
        }),
      ],
      total: 1,
    });
    spyOn(api, "get").mockResolvedValue([
      {
        id: "parent1", name: "Platform", organization_id: "org-1", is_archived: false,
        children: [{ id: "p1", name: "Authentication", organization_id: "org-1", is_archived: false, children: [] }],
      },
    ]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Tree view" })).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Tree view" }));
    await waitFor(() => expect(canvas.getAllByRole("link", { name: "Platform" }).length).toBeGreaterThan(0));
  },
};

export const LightTheme: Story = { ...FavouritedProjects, globals: { theme: "light" } };
export const DarkTheme: Story = { ...FavouritedProjects, globals: { theme: "dark" } };

/** The unfiltered list answering after the search does not replace the search results. */
export const ALateEarlierAnswerIsIgnored: Story = {
  beforeEach: () => {
    let answerFirst: () => void = () => {};
    const first = new Promise<{ items: ReturnType<typeof buildProjectListItem>[]; total: number }>((resolve) => {
      answerFirst = () => resolve({ items: [buildProjectListItem({ id: "p-old", name: "Earlier list", is_favorite: true })], total: 1 });
    });
    spyOn(api, "getPage").mockImplementation(async (path: string): Promise<never> => {
      if (!path.includes("search=")) return first as Promise<never>;
      // The first request answers only after the search has.
      setTimeout(answerFirst, 20);
      return { items: [buildProjectListItem({ id: "p-new", name: "Search result", is_favorite: true })], total: 1 } as never;
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(await canvas.findByRole("textbox", { name: "Search projects" }), "x");
    await expect(await canvas.findByText("Search result")).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 100));
    await expect(canvas.queryByText("Earlier list")).not.toBeInTheDocument();
    await expect(canvas.getByText("Search result")).toBeInTheDocument();
  },
};
