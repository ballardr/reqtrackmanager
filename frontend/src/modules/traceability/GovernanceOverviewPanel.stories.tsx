import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { GovernanceOverviewPanel } from "./GovernanceOverviewPanel";
import { buildOverview, buildProfileView, HIDDEN_CHANGERS, OVERVIEW_PROJECT_ID, OVERVIEW_URL, PROFILE_URL } from "./overviewFixtures";
import { mockGets } from "./policyFixtures";

const meta: Meta<typeof GovernanceOverviewPanel> = {
  title: "Modules/Governance/GovernanceOverviewPanel",
  component: GovernanceOverviewPanel,
  args: { projectId: OVERVIEW_PROJECT_ID },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/")],
  beforeEach: () => mockGets({ [OVERVIEW_URL]: buildOverview(), [PROFILE_URL("profile-1")]: buildProfileView() }),
};
export default meta;

type Story = StoryObj<typeof GovernanceOverviewPanel>;

/** Every setting is one row with what is set, where it comes from, its lock and who can change it. */
export const ListsEverySettingWithSourceLockAndChangers: Story = {
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Governance settings of this project" }));
    const approval = table.getByRole("link", { name: "Approval policy" }).closest("tr")!;
    await expect(within(approval).getByText("Enforced by Regulated delivery")).toBeInTheDocument();
    await expect(within(approval).getByText("Regulated delivery")).toBeInTheDocument();
    await expect(within(approval).getByText("This project")).toBeInTheDocument();
    await expect(within(approval).getByText("Ana Ruiz, Ben Hale and 3 others")).toBeInTheDocument();
    await expect(within(approval).getByText("Enforced part: Cara Doyle")).toBeInTheDocument();
    const rules = table.getByRole("link", { name: "Traceability rules" }).closest("tr")!;
    await expect(within(rules).getByText("Parent project: Programme Atlas")).toBeInTheDocument();
    await expect(within(rules).getByText("Not locked")).toBeInTheDocument();
    await expect(table.getAllByRole("row")).toHaveLength(13);
  },
};

/** A member who may not see member roles reads the right each setting needs and whom to ask, or that they hold it, and no name. */
export const HidesTheNamesFromAMemberWhoMayNotSeeRoles: Story = {
  beforeEach: () => {
    const overview = buildOverview();
    mockGets({
      [OVERVIEW_URL]: {
        ...overview,
        rows: overview.rows.map((row) => ({ ...row, can_change: row.key === "traceability-rules", changers: { ...HIDDEN_CHANGERS, right: row.changers.right } })),
        organisation_changers: { ...HIDDEN_CHANGERS, right: "Manage organisation governance" },
      },
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const approval = (await canvas.findByRole("link", { name: "Approval policy" })).closest("tr")!;
    await expect(within(approval).getByText("Requires Manage project governance. Ask a project manager.")).toBeInTheDocument();
    await expect(within(approval).getByText("Enforced part: Requires Manage organisation governance. Ask a project manager.")).toBeInTheDocument();
    const rules = canvas.getByRole("link", { name: "Traceability rules" }).closest("tr")!;
    await expect(within(rules).getByText(/^You hold /)).toBeInTheDocument();
    await expect(canvas.queryByText(/Ana Ruiz|Cara Doyle/)).not.toBeInTheDocument();
  },
};

/** Each row opens its setting; a setting that is not a section of the Governance group opens its own page. */
export const EachRowOpensItsSetting: Story = {
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Governance settings of this project" }));
    await expect(table.getByRole("link", { name: "Approval policy" })).toHaveAttribute("href", `/projects/${OVERVIEW_PROJECT_ID}/admin/governance/governance-approval`);
    await expect(table.getByRole("link", { name: "Lifecycles" })).toHaveAttribute("href", `/projects/${OVERVIEW_PROJECT_ID}/admin/lifecycles`);
    await expect(table.getByRole("link", { name: "End reasons" })).toHaveAttribute("href", `/projects/${OVERVIEW_PROJECT_ID}/admin/fieldsActions`);
    await expect(table.getByRole("link", { name: "Traceability matrices" })).toHaveAttribute(
      "href", `/projects/${OVERVIEW_PROJECT_ID}/modules/traceability/overview?view=matrices`,
    );
  },
};

/** A profile named as a source opens that profile as it applies to the project. */
export const AProfileNameOpensTheProfile: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const approval = (await canvas.findByRole("link", { name: "Approval policy" })).closest("tr")!;
    await userEvent.click(within(approval).getByRole("button", { name: "Open profile Regulated delivery" }));
    const panel = within(await within(document.body).findByRole("dialog", { name: "Regulated delivery" }));
    await expect(await panel.findByText("Every project that ships to a regulated customer.")).toBeInTheDocument();
    await expect(panel.getByText("Cara Doyle")).toBeInTheDocument();
  },
};

/** The project settings a profile locks are listed, each opening the requirements that lock it. */
export const ListsTheLockedProjectSettings: Story = {
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Project settings locked by a profile" }));
    await expect(table.getByText("Workflow content rule")).toBeInTheDocument();
    await expect(table.getByText("Approved workflows only")).toBeInTheDocument();
  },
};

/** With nothing locked the locked-settings list is absent and no row carries a padlock. */
export const NothingLocked: Story = {
  beforeEach: () => {
    const open = buildOverview();
    mockGets({ [OVERVIEW_URL]: { ...open, rows: open.rows.map((r) => ({ ...r, locked_by: [] })), locked_settings: [], organisation_changers: null } });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Governance settings of this project" });
    await expect(canvas.queryByRole("table", { name: "Project settings locked by a profile" })).not.toBeInTheDocument();
    await expect(canvas.queryByText(/Enforced by/)).not.toBeInTheDocument();
  },
};

export const LoadFailure: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("down"));
  },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByRole("button", { name: /retry|try again/i })).toBeInTheDocument());
  },
};

export const LongText: Story = {
  beforeEach: () => {
    let calls = 0;
    mockGets({
      [OVERVIEW_URL]: () => {
        const data = buildOverview();
        if (calls++ % 2 === 1) {
          data.rows[0].summary = STRESS_TEXT.name;
          data.rows[2].sources[0].name = STRESS_TEXT.word;
          data.rows[2].locked_by = [STRESS_TEXT.word];
          data.rows[2].changers.names = [STRESS_TEXT.name, STRESS_TEXT.word];
          data.rows[3].summary = STRESS_TEXT.name;
          data.locked_settings[0].name = STRESS_TEXT.name;
          data.locked_settings[0].required = STRESS_TEXT.word;
        }
        return data;
      },
    });
  },
  render: (args) => <TextStress render={() => <GovernanceOverviewPanel {...args} />} width={900} />,
  play: async ({ canvasElement }) => {
    await within(canvasElement).findAllByRole("table", { name: "Governance settings of this project" });
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = {
  beforeEach: () => mockGets({ [OVERVIEW_URL]: buildOverview(), [PROFILE_URL("profile-1")]: buildProfileView() }),
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Governance settings of this project" }));
    await expect(table.getAllByRole("row")).toHaveLength(13);
  },
  globals: { theme: "dark" },
};

/** A person who may change the rules starts a rule from the overview. */
export const OffersToAddARule: Story = {
  play: async ({ canvasElement }) => {
    const link = await within(canvasElement).findByRole("link", { name: "Add a rule for a record type" });
    await expect(link.getAttribute("href")).toContain("/admin/governance/traceability-rules?add=rule");
  },
};
