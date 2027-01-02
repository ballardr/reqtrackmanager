import type { Meta, StoryObj } from "@storybook/react-vite";
import { Route, Routes, MemoryRouter, useLocation } from "react-router-dom";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { ApiError, api } from "../../api/client";
import type { OrgGroup, OrgUser, Principal, ProjectGroup } from "../../api/types";
import { buildGraph, buildGraphNode } from "../../testing/artefactLinksFixtures";
import { buildProject, buildUser, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { EngagementDetailPage } from "./EngagementDetailPage";
import { buildEngagement, buildFinding, buildPersona, buildStakeholder, buildStakeholderGroup } from "./fixtures";
import type {
  AnonymousParticipant, Engagement, EngagementAudience, EngagementOutcome, EngagementParticipant, EngagementPersona, EngagementPersonaReached,
  EngagementPrompt,
} from "./types";
import { chooseRecordAction } from "../../testing/recordActions";
import { clickThatCloses } from "../../testing/clickThatCloses";
import { answerRecordAccess, asReader } from "../../testing/recordAccessFixtures";
import { expectReaderPage } from "../../testing/readerView";

const PROJECT_ID = "project-1";
const ENGAGEMENT_ID = "engagement-1";
const BASE = `/api/v1/projects/${PROJECT_ID}/modules/stakeholders`;
const EBASE = `${BASE}/engagements/${ENGAGEMENT_ID}`;
const DETAIL_PATH = `/projects/${PROJECT_ID}/modules/stakeholders/engagements/${ENGAGEMENT_ID}`;

const ORG_USERS: OrgUser[] = [
  {
    user_id: "user-2", email: "jamie.lee@example.com", display_name: "Jamie Lee", is_active: true, is_archived: false,
    roles: ["member"], display_name_locked: false, last_login_at: null, is_2fa_enabled: false, module_roles: [], custom_roles: [],
  },
];
const ORG_GROUPS: OrgGroup[] = [
  { manager_count: 0, id: "group-1", name: "Platform Architecture", member_user_ids: ["user-2"], member_org_group_ids: [], idp_synced_group_name: null, granted_org_role: null },
];
const PROJECT_GROUPS: ProjectGroup[] = [];
const TEAM: Principal = { type: "org_group", id: "group-1", label: "Platform Architecture", member_count: 3, exists: true };

const PARTICIPANTS: EngagementParticipant[] = [{ link_id: "pa1", stakeholder_id: "stakeholder-1", name: "Pat Regulator", scope: "project", unique_code: "STK-001", organization_id: null }];
const PERSONAS: EngagementPersona[] = [{ link_id: "pe1", persona_id: "persona-1", name: "Field Technician", scope: "project", unique_code: "PER-001", organization_id: null }];
const reached = (researchExtras: boolean): EngagementPersonaReached[] => [
  { persona_id: "persona-1", name: "Field Technician", scope: "project", unique_code: "PER-001", organization_id: null, link_id: "pe1", covered: true, via_participants: false, via_anonymous: researchExtras },
  { persona_id: "persona-2", name: "Safety Officer", scope: "project", unique_code: "PER-002", organization_id: null, link_id: null, covered: false, via_participants: true, via_anonymous: false },
];
const AUDIENCES: EngagementAudience[] = [{ link_id: "au1", group_id: "g-client", name: "Client", scope: "organization" }];
const OUTCOMES: EngagementOutcome[] = [{ link_id: "o1", kind: "raised", target_type: "pain_point", target_id: "pp-1", label: "Reports arrive late" }];
const PROMPTS: EngagementPrompt[] = [
  { id: "pr1", engagement_id: ENGAGEMENT_ID, sort_order: 0, prompt: "Walk me through an inspection", response_notes: "Starts with the checklist." },
];
const ANONYMOUS: AnonymousParticipant[] = [
  { id: "ap1", engagement_id: ENGAGEMENT_ID, label: "Participant 1", persona_id: "persona-1", persona_name: "Field Technician" },
];

interface Mocks {
  researchExtras?: boolean;
  /** Milliseconds the sub-component listing takes to answer (default none), so the research extras are unknown for a while. */
  subcomponentsDelayMs?: number;
  /** The project's Stakeholders (default: Pat Regulator and Sam Client). */
  stakeholders?: ReturnType<typeof buildStakeholder>[];
}

function mockDetailApis(
  current: Engagement,
  { researchExtras = false, subcomponentsDelayMs = 0, stakeholders = [buildStakeholder(), buildStakeholder({ id: "stakeholder-2", name: "Sam Client" })] }: Mocks = {},
) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    const access = answerRecordAccess(path);
    if (access) return access;
    if (path === `/api/v1/projects/${PROJECT_ID}`) return buildProject({ id: PROJECT_ID, organization_id: "org-1" });
    if (path === "/api/v1/orgs/org-1/groups") return ORG_GROUPS;
    if (path === `/api/v1/projects/${PROJECT_ID}/groups`) return PROJECT_GROUPS;
    if (path === "/api/v1/orgs/org-1/users") return ORG_USERS;
    if (path.startsWith("/api/v1/orgs/org-1/users/search")) return { members: ORG_USERS, external: null };
    if (path === `${BASE}/subcomponents`) {
      if (subcomponentsDelayMs > 0) await new Promise((resolve) => setTimeout(resolve, subcomponentsDelayMs));
      return [{ module_key: "stakeholders", subcomponent_key: "research_extras", name: "Research extras", effective_enabled: researchExtras }];
    }
    if (path === `${BASE}/stakeholders`) return stakeholders;
    if (path === `${BASE}/personas`) return [buildPersona()];
    if (path === `${BASE}/stakeholder-groups`) return [buildStakeholderGroup({ id: "g-client", name: "Client" }), buildStakeholderGroup({ id: "g-ops", name: "Operations" })];
    if (path.includes(`/artefacts/engagement/${ENGAGEMENT_ID}/link-graph`)) {
      return buildGraph([[buildGraphNode({ type: "pain_point", id: "pp-1", type_label: "Pain Point", label: "Reports arrive late", status: null })]]);
    }
    if (path === EBASE) return current;
    if (path === `${EBASE}/participants`) return PARTICIPANTS;
    if (path === `${EBASE}/personas`) return PERSONAS;
    if (path === `${EBASE}/personas-reached`) return reached(researchExtras);
    if (path === `${EBASE}/audiences`) return AUDIENCES;
    if (path === `${EBASE}/outcomes`) return OUTCOMES;
    if (path === `${BASE}/engagement-outcome-target-types`) return [{ type: "stakeholder_need", can_create: true }];
    if (path.startsWith(`${BASE}/engagement-outcome-targets`)) return [];
    if (path === `${EBASE}/prompts`) return PROMPTS;
    if (path === `${EBASE}/anonymous-participants`) return ANONYMOUS;
    if (path === `${EBASE}/findings`) return [buildFinding()];
    if (path.includes("/artefacts/research_finding/finding-1/link-graph")) return buildGraph([]);
    if (path.endsWith("/comments")) return [];
    if (path.endsWith("/files")) return [];
    throw new Error(`Unmocked GET: ${path}`);
  });
}

/** Shows the current location, rendered by the catch-all route so navigation away from the page can be asserted. */
function LocationProbe() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname}</div>;
}

const meta: Meta<typeof EngagementDetailPage> = {
  title: "Modules/Stakeholders/EngagementDetailPage",
  component: EngagementDetailPage,
  decorators: [
    withStatefulAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    (Story) => (
      <MemoryRouter initialEntries={[DETAIL_PATH]}>
        <Routes>
          <Route path="/projects/:projectId/modules/stakeholders/engagements/:engagementId" element={<Story />} />
          <Route path="*" element={<LocationProbe />} />
        </Routes>
      </MemoryRouter>
    ),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof EngagementDetailPage>;

export const ShowsFieldsPeopleAndOutcomes: Story = {
  beforeEach: () => mockDetailApis(buildEngagement({ retain_until: "2027-03-12" })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Quarterly review with the regulator" })).toBeInTheDocument());
    // Channel renders through its label map.
    await expect(canvas.getByText("Meeting", { exact: true })).toBeInTheDocument();
    await expect(canvas.queryByText("meeting")).not.toBeInTheDocument();
    await expect(canvas.getByText("Walk through the audit findings.")).toBeInTheDocument();
    await expect(canvas.getByText("Agreed to share evidence by the end of April.")).toBeInTheDocument();
    await expect(canvas.getByTestId("consent")).toHaveTextContent("Consent recorded: Yes");
    await expect(canvas.getByTestId("retention")).toHaveTextContent("Retain until 2027-03-12");
    await waitFor(() => expect(canvas.getByRole("link", { name: "Pat Regulator" })).toHaveAttribute("href", `/projects/${PROJECT_ID}/modules/stakeholders/stakeholders/stakeholder-1`));
    await expect(canvas.getByRole("link", { name: "Field Technician" })).toHaveAttribute("href", `/projects/${PROJECT_ID}/modules/stakeholders/personas/persona-1`);
    await waitFor(() => expect(canvas.getByText(/Raised · Pain Point:/)).toBeInTheDocument());
    await expect(canvas.getByText("Client")).toBeInTheDocument();
  },
};

/** Every chip that names a person record carries the icon of its kind, beside the Facilitators' own icons. */
export const EveryPersonChipShowsItsKindIcon: Story = {
  beforeEach: () => mockDetailApis(buildEngagement({ anonymous_participant_count: 1 }), { researchExtras: true }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByText("Participant 1"));
    await expect(canvas.getByRole("img", { name: "Stakeholder" })).toBeInTheDocument();
    await expect(canvas.getByRole("img", { name: "Anonymous participant" })).toBeInTheDocument();
    await waitFor(() => expect(canvas.getAllByRole("img", { name: "Persona" }).length).toBeGreaterThan(0));
    await waitFor(() => expect(canvas.getByRole("img", { name: "Stakeholder Group" })).toBeInTheDocument());
  },
};

/** Codes beside participants and Personas are hidden by default (as Facilitators show none) and a menu item reveals them. */
export const RecordCodesAreHiddenUntilShown: Story = {
  beforeEach: () => mockDetailApis(buildEngagement()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "Pat Regulator" })).toBeInTheDocument());
    await expect(canvas.queryByText("STK-001")).not.toBeInTheDocument();
    await chooseRecordAction(canvas, "Engagement", "Show codes");
    await waitFor(() => expect(canvas.getByText("STK-001")).toBeInTheDocument());
    await chooseRecordAction(canvas, "Engagement", "Hide codes");
    await waitFor(() => expect(canvas.queryByText("STK-001")).not.toBeInTheDocument());
  },
};

/** Past the retain-until date the engagement is flagged for review; nothing is deleted. */
export const RetentionDueIsFlagged: Story = {
  beforeEach: () => mockDetailApis(buildEngagement({ retain_until: "2026-04-01", retention_due: true })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Retention review due")).toBeInTheDocument());
    await expect(canvas.getByTestId("retention")).toHaveTextContent("the date has been reached");
  },
};

/** With the research extras off the core log still works and the extras blocks are not rendered. */
export const ResearchExtrasHiddenWhenOff: Story = {
  beforeEach: () => mockDetailApis(buildEngagement(), { researchExtras: false }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("link", { name: "Pat Regulator" }));
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(`${BASE}/subcomponents`));
    await expect(canvas.queryByText("Session prompts")).not.toBeInTheDocument();
    await expect(canvas.queryByText("Anonymous participants")).not.toBeInTheDocument();
    await expect(canvas.queryByText("Findings")).not.toBeInTheDocument();
  },
};

export const ResearchExtrasShownWhenOn: Story = {
  beforeEach: () => mockDetailApis(buildEngagement({ anonymous_participant_count: 1 }), { researchExtras: true }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Session prompts")).toBeInTheDocument());
    await expect(canvas.getByText("Walk me through an inspection")).toBeInTheDocument();
    await expect(canvas.getByText("Participant 1")).toBeInTheDocument();
    await expect(canvas.queryByLabelText("Persona represented by Participant 1")).not.toBeInTheDocument();
    await expect(canvas.getByText("Technicians skip the checklist when offline")).toBeInTheDocument();
  },
};

export const AddsAParticipantFromTheUnlinkedCandidates: Story = {
  beforeEach: () => {
    mockDetailApis(buildEngagement());
    spyOn(api, "post").mockResolvedValue({ link_id: "pa2", stakeholder_id: "stakeholder-2", name: "Sam Client", scope: "project" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Add to Participants" }));
    await userEvent.click(canvas.getByRole("button", { name: "Add to Participants" }));
    const popover = within(within(document.body).getByRole("dialog", { name: "Add to Participants" }));
    // Pat already takes part, so is not offered again.
    await expect(popover.queryByRole("checkbox", { name: "Participant Pat Regulator" })).not.toBeInTheDocument();
    await userEvent.click(popover.getByRole("checkbox", { name: "Participant Sam Client" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${EBASE}/participants`, { stakeholder_id: "stakeholder-2" }));
  },
};

/** One Participants list holds Stakeholders and anonymous participants; typed text that is not a Stakeholder is added as an anonymous one. Its chip has no Persona select, so it reads like a Stakeholder's. */
export const AnonymousParticipantsShareTheParticipantsList: Story = {
  beforeEach: () => {
    mockDetailApis(buildEngagement({ anonymous_participant_count: 1 }), { researchExtras: true });
    spyOn(api, "post").mockResolvedValue({ id: "ap2", engagement_id: ENGAGEMENT_ID, label: "Participant 2", persona_id: null, persona_name: null });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByText("Participant 1"));
    await expect(canvas.getByRole("link", { name: "Pat Regulator" })).toBeInTheDocument();
    await expect(canvas.queryByText("Anonymous participants")).not.toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: "Add to Participants" }));
    await userEvent.type(await within(document.body).findByRole("searchbox"), "Participant 2");
    await userEvent.click(within(document.body).getByRole("button", { name: "Add “Participant 2” as an anonymous participant" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${EBASE}/anonymous-participants`, { label: "Participant 2" }));
    await userEvent.keyboard("{Escape}");
    await expect(canvas.queryByRole("combobox", { name: /Persona represented by/ })).not.toBeInTheDocument();
  },
};

/** Personas covered lists the recorded ones and those reached through participants; only a recorded one can be removed. */
export const PersonasCoveredIncludeThoseReachedThroughParticipants: Story = {
  beforeEach: () => mockDetailApis(buildEngagement()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("link", { name: "Safety Officer" }));
    await expect(canvas.getByText("via a participant")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Remove Field Technician" })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Remove Safety Officer" })).not.toBeInTheDocument();
  },
};

/** With no Stakeholders in the project the add control is unavailable, so the panel says why and where to add one. */
export const ExplainsWhyNobodyCanBeAddedWhenThereAreNoStakeholders: Story = {
  beforeEach: () => mockDetailApis(buildEngagement(), { stakeholders: [] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/No Stakeholders exist in this project yet\./)).toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: "Add to Participants" })).toBeDisabled();
    await expect(canvas.getByRole("link", { name: "Add a Stakeholder" })).toHaveAttribute("href", `/projects/${PROJECT_ID}/modules/stakeholders/stakeholders`);
  },
};

const PERSON: Principal = { type: "user", id: "user-2", label: "Jamie Lee (jamie@example.com)", member_count: null, exists: true };

/** An engagement can have several facilitators: adding one sends the whole new list, group or user alike. */
export const FacilitatorsCanBeAddedAsUsersOrGroups: Story = {
  beforeEach: () => {
    mockDetailApis(buildEngagement({ facilitators: [PERSON] }));
    spyOn(api, "put").mockResolvedValue(buildEngagement({ facilitators: [PERSON, TEAM] }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Add to Facilitators" }));
    await expect(canvas.getByText("Jamie Lee (jamie@example.com)")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Add to Facilitators" }));
    const popover = within(within(document.body).getByRole("dialog", { name: "Add to Facilitators" }));
    await userEvent.type(popover.getByLabelText("Engagement facilitator"), "platform");
    clickThatCloses(await popover.findByText("Platform Architecture"));
    await waitFor(() =>
      expect(api.put).toHaveBeenCalledWith(EBASE, {
        facilitators: [{ type: "user", id: "user-2" }, { type: "org_group", id: "group-1" }],
      }),
    );
    await waitFor(() => expect(canvas.getByText("Organisation group, 3 members")).toBeInTheDocument());
  },
};

/** Removing a facilitator sends the list without them; removing the last sends an empty list. */
export const FacilitatorCanBeRemoved: Story = {
  beforeEach: () => {
    mockDetailApis(buildEngagement({ facilitators: [PERSON] }));
    spyOn(api, "put").mockResolvedValue(buildEngagement({ facilitators: [] }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Remove Jamie Lee (jamie@example.com)" }));
    await userEvent.click(canvas.getByRole("button", { name: "Remove Jamie Lee (jamie@example.com)" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(EBASE, { facilitators: [] }));
    await waitFor(() => expect(canvas.getByText("Nobody is recorded as running it.")).toBeInTheDocument());
  },
};

export const EditOpensThePrefilledForm: Story = {
  beforeEach: () => {
    mockDetailApis(buildEngagement());
    spyOn(api, "put").mockResolvedValue(buildEngagement({ title: "Renamed review" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Edit" }));
    await userEvent.click(canvas.getByRole("button", { name: "Edit" }));
    const dialog = within(within(document.body).getByRole("dialog", { name: "Edit Quarterly review with the regulator" }));
    await expect(dialog.getByLabelText("Engagement title")).toHaveValue("Quarterly review with the regulator");
    await userEvent.clear(dialog.getByLabelText("Engagement title"));
    await userEvent.type(dialog.getByLabelText("Engagement title"), "Renamed review");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(EBASE, expect.objectContaining({ title: "Renamed review", channel: "meeting" })));
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Renamed review" })).toBeInTheDocument());
  },
};

/** Pressing Edit before the research extras are known waits for them, so the form still holds the anonymous participants. */
export const EditPressedEarlyStillHoldsAnonymousParticipants: Story = {
  beforeEach: () => mockDetailApis(buildEngagement({ anonymous_participant_count: 1 }), { researchExtras: true, subcomponentsDelayMs: 400 }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Edit" }));
    await userEvent.click(canvas.getByRole("button", { name: "Edit" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Edit Quarterly review with the regulator" }));
    await waitFor(() => expect(dialog.getByLabelText("Persona represented by Participant 1")).toHaveValue("persona-1"));
  },
};

/** The edit form holds the participants like the create form: it gives an anonymous participant a Persona later, adds someone who arrived late and saves only what changed. */
export const EditChangesParticipantsAndTheirPersona: Story = {
  beforeEach: () => {
    mockDetailApis(buildEngagement({ anonymous_participant_count: 1 }), { researchExtras: true });
    spyOn(api, "put").mockResolvedValue(buildEngagement());
    spyOn(api, "post").mockResolvedValue({ id: "ap2", engagement_id: ENGAGEMENT_ID, label: "Participant 2", persona_id: null, persona_name: null });
    spyOn(api, "patch").mockResolvedValue({ ...ANONYMOUS[0], persona_id: null, persona_name: null });
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Edit" }));
    await userEvent.click(canvas.getByRole("button", { name: "Edit" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Edit Quarterly review with the regulator" }));
    await waitFor(() => dialog.getByLabelText("Persona represented by Participant 1"));
    await expect(dialog.getByLabelText("Persona represented by Participant 1")).toHaveValue("persona-1");
    await userEvent.selectOptions(dialog.getByLabelText("Persona represented by Participant 1"), "");
    await userEvent.click(dialog.getByRole("button", { name: "Add to Participants" }));
    await userEvent.type(await within(document.body).findByRole("searchbox"), "Participant 2");
    await userEvent.click(within(document.body).getByRole("button", { name: "Add “Participant 2” as an anonymous participant" }));
    await userEvent.keyboard("{Escape}");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith(`${EBASE}/anonymous-participants/ap1`, { persona_id: null }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${EBASE}/anonymous-participants`, { label: "Participant 2", persona_id: null }));
    // Nothing else was recorded or removed, and the content update carries no participant lists.
    await expect(api.delete).not.toHaveBeenCalled();
    await expect(api.put).toHaveBeenCalledWith(EBASE, expect.not.objectContaining({ stakeholder_ids: expect.anything() }));
  },
};

/** The one irreversible action is a tier-2 confirm: the exact title must be typed, and it says what goes. */
export const DeletePermanentlyNeedsTheTypedTitle: Story = {
  beforeEach: () => {
    mockDetailApis(buildEngagement());
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Engagement actions" }));
    await chooseRecordAction(canvas, "Engagement", "Delete permanently");
    const dialog = within(within(document.body).getByRole("dialog", { name: "Permanently delete Quarterly review with the regulator?" }));
    await expect(dialog.getByText(/its comments, and its attachments and files/)).toBeInTheDocument();
    const confirm = dialog.getByRole("button", { name: "Delete permanently" });
    await expect(confirm).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox"), "Quarterly review with the regulator");
    await userEvent.click(confirm);
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(EBASE));
    await waitFor(() => expect(within(document.body).getByText("Engagement permanently deleted.")).toBeInTheDocument());
    // It returns to the list.
    await waitFor(() => expect(canvas.getByTestId("location")).toHaveTextContent(`/projects/${PROJECT_ID}/modules/stakeholders/engagements`));
  },
};

export const LoadFailureShowsAMessage: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new ApiError(404, "Engagement not found."));
  },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByText("Engagement not found.")).toBeInTheDocument());
  },
};

export const LightTheme: Story = { ...ShowsFieldsPeopleAndOutcomes };
export const DarkTheme: Story = { ...ShowsFieldsPeopleAndOutcomes, globals: { theme: "dark" } };

/** Links live in the shared Links panel beside the page. */
export const LinksPanelShowsLinks: Story = {
  beforeEach: () => mockDetailApis(buildEngagement()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getAllByRole("link", { name: "Reports arrive late" }).length).toBeGreaterThan(0));
  },
};

/** A person who may only read sees the record with no control they may not use, and a padlock on a next step. */
export const AReaderSeesNoControls: Story = {
  beforeEach: () => {
    mockDetailApis(buildEngagement(), { researchExtras: true });
    asReader();
  },
  play: async ({ canvasElement }) => {
    await expectReaderPage(canvasElement, { heading: "Quarterly review with the regulator", noun: "Engagement", menuRows: ["Show codes"], absent: [/^Add (?!link|comment)/, /^Remove (?!link)/] });
  },
};

/** A person who may only record findings writes those, and changes nothing else of the Engagement. */
export const AFindingsRecorderWritesFindingsOnly: Story = {
  beforeEach: () => {
    mockDetailApis(buildEngagement(), { researchExtras: true });
    asReader({ rights: ["findings"] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: /finding/i })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Edit" })).toBeNull();
  },
};
