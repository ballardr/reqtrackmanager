import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { rowAlignmentViolations } from "../../testing/rowAlignment";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { buildProfileView } from "./overviewFixtures";
import { ProjectProfilesPanel } from "./ProjectProfilesPanel";
import { SETUP_SECTIONS } from "./setupFileFixtures";
import type { ProjectProfile, ProjectProfiles } from "./types";

const PROJECT_ID = "project-1";
const URL = `/api/v1/projects/${PROJECT_ID}/modules/traceability/profiles`;

const ENFORCED: ProjectProfile = {
  id: "p-1", owner_project_id: null, owner_project_name: null, name: "Safety critical", description: "Every project that ships to customers.", mode: "enforced",
  outcome: "enforced", applies: true, choice: null, can_choose: false,
  required_groups: [{ name: "Safety", defined: false, roles: ["Stakeholder"] }],
};
const DEFAULT: ProjectProfile = {
  id: "p-2", owner_project_id: null, owner_project_name: null, name: "Standard review", description: "Quarterly review of every record.", mode: "default",
  outcome: "default", applies: true, choice: null, can_choose: true, required_groups: [],
};
const OPT_IN: ProjectProfile = {
  id: "p-3", owner_project_id: null, owner_project_name: null, name: "Audit ready", description: "Adds baseline checks.", mode: "opt_in",
  outcome: "available", applies: false, choice: null, can_choose: true, required_groups: [],
};

const PROFILES: ProjectProfiles = { can_manage: true, profiles: [ENFORCED, DEFAULT, OPT_IN] };

const meta: Meta<typeof ProjectProfilesPanel> = {
  title: "Modules/Governance/ProjectProfilesPanel",
  component: ProjectProfilesPanel,
  args: { projectId: PROJECT_ID },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withToast(), withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof ProjectProfilesPanel>;

/** Each profile shows its mode and whether it applies to the project, in the same way in every row. */
export const ListsProfiles: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(PROFILES);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("table", { name: "Governance profiles that reach this project" })).toBeInTheDocument());
    await expect(canvas.getByText("Safety critical")).toBeInTheDocument();
    await expect(within(canvas.getByRole("table", { name: "Governance profiles that reach this project" })).getByText("Applies by default")).toBeInTheDocument();
    await expect(within(canvas.getByRole("table", { name: "Governance profiles that reach this project" })).getByText("Available to opt in")).toBeInTheDocument();
    await expect(canvas.getByRole("switch", { name: "Standard review applies to this project" })).toHaveAttribute("aria-checked", "true");
    await expect(canvas.getByRole("switch", { name: "Audit ready applies to this project" })).toHaveAttribute("aria-checked", "false");
    await expect(canvas.getByRole("switch", { name: "Safety critical applies to this project" })).toHaveAttribute("aria-checked", "true");
    await expect(canvas.getByRole("button", { name: /columns/i })).toBeInTheDocument();
  },
};

const EXEMPT: ProjectProfile = { ...ENFORCED, id: "p-5", name: "Export control", outcome: "exempt", applies: false, required_groups: [] };

/** The switch of an Enforced profile is on, or off for an exempted project, and says why it cannot be changed: by keyboard
 * and by pointer. A Default or Opt-in profile's switch works. */
export const AnEnforcedProfileSaysWhyItCannotBeChanged: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ ...PROFILES, profiles: [ENFORCED, EXEMPT, DEFAULT, OPT_IN] });
    spyOn(api, "put").mockResolvedValue(PROFILES);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const switchOf = (name: string) => canvas.findByRole("switch", { name: `${name} applies to this project` });
    const enforced = await switchOf("Safety critical");
    await expect(enforced).toHaveAttribute("aria-checked", "true");
    await expect(enforced).toHaveAttribute("aria-disabled", "true");
    enforced.focus();
    await waitFor(() => expect(within(document.body).getByRole("tooltip")).toHaveTextContent("This profile is enforced. Only an organisation administrator can exempt a project."));
    enforced.blur();
    await waitFor(() => expect(within(document.body).queryByRole("tooltip")).not.toBeInTheDocument());

    const exempt = await switchOf("Export control");
    await expect(exempt).toHaveAttribute("aria-checked", "false");
    await expect(exempt).toHaveAttribute("aria-disabled", "true");
    await userEvent.hover(exempt);
    await waitFor(() => expect(within(document.body).getByRole("tooltip")).toHaveTextContent("The organisation has exempted this project from this profile."));
    await userEvent.click(exempt);
    await expect(api.put).not.toHaveBeenCalled();

    for (const name of ["Standard review", "Audit ready"]) await expect(await switchOf(name)).not.toHaveAttribute("aria-disabled");
  },
};

/** The column orders the rows by whether the profile applies, Enforced ones included. */
export const SortsByWhetherAProfileApplies: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ ...PROFILES, profiles: [ENFORCED, EXEMPT, DEFAULT, OPT_IN] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Applies to this project" }));
    await waitFor(() => expect(canvas.getAllByRole("switch").map((s) => s.getAttribute("aria-checked"))).toEqual(["false", "false", "true", "true"]));
  },
};

/** The name, the badges, the words and the switch of a row stand on one line. */
export const EachRowIsLevel: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ ...PROFILES, profiles: [ENFORCED, EXEMPT, DEFAULT, OPT_IN] });
  },
  render: (args) => <div style={{ width: 1400 }}><ProjectProfilesPanel {...args} /></div>,
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("table", { name: "Governance profiles that reach this project" });
    await expect(rowAlignmentViolations(canvasElement)).toEqual([]);
  },
};

/** A profile's name opens it as it applies to the project, for any member of a project the profile reaches. */
export const OpensAProfileFromItsName: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/in-project") ? buildProfileView() : PROFILES));
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Safety critical" }));
    const panel = within(await within(document.body).findByRole("dialog", { name: "Regulated delivery" }));
    await expect(await panel.findByText("Approval policy")).toBeInTheDocument();
  },
};

/** A person who manages the project's governance has the setup file in the list actions menu. */
export const OffersTheSetupFile: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/setup-files/sections") ? SETUP_SECTIONS : PROFILES));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: "List actions" }));
    await expect(body.getByRole("menuitem", { name: "Export setup…" })).toBeInTheDocument();
    await userEvent.click(body.getByRole("menuitem", { name: "Import setup…" }));
    await expect(await body.findByRole("dialog", { name: "Import setup" })).toBeInTheDocument();
  },
};

/** Without the right to manage the project's governance the setup file is absent, not unavailable. */
export const HidesTheSetupFileWithoutTheRight: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ ...PROFILES, can_manage: false });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Governance profiles that reach this project" });
    await expect(canvas.queryByRole("button", { name: "List actions" })).toBeNull();
  },
};

const PARENT_OWNED: ProjectProfile = {
  id: "p-4", owner_project_id: "proj-0", owner_project_name: "Harbour programme", name: "Programme review",
  description: "", mode: "enforced", outcome: "enforced", applies: true, choice: null, can_choose: false, required_groups: [],
};

/** A profile a parent project owns is named for the project that defines it; an organisation's profile says Organisation. */
export const NamesWhoDefinesEachProfile: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ ...PROFILES, profiles: [ENFORCED, PARENT_OWNED] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Governance profiles that reach this project" });
    await expect(within(table).getByText("Harbour programme")).toBeInTheDocument();
    await expect(within(table).getByText("Organisation")).toBeInTheDocument();
  },
};

const OPT_IN_WITH_GROUP: ProjectProfile = { ...OPT_IN, required_groups: [{ name: "Assurance team", defined: true, roles: ["Member"] }] };

/** A choice that requires a group shows what it does to access and saves only on confirmation. */
export const ShowsTheAccessChangeBeforeOptingIn: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ ...PROFILES, profiles: [ENFORCED, DEFAULT, OPT_IN_WITH_GROUP] });
    spyOn(api, "post").mockResolvedValue({
      projects: [{
        project_id: PROJECT_ID, project_name: "Harbour crossing", created_groups: ["Assurance team"],
        added: [{ group_name: "Assurance team", role_label: "Member", source_name: "Audit ready" }], removed: [], kept: [],
      }],
    });
    spyOn(api, "put").mockResolvedValue(PROFILES);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await expect(await canvas.findByText("Assurance team (Member)")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("switch", { name: "Audit ready applies to this project" }));
    const dialog = within(await body.findByRole("dialog", { name: "Project access changes" }));
    await expect(dialog.getByText("Assurance team gains Member")).toBeInTheDocument();
    await expect(api.put).not.toHaveBeenCalled();
    await userEvent.click(dialog.getByRole("button", { name: "Apply change" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${URL}/p-3/choice`, { opted_in: true }));
  },
};

/** Turning off a Default profile records an opt-out. */
export const OptsOutOfADefaultProfile: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(PROFILES);
    spyOn(api, "put").mockResolvedValue({
      ...PROFILES,
      profiles: [ENFORCED, { ...DEFAULT, outcome: "opted_out", applies: false, choice: false }, OPT_IN],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("switch", { name: "Standard review applies to this project" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${URL}/p-2/choice`, { opted_in: false }));
    await waitFor(() => expect(canvas.getByRole("switch", { name: "Standard review applies to this project" })).toHaveAttribute("aria-checked", "false"));
    await expect(within(canvas.getByRole("table", { name: "Governance profiles that reach this project" })).getByText("Opted out")).toBeInTheDocument();
    await expect(await within(document.body).findByText("The choice for Standard review is saved.")).toBeInTheDocument();
  },
};

/** Turning on an Opt-in profile records an opt-in. */
export const OptsInToAProfile: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(PROFILES);
    spyOn(api, "put").mockResolvedValue({
      ...PROFILES,
      profiles: [ENFORCED, DEFAULT, { ...OPT_IN, outcome: "opted_in", applies: true, choice: true }],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("switch", { name: "Audit ready applies to this project" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${URL}/p-3/choice`, { opted_in: true }));
    await expect(await within(await canvas.findByRole("table", { name: "Governance profiles that reach this project" })).findByText("Opted in")).toBeInTheDocument();
  },
};

/** A person without the right to manage governance sees the choices but cannot change them. */
export const ReadOnly: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ ...PROFILES, can_manage: false });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("switch", { name: "Standard review applies to this project" })).toHaveAttribute("aria-disabled", "true");
    await expect(canvas.getByRole("switch", { name: "Audit ready applies to this project" })).toHaveAttribute("aria-disabled", "true");
  },
};

/** A refused change shows the server's message and keeps the stored choice. */
export const SaveFailureShowsAnError: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(PROFILES);
    spyOn(api, "put").mockRejectedValue(new Error("This choice is not allowed."));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("switch", { name: "Standard review applies to this project" }));
    await expect(await within(document.body).findByText("This choice is not allowed.")).toBeInTheDocument();
    await expect(canvas.getByRole("switch", { name: "Standard review applies to this project" })).toHaveAttribute("aria-checked", "true");
  },
};

/** No profile reaches the project. */
export const Empty: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ can_manage: true, profiles: [] });
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("No governance profile reaches this project.")).toBeInTheDocument();
  },
};

/** A failed read offers Retry. */
export const LoadFailure: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("down"));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("The governance profiles could not be loaded.")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  },
};

export const DarkTheme: Story = { ...ListsProfiles, globals: { theme: "dark" } };

/** Long names and descriptions keep every column and switch aligned. The first mounted panel reads the short data, the second the long. */
export const LongText: Story = {
  beforeEach: () => {
    let reads = 0;
    spyOn(api, "get").mockImplementation(async () => {
      const long = reads++ > 0;
      return {
        ...PROFILES,
        profiles: PROFILES.profiles.map((p, index) => ({
          ...p, name: index < 2 ? stressText(long, p.name) : p.name, description: stressText(long, p.description, "summary"),
        })),
      };
    });
  },
  render: () => <TextStress render={() => <ProjectProfilesPanel projectId={PROJECT_ID} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table")).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
