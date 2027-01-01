import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { ModuleRoleLink } from "../api/moduleRoleLinks";
import { buildUser, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { ModuleRoleLinkSettings } from "./ModuleRoleLinkSettings";

const LINK: ModuleRoleLink = {
  module_key: "designs", link_key: "review_roles", name: "Review roles also apply to designs", description: "A Reviewer is also a Design Checker.",
  source_label: "Review roles", enabled: true, source: "organization",
  roles: [{ role_key: "checker", role_name: "Design Checker", source_role_key: "reviewer", source_role_name: "Reviewer" }],
};

const meta: Meta<typeof ModuleRoleLinkSettings> = {
  title: "Components/ModuleRoleLinkSettings",
  component: ModuleRoleLinkSettings,
  args: { scope: { projectId: "project-1" }, moduleKey: "designs", sectionKey: "designs.roleLinks" },
  decorators: [withToast(), withStatefulAuth(buildUser())],
};
export default meta;

type Story = StoryObj<typeof ModuleRoleLinkSettings>;

/** A project sees where the value comes from, chooses its own at once, and can follow again. */
export const Project: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([LINK, { ...LINK, module_key: "other", name: "Another module's link" }]);
    spyOn(api, "put").mockImplementation(async (_path: string, body: unknown) => {
      const { enabled } = body as { enabled: boolean | null };
      return enabled === null ? LINK : { ...LINK, enabled, source: "project" };
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Inherited from organisation")).toBeInTheDocument();
    await expect(canvas.queryByText("Another module's link")).not.toBeInTheDocument();
    await expect(canvas.getByRole("listitem")).toHaveTextContent("Reviewer is also Design Checker");
    const choice = canvas.getByRole("checkbox", { name: LINK.name });
    await userEvent.click(choice);
    await waitFor(() => expect(choice).not.toBeChecked());
    await expect(api.put).toHaveBeenCalledWith("/api/v1/projects/project-1/module-role-links/designs/review_roles", { enabled: false });
    await userEvent.click(canvas.getByRole("button", { name: "Use inherited value" }));
    await waitFor(() => expect(choice).toBeChecked());
  },
};

/** An organisation has nothing to follow, so no source is shown. */
export const Organisation: Story = {
  args: { scope: { organizationId: "org-1" } },
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([LINK]);
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("checkbox", { name: LINK.name })).toBeChecked();
    await expect(within(canvasElement).queryByText("Inherited from organisation")).not.toBeInTheDocument();
  },
};

/** A module without a link that can apply draws no card. */
export const NoLinks: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([]);
  },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    await expect(within(canvasElement).queryByRole("region")).not.toBeInTheDocument();
  },
};
