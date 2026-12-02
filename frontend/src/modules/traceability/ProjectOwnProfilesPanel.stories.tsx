import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { expectHeaderOrdersText } from "../../testing/sortHelpers";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { ORG_ID, OWN_PROFILE, ownProfilesResponse, profileScreenResponse } from "./profileFixtures";
import { ProjectOwnProfilesPanel } from "./ProjectOwnProfilesPanel";
import type { OwnProfiles, ProfileDetail } from "./types";

const PROJECT_ID = "proj-1";
const OWN_URL = `/api/v1/projects/${PROJECT_ID}/modules/traceability/own-profiles`;
const SECOND: ProfileDetail = { ...OWN_PROFILE, id: "own-2", name: "Programme safety", mode: "enforced", description: "", contributions: [] };

const meta: Meta<typeof ProjectOwnProfilesPanel> = {
  title: "Modules/Governance/ProjectOwnProfilesPanel",
  component: ProjectOwnProfilesPanel,
  args: { projectId: PROJECT_ID },
  decorators: [withToast(), withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof ProjectOwnProfilesPanel>;

/** Serves the list and the reads a profile page makes. */
function mockReads(response: OwnProfiles) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === OWN_URL) return response;
    const opened = response.profiles.find((p) => path.endsWith(`/profiles/${p.id}`));
    const found = profileScreenResponse(path, (opened ?? OWN_PROFILE) as ProfileDetail);
    if (found !== undefined) return found;
    throw new Error(`Unmocked GET: ${path}`);
  });
}

/** Each profile the project owns shows its mode, what it reaches and the policy it holds; the columns order the rows. */
export const ListsTheProjectsProfiles: Story = {
  beforeEach: () => mockReads(ownProfilesResponse([OWN_PROFILE, SECOND])),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Profiles this project owns" });
    await expect(within(table).getByText("Programme review")).toBeInTheDocument();
    await expect(within(table).getAllByText("This project and its nested projects").length).toBeGreaterThan(0);
    await expect(within(table).getByText("Review policy 1")).toBeInTheDocument();
    await expectHeaderOrdersText(table, "Name");
  },
};

/** With no profile the empty state says what a project's profile is; New profile is the one call to action. */
export const Empty: Story = {
  beforeEach: () => mockReads(ownProfilesResponse([])),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/owns no governance profile/)).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "New profile" })).toBeInTheDocument();
  },
};

/** When the organisation does not let the project define profiles, the page says what decided and offers no New profile. */
export const NotAllowed: Story = {
  beforeEach: () => mockReads(ownProfilesResponse([OWN_PROFILE], { can_define: false, decided_by: "the organisation setting" })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/does not let this project define profiles \(the organisation setting\)/)).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "New profile" })).toBeNull();
    await expect(canvas.getByRole("table", { name: "Profiles this project owns" })).toBeInTheDocument();
  },
};

/** Creating a profile sends it to the project's own route, which offers only the project and its nested projects. */
export const CreatesAndOpensTheProfile: Story = {
  beforeEach: () => {
    // The page the created profile opens reads it back, so the mock already holds it.
    mockReads(ownProfilesResponse([OWN_PROFILE, SECOND]));
    spyOn(api, "post").mockResolvedValue(SECOND);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "New profile" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "New profile" }));
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Programme safety");
    await userEvent.click(dialog.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(OWN_URL, expect.objectContaining({ name: "Programme safety" })));
    await expect(await canvas.findByRole("tab", { name: "Overview" })).toBeInTheDocument();
  },
};

/** Opening a profile replaces the list with the profile's page; Own profiles returns to the list. */
export const OpensAProfile: Story = {
  beforeEach: () => mockReads(ownProfilesResponse([OWN_PROFILE])),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Programme review" }));
    await expect(await canvas.findByRole("heading", { name: "Programme review" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: /Own profiles/ }));
    await expect(await canvas.findByRole("table", { name: "Profiles this project owns" })).toBeInTheDocument();
  },
};

/** Delete asks first, naming what is removed and that the reached projects' managers are told. */
export const DeletesAfterConfirming: Story = {
  beforeEach: () => {
    mockReads(ownProfilesResponse([OWN_PROFILE]));
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Actions for Programme review" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Delete profile" }));
    const confirm = within(await within(document.body).findByRole("dialog", { name: "Delete profile" }));
    await expect(confirm.getByText(/managers of those projects are told/)).toBeInTheDocument();
    await userEvent.click(confirm.getByRole("button", { name: "Delete profile" }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(`/api/v1/orgs/${ORG_ID}/modules/traceability/profiles/own-1`));
    await expect(await within(document.body).findByText("Profile deleted.")).toBeInTheDocument();
  },
};

/** A refused load offers Retry. */
export const LoadFailure: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Server error."));
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("button", { name: "Retry" })).toBeInTheDocument();
  },
};

/** Long profile names keep the columns and the row menus where they are. */
export const LongText: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) =>
      ownProfilesResponse([
        { ...OWN_PROFILE, name: stressText(path.includes("proj-long"), OWN_PROFILE.name) },
        { ...SECOND, name: stressText(path.includes("proj-long"), SECOND.name, "word") },
      ]),
    );
  },
  render: (args) => (
    <TextStress render={(long) => <ProjectOwnProfilesPanel {...args} projectId={long ? "proj-long" : "proj-short"} />} />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(canvasElement.querySelectorAll("table").length).toBe(2));
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { ...ListsTheProjectsProfiles, globals: { theme: "dark" } };
