import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../api/client";
import type { MyOrgMembership } from "../api/types";
import { freshArgs } from "../testing/freshArgs";
import { buildHandlesApi } from "../testing/handleFixtures";
import { buildUser, withAuth } from "../testing/storybook-helpers";
import { MyHandles } from "./MyHandles";

const fakes = freshArgs({ api: () => buildHandlesApi() });

function membership(overrides: Partial<MyOrgMembership> = {}): MyOrgMembership {
  return {
    organization_id: "org-1", organization_name: "Acme", handle: "vanbergj", handles_enabled: true, org_roles: ["member"],
    groups: [], projects: [], ...overrides,
  };
}

/** The person's own handle in each organisation that shows handles, saved on its own. */
const meta: Meta<typeof MyHandles> = {
  title: "Components/MyHandles",
  component: MyHandles,
  decorators: [withAuth(buildUser({ id: "user-1" }))],
  beforeEach: fakes.beforeEach,
  args: { memberships: [membership()], ...fakes.args },
};
export default meta;

type Story = StoryObj<typeof MyHandles>;

export const EditingOwnHandle: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const field = await canvas.findByRole("textbox", { name: "Your handle in Acme" });
    await expect(field).toHaveValue("vanbergj");
    await expect(canvas.getByRole("button", { name: "Save handle" })).toBeDisabled();
    await userEvent.clear(field);
    await userEvent.type(field, "@Jane.VB");
    await userEvent.click(canvas.getByRole("button", { name: "Save handle" }));
    await waitFor(() => expect(args.api!.setHandle).toHaveBeenCalledWith("org-1", "user-1", "Jane.VB"));
  },
};

/** With self-service off a member sees their handle but cannot edit it; an administrator still can. */
export const LockedWhenTheOrganisationDoesNotLetMembersChangeIt: Story = {
  args: { memberships: [membership({ handles_self_service: false }), membership({ organization_id: "org-2", organization_name: "Globex", handles_self_service: false, org_roles: ["org_admin"] })] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const locked = await canvas.findByRole("textbox", { name: "Your handle in Acme" });
    await expect(locked).toBeDisabled();
    await expect(canvas.getByText("Your organisation lets only administrators change handles.")).toBeInTheDocument();
    await expect(canvas.getByRole("textbox", { name: "Your handle in Globex" })).toBeEnabled();
    await expect(canvas.getAllByRole("button", { name: "Save handle" })).toHaveLength(1);
  },
};

export const ATakenHandleShowsTheServerMessage: Story = {
  args: { api: buildHandlesApi({ setHandle: async () => { throw new ApiError(409, "This handle is already taken, or was taken before, in this organisation."); } }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const field = await canvas.findByRole("textbox", { name: "Your handle in Acme" });
    await userEvent.clear(field);
    await userEvent.type(field, "taken");
    await userEvent.click(canvas.getByRole("button", { name: "Save handle" }));
    await expect(await canvas.findByText(/already taken/)).toBeInTheDocument();
  },
};

export const OneFieldPerOrganisationThatShowsHandles: Story = {
  args: {
    memberships: [
      membership(),
      membership({ organization_id: "org-2", organization_name: "Globex", handle: "bergj" }),
      membership({ organization_id: "org-3", organization_name: "Hidden", handle: null, handles_enabled: false }),
    ],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("textbox", { name: "Your handle in Acme" })).toBeInTheDocument();
    await expect(canvas.getByRole("textbox", { name: "Your handle in Globex" })).toBeInTheDocument();
    await expect(canvas.queryByRole("textbox", { name: "Your handle in Hidden" })).not.toBeInTheDocument();
  },
};

export const NothingWhenNoOrganisationShowsHandles: Story = {
  args: { memberships: [membership({ handle: null, handles_enabled: false })] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("textbox")).not.toBeInTheDocument();
  },
};
