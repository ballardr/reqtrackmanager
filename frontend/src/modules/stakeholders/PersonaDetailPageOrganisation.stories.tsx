import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildEndState, buildFileAsset, buildUser, withAuth, withRouter, withToast } from "../../testing/storybook-helpers";
import { buildPersona } from "./fixtures";
import { PersonaDetailPage } from "./PersonaDetailPage";
import type { Persona, PersonaComment } from "./types";
import { answerRecordAccess } from "../../testing/recordAccessFixtures";

/**
 * The organisation route of the Persona page (`/orgs/:organizationId/...`): every read and write the page makes goes to
 * the organisation's Stakeholders API, never a project's, so an organisation Persona can be activated, discussed and
 * given files from its own page.
 */
const ORG_ID = "org-1";
const PERSONA_ID = "persona-1";
const ORG_BASE = `/api/v1/orgs/${ORG_ID}/modules/stakeholders`;
const RECORD = `${ORG_BASE}/personas/${PERSONA_ID}`;

const ORG_PERSONA = buildPersona({ scope: "organization", organization_id: ORG_ID, project_id: null, unique_code: "PER-001" });

function comment(overrides: Partial<PersonaComment> = {}): PersonaComment {
  return {
    id: "comment-1", persona_id: PERSONA_ID, author_id: "user-2", author_display_name: "Jamie Lee", body: "Please confirm the goals.",
    created_at: "2026-01-12T09:00:00Z", edited_at: null, attachments: [], can_delete: false, reaction_count: 0, reacted_by_me: false,
    ...overrides,
  };
}

function mockReads(current: Persona, comments: PersonaComment[] = [], versions: unknown[] = []) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    const access = answerRecordAccess(path);
    if (access) return access;
    if (path === `/api/v1/orgs/${ORG_ID}/users`) return [];
    if (path === `${ORG_BASE}/persona-types`) return [{ id: "type-primary", name: "Primary", display_order: 0, is_active: true }];
    if (path === `${RECORD}/stakeholders`) return [];
    if (path.endsWith("/end-state")) return buildEndState();
    if (path.endsWith("/watchers")) return [];
    if (path.endsWith("/subscription")) return { is_subscribed: false };
    if (path.includes(`/artefacts/persona/${PERSONA_ID}/link-graph`)) return { nodes: [], edges: [], truncated: false };
    if (path === RECORD) return current;
    if (path === `${RECORD}/versions`) return versions;
    if (path === `${RECORD}/comments`) return comments;
    if (path === `${RECORD}/files`) return [];
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const meta: Meta<typeof PersonaDetailPage> = {
  title: "Modules/Stakeholders/PersonaDetailPage/Organisation route",
  component: PersonaDetailPage,
  decorators: [
    withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    withRouter(`/orgs/${ORG_ID}/modules/stakeholders/personas/${PERSONA_ID}`, "/orgs/:organizationId/modules/stakeholders/personas/:personaId"),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof PersonaDetailPage>;

/** The page reads the record, its versions, comments and files from the organisation's API and nothing from a project's. */
export const ReadsEverythingFromTheOrganisationApi: Story = {
  beforeEach: () => mockReads({ ...ORG_PERSONA, version_number: 2 }, [comment()], [
    { id: "v1", persona_id: PERSONA_ID, version_number: 1, valid_from: "2026-01-10T09:00:00Z", valid_to: "2026-01-11T09:00:00Z", name: "Field Technician", status: "draft", weight: null, owner: null, champion: null, change_note: "Initial creation.", created_at: "2026-01-10T09:00:00Z" },
    { id: "v2", persona_id: PERSONA_ID, version_number: 2, valid_from: "2026-01-11T09:00:00Z", valid_to: null, name: "Field Technician", status: "active", weight: 2, owner: null, champion: null, change_note: "Activated", created_at: "2026-01-11T09:00:00Z" },
  ]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Please confirm the goals.")).toBeInTheDocument());
    await waitFor(() => expect(canvas.getByText("Initial creation.")).toBeInTheDocument());
    const paths = (api.get as unknown as { mock: { calls: [string][] } }).mock.calls.map(([path]) => path);
    for (const path of [RECORD, `${RECORD}/versions`, `${RECORD}/comments`, `${RECORD}/files`]) await expect(paths).toContain(path);
    await expect(paths.filter((path) => path.includes("/projects/"))).toEqual([]);
  },
};

/** Activating from the lifecycle track posts to the organisation's activate route. */
export const ActivatesThroughTheOrganisationApi: Story = {
  beforeEach: () => {
    mockReads({ ...ORG_PERSONA, status: "draft" });
    spyOn(api, "post").mockResolvedValue({ ...ORG_PERSONA, status: "active" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Next step: Active" }));
    await userEvent.click(canvas.getByRole("button", { name: "Next step: Active" }));
    await userEvent.click(within(document.body).getByRole("button", { name: "Promote to Active" }));
    await userEvent.click(within(within(document.body).getByRole("dialog", { name: "Activate this Persona?" })).getByRole("button", { name: "Activate" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${RECORD}/activate`, { comment: null }));
  },
};

/** A first click on the heart adds it (PUT) and a second removes it (DELETE), on the organisation's comment route. */
export const HeartAddsThenRemovesOnTheOrganisationRoute: Story = {
  beforeEach: () => {
    mockReads(ORG_PERSONA, [comment()]);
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
    mockReads(ORG_PERSONA);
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
