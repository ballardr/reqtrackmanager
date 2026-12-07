import type { Meta, StoryObj } from "@storybook/react-vite";
import { ApiError, api } from "../api/client";
import { expect, spyOn, waitFor, within } from "storybook/test";

import { buildProject, withRouter } from "../testing/storybook-helpers";
import { STRESS_TEXT } from "../testing/stressFixtures";
import { ProjectTrail } from "./ProjectTrail";

/** The nested-project trail drawn above every project page: ancestors as links, the current project last. */
const meta: Meta<typeof ProjectTrail> = {
  title: "Components/ProjectTrail",
  component: ProjectTrail,
  args: { projectId: "project-3" },
  decorators: [withRouter("/projects/project-3/requirements", "/projects/:projectId/*")],
};
export default meta;
type Story = StoryObj<typeof ProjectTrail>;

/** Mocks the two reads the trail makes. */
function mockTrail(ancestors: Array<{ id: string; name: string }>, name = "Release 2") {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/ancestors")) return ancestors;
    return buildProject({ id: "project-3", name });
  });
}

/** Ancestors are links to their overview pages, outermost first; the current project is last and not a link. */
export const Nested: Story = {
  beforeEach: () => { mockTrail([{ id: "project-1", name: "Solstice Programme" }, { id: "project-2", name: "Atlas Platform" }]); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const nav = await canvas.findByRole("navigation", { name: "Project trail" });
    const links = within(nav).getAllByRole("link");
    await expect(links.map((l) => l.textContent)).toEqual(["Solstice Programme", "Atlas Platform"]);
    await expect(links[0]).toHaveAttribute("href", "/projects/project-1");
    await expect(links[1]).toHaveAttribute("href", "/projects/project-2");
    const current = within(nav).getByText("Release 2");
    await expect(current).toHaveAttribute("aria-current", "page");
    await expect(current.closest("a")).toBeNull();
  },
};

/** A project with no parent the person may open has no trail; the server truncates at an ancestor they cannot open. */
export const NotNested: Story = {
  beforeEach: () => { mockTrail([]); },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    await expect(within(canvasElement).queryByRole("navigation")).not.toBeInTheDocument();
  },
};

/** A refused or failed read draws nothing rather than an error. */
export const ReadRefused: Story = {
  beforeEach: () => { spyOn(api, "get").mockRejectedValue(new ApiError(403, "No access.")); },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    await expect(within(canvasElement).queryByRole("navigation")).not.toBeInTheDocument();
  },
};

/** Long project names wrap inside the line and never widen the page. */
export const LongText: Story = {
  decorators: [(Story) => <div style={{ width: 360 }}><Story /></div>],
  beforeEach: () => { mockTrail([{ id: "project-1", name: STRESS_TEXT.name }, { id: "project-2", name: STRESS_TEXT.word }], STRESS_TEXT.name); },
  play: async ({ canvasElement }) => {
    const nav = await within(canvasElement).findByRole("navigation", { name: "Project trail" });
    await expect(nav.scrollWidth).toBeLessThanOrEqual(nav.clientWidth + 1);
  },
};
