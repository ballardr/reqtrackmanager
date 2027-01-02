import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildEndState, buildFileAsset, buildUser, withAuth, withRouter, withToast } from "../../testing/storybook-helpers";
import { buildStakeholder, buildStakeholderGroup, buildStakeholderScheme } from "./fixtures";
import { StakeholderDetailPage } from "./StakeholderDetailPage";
import type { Stakeholder, StakeholderComment } from "./types";
import { answerRecordAccess } from "../../testing/recordAccessFixtures";

/**
 * The organisation route of the Stakeholder page (`/orgs/:organizationId/...`): every read and write the page makes
 * goes to the organisation's Stakeholders API, never a project's, so an organisation Stakeholder can be discussed,
 * given files and placed in organisation groups from its own page.
 */
const ORG_ID = "org-1";
const STAKEHOLDER_ID = "stakeholder-1";
const ORG_BASE = `/api/v1/orgs/${ORG_ID}/modules/stakeholders`;
const RECORD = `${ORG_BASE}/stakeholders/${STAKEHOLDER_ID}`;

const ORG_STAKEHOLDER = buildStakeholder({ scope: "organization", organization_id: ORG_ID, project_id: null });
const GROUPS = [buildStakeholderGroup({ id: "client", name: "Client" }), buildStakeholderGroup({ id: "ops", name: "Operations", unique_code: "SGP-002" })];

function comment(overrides: Partial<StakeholderComment> = {}): StakeholderComment {
  return {
    id: "comment-1", stakeholder_id: STAKEHOLDER_ID, author_id: "user-2", author_display_name: "Jamie Lee", body: "Please confirm the cadence.",
    created_at: "2026-01-12T09:00:00Z", edited_at: null, attachments: [], can_delete: false, reaction_count: 0, reacted_by_me: false,
    ...overrides,
  };
}

function mockReads(current: Stakeholder, comments: StakeholderComment[] = [], versions: unknown[] = []) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    const access = answerRecordAccess(path);
    if (access) return access;
    if (path === `/api/v1/orgs/${ORG_ID}/users`) return [];
    if (path === `/api/v1/orgs/${ORG_ID}/scoring-schemes/stakeholder`) return buildStakeholderScheme();
    if (path === `${ORG_BASE}/stakeholder-groups`) return GROUPS;
    if (path === `${ORG_BASE}/stakeholder-types`) return [{ id: "stype-regulator", name: "Regulator", display_order: 0, is_active: true }];
    if (path === `${ORG_BASE}/personas`) return [];
    if (path.startsWith(`${ORG_BASE}/stakeholders/cadence-hint`)) return { quadrant: "manage_closely", suggested_cadence: "monthly" };
    if (path.endsWith("/end-state")) return buildEndState();
    if (path.endsWith("/watchers")) return [];
    if (path.endsWith("/subscription")) return { is_subscribed: false };
    if (path.includes(`/artefacts/stakeholder/${STAKEHOLDER_ID}/link-graph`)) return { nodes: [], edges: [], truncated: false };
    if (path === `${RECORD}/personas` || path === `${RECORD}/needs` || path === `${RECORD}/engagements`) return [];
    if (path === RECORD) return current;
    if (path === `${RECORD}/versions`) return versions;
    if (path === `${RECORD}/comments`) return comments;
    if (path === `${RECORD}/files`) return [];
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const meta: Meta<typeof StakeholderDetailPage> = {
  title: "Modules/Stakeholders/StakeholderDetailPage/Organisation route",
  component: StakeholderDetailPage,
  decorators: [
    withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    withRouter(`/orgs/${ORG_ID}/modules/stakeholders/stakeholders/${STAKEHOLDER_ID}`, "/orgs/:organizationId/modules/stakeholders/stakeholders/:stakeholderId"),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof StakeholderDetailPage>;

/** The page reads the record, its versions, comments and files from the organisation's API and nothing from a project's. */
export const ReadsEverythingFromTheOrganisationApi: Story = {
  beforeEach: () => mockReads({ ...ORG_STAKEHOLDER, version_number: 2 }, [comment()], [
    { id: "v1", stakeholder_id: STAKEHOLDER_ID, version_number: 1, valid_from: "2026-01-10T09:00:00Z", valid_to: "2026-01-11T09:00:00Z", name: "Pat Regulator", status: "draft", owner: null, change_note: "Initial creation.", created_at: "2026-01-10T09:00:00Z" },
    { id: "v2", stakeholder_id: STAKEHOLDER_ID, version_number: 2, valid_from: "2026-01-11T09:00:00Z", valid_to: null, name: "Pat Regulator", status: "active", owner: null, change_note: "Activated", created_at: "2026-01-11T09:00:00Z" },
  ]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Please confirm the cadence.")).toBeInTheDocument());
    await waitFor(() => expect(canvas.getByText("Initial creation.")).toBeInTheDocument());
    const paths = (api.get as unknown as { mock: { calls: [string][] } }).mock.calls.map(([path]) => path);
    for (const path of [RECORD, `${RECORD}/versions`, `${RECORD}/comments`, `${RECORD}/files`]) await expect(paths).toContain(path);
    await expect(paths.filter((path) => path.includes("/projects/"))).toEqual([]);
  },
};

/** Groups are set with one save on the organisation's route; only organisation groups can be chosen. */
export const GroupsAreSetThroughTheOrganisationApi: Story = {
  beforeEach: () => {
    mockReads(ORG_STAKEHOLDER);
    spyOn(api, "put").mockResolvedValue([{ id: "ops", name: "Operations", scope: "organization", parent_group_id: null, unique_code: "SGP-002", organization_id: ORG_ID }]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Organisation groups" }));
    await userEvent.click(within(document.body).getByRole("checkbox", { name: "Operations" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save groups" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${RECORD}/groups`, { group_ids: ["ops"] }));
  },
};

/** A first click on the heart adds it (PUT) and a second removes it (DELETE), on the organisation's comment route. */
export const HeartAddsThenRemovesOnTheOrganisationRoute: Story = {
  beforeEach: () => {
    mockReads(ORG_STAKEHOLDER, [comment()]);
    spyOn(api, "put").mockResolvedValue(undefined);
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const url = `${RECORD}/comments/comment-1/reaction`;
    await waitFor(() => expect(canvas.getByRole("button", { name: "Like this comment" })).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Like this comment" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(url));
    await expect(api.delete).not.toHaveBeenCalled();
    await waitFor(() => expect(canvas.getByRole("button", { name: "Like this comment" })).toHaveAttribute("aria-pressed", "true"));
    await userEvent.click(canvas.getByRole("button", { name: "Like this comment" }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(url));
  },
};

/** A comment is posted and a file attached to the record through the organisation's routes. */
export const PostsCommentsAndFilesToTheOrganisationApi: Story = {
  beforeEach: () => {
    mockReads(ORG_STAKEHOLDER);
    spyOn(api, "post").mockResolvedValue(comment({ id: "comment-2", body: "Agreed.", author_id: "user-1", author_display_name: "Alex Morgan" }));
    spyOn(api, "postFile").mockResolvedValue(buildFileAsset({ filename: "brief.txt" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("textbox", { name: "Add a comment" })).toBeInTheDocument());
    await userEvent.type(canvas.getByRole("textbox", { name: "Add a comment" }), "Agreed.");
    await userEvent.click(canvas.getByRole("button", { name: "Add comment" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${RECORD}/comments`, { body: "Agreed." }));
    const attachments = within(canvas.getByRole("region", { name: "Attachments" }));
    await userEvent.upload(attachments.getByLabelText("Attach a file"), new File(["x"], "brief.txt", { type: "text/plain" }));
    await waitFor(() => expect(api.postFile).toHaveBeenCalledWith(`${RECORD}/files`, expect.any(File)));
    await waitFor(() => expect(attachments.getByText("brief.txt")).toBeInTheDocument());
  },
};
