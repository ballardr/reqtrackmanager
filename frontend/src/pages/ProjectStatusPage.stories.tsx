import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import { NavLabelValue } from "../context/NavLabelValue";
import {
  buildComponent, buildComponentPhases, buildComponentTrack, buildPhasePlan, buildPhasePlans, buildStage, buildStageWorkflow, buildUser,
  withRouter, withStatefulAuth, withToast,
} from "../testing/storybook-helpers";
import { ProjectStatusPage } from "./ProjectStatusPage";

const STAGE = buildStage({ id: "s1", name: "Design", can_lock: true, can_manage: true });
const SOFTWARE = buildComponent({ id: "c1", name: "Software" });
const PATH = "/projects/project-1/stage-phases";
const ROUTE = "/projects/:projectId/stage-phases";

/** The governance module as the enabled-modules read lists it, with the sub-components that are off. */
const governance = (off: string[] = []) => [
  { module_key: "traceability", name: "Traceability & Governance", frontend_manifest: null, disabled_sub_components: off },
];

const HEALTH = {
  mode: "on_demand", source: "live", computed_at: "2026-11-26T09:00:00Z", stale: false, can_refresh: false,
  categories: [{ key: "requirement", label: "Requirements", artefact_type: "requirement", kind: "completion", total: 8, done: 5, outstanding: 3, percent: 62 }],
  reviews: [],
  checks: { status: "not_enabled", run_by: null, run_at: null, checks: [] },
};

interface Mocked {
  phases?: ReturnType<typeof buildComponentPhases>;
  plans?: ReturnType<typeof buildPhasePlans>;
  stages?: ReturnType<typeof buildStage>[];
  modules?: ReturnType<typeof governance>;
  /** Whether the project uses its stages; null for a person the server refuses (no role in the project). */
  stagesInUse?: boolean | null;
}

function mockReads({
  phases = buildComponentPhases({ mode: "off", own_mode: "off", tracks: [] }), plans = buildPhasePlans(), stages = [STAGE],
  modules = [], stagesInUse = true,
}: Mocked = {}) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/enabled-modules")) return modules;
    if (path.endsWith("/stage-usage")) {
      if (stagesInUse === null) throw new Error("Not a member of this project.");
      return { in_use: stagesInUse };
    }
    if (path.endsWith("/health")) return HEALTH;
    if (path.endsWith("/component-stages")) return phases;
    if (path.endsWith("/phase-plans")) return plans;
    if (path.endsWith("/stages")) return stages;
    if (path.endsWith("/components")) return [SOFTWARE];
    return [buildStageWorkflow()];
  });
}

/** The stages' phases, the component tracks a person may move, and the tabs modules add beside them. */
const meta: Meta<typeof ProjectStatusPage> = {
  title: "Pages/ProjectStatusPage",
  component: ProjectStatusPage,
  decorators: [withToast(), withStatefulAuth(buildUser({ ui_preferences: {} }))],
};
export default meta;

type Story = StoryObj<typeof ProjectStatusPage>;

/** Each story sets its own address, since a router cannot nest inside another. */
const at = (path: string = PATH) => [withRouter(path, ROUTE)];

/** Stages are listed with their phase; with component phases off there is no "By component" section. */
export const ListsStagesWithTheirPhase: Story = {
  decorators: at(),
  beforeEach: () => mockReads(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Design")).toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Status of Design" })).toHaveDisplayValue("Scoping");
    await expect(canvas.queryByRole("heading", { name: "By component" })).not.toBeInTheDocument();
  },
};

/** A person who may change the stages gets a settings link to project administration's stages and phases. */
export const ManagerSeesTheSettingsLink: Story = {
  decorators: at(),
  beforeEach: () => mockReads(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const link = await canvas.findByRole("link", { name: "Stage and status settings" });
    await expect(link).toHaveAttribute("href", "/projects/project-1/admin/stagesPhases");
  },
};

/** Someone who cannot change the stages is not offered a link to a page they cannot use. */
export const MemberDoesNotSeeTheSettingsLink: Story = {
  decorators: at(),
  beforeEach: () => mockReads({ stages: [{ ...STAGE, can_lock: false, can_manage: false }] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Design")).toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: "Stage and status settings" })).not.toBeInTheDocument();
  },
};

/** A track's owner (not a manager) moves their own track from here. */
export const AnOwnerMovesTheirTrack: Story = {
  decorators: at(),
  beforeEach: () => {
    mockReads({ phases: buildComponentPhases({ tracks: [buildComponentTrack({ component_id: "c1", stage_id: "s1", can_move: true })] }) });
    spyOn(api, "post").mockResolvedValue({});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: "Status of Software in Design" }), "Review");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      "/api/v1/projects/project-1/components/c1/stages/s1/transition", { phase_id: "phase-review", cascade_to_requirements: false },
    ));
  },
};

const SCHEDULED = buildPhasePlans({
  plans: [
    buildPhasePlan({ stage_id: "s1", component_id: null, phase_id: "phase-scoping", expected_from: "2020-01-01", expected_to: "2020-02-01" }),
    buildPhasePlan({ stage_id: "s1", component_id: "c1", phase_id: "phase-scoping", expected_from: "2020-01-01", expected_to: "2020-03-01" }),
  ],
});

/** Progress, the expected range and an overdue state show for the stage and for each track. */
export const ShowsProgressDatesAndOverdue: Story = {
  decorators: at(),
  beforeEach: () => mockReads({ phases: buildComponentPhases({ tracks: [buildComponentTrack({ component_id: "c1", stage_id: "s1" })] }), plans: SCHEDULED }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Status by stage" });
    await expect(canvas.getAllByText("Step 1 of 5")).toHaveLength(2);
    await expect(canvas.getAllByText("Overdue")).toHaveLength(2);
  },
};

/** The timeline is one choice of view, remembered per person; the table stays available. */
export const SwitchesToTheTimeline: Story = {
  decorators: at(),
  beforeEach: () => mockReads({ phases: buildComponentPhases({ tracks: [buildComponentTrack({ component_id: "c1", stage_id: "s1" })] }), plans: SCHEDULED }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Status by stage" });
    await userEvent.click(canvas.getByRole("button", { name: "Timeline view" }));
    await waitFor(() => expect(canvas.getAllByRole("list", { name: "Delivery timeline" })).toHaveLength(2));
    await userEvent.click(canvas.getByRole("button", { name: "Table view" }));
    await waitFor(() => expect(canvas.queryByRole("list", { name: "Delivery timeline" })).not.toBeInTheDocument());
  },
};

/** The calendar is the third view: it replaces both tables with one calendar of the stages and the tracks, and the choice is remembered. */
export const SwitchesToTheCalendar: Story = {
  decorators: at(),
  beforeEach: () => mockReads({ phases: buildComponentPhases({ tracks: [buildComponentTrack({ component_id: "c1", stage_id: "s1" })] }), plans: SCHEDULED }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Status by stage" });
    await userEvent.click(canvas.getByRole("button", { name: "Calendar view" }));
    await expect(await canvas.findByRole("group", { name: "Delivery calendar" })).toBeInTheDocument();
    await expect(canvas.getByRole("heading", { name: "Project calendar" })).toBeInTheDocument();
    await expect(canvas.queryByRole("table", { name: "Status by stage" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Table view" }));
    await expect(await canvas.findByRole("table", { name: "Status by stage" })).toBeInTheDocument();
  },
};

/** A manager sets the expected range of a stage's current phase from the page. */
export const AManagerSetsTheStageDates: Story = {
  decorators: at(),
  beforeEach: () => {
    mockReads({ plans: SCHEDULED });
    spyOn(api, "put").mockResolvedValue({});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Set expected dates for Design" }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    // The dialog holds every status of the stage's workflow; only the changed ones are sent.
    await expect(dialog.getByLabelText("Expected end of Scoping")).toHaveValue("2020-02-01");
    await userEvent.type(dialog.getByLabelText("Expected start of Review"), "2020-02-02");
    await userEvent.type(dialog.getByLabelText("Expected end of Review"), "2020-03-01");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(
      "/api/v1/projects/project-1/stages/s1/phase-plans",
      { component_id: null, ranges: [{ phase_id: "phase-review", expected_from: "2020-02-02", expected_to: "2020-03-01" }] },
    ));
  },
};

/** Without the manager role a stage's status is text, and it cannot be moved or scheduled from the page. */
export const AMemberCannotScheduleAStage: Story = {
  decorators: at(),
  beforeEach: () => mockReads({ plans: SCHEDULED, stages: [buildStage({ id: "s1", name: "Design", can_lock: false })] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Design")).toBeInTheDocument();
    await expect(canvas.queryByRole("combobox", { name: "Status of Design" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /Set expected dates/ })).not.toBeInTheDocument();
  },
};

/** With no module adding a tab the page is the stages alone, with no tab strip. */
export const NoModuleTabs: Story = {
  decorators: at(),
  beforeEach: () => mockReads({ stagesInUse: false }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { level: 1, name: "Project status" })).toBeInTheDocument();
    await expect(await canvas.findByText("Design")).toBeInTheDocument();
    await expect(canvas.queryByRole("tablist")).not.toBeInTheDocument();
  },
};

/** A project that uses its stages and has Governance health opens on Stages; health is read only when its tab is chosen. */
export const StagesUsedWithGovernanceHealth: Story = {
  decorators: at(),
  beforeEach: () => mockReads({ modules: governance() }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "Stages", selected: true })).toBeInTheDocument();
    await expect(await canvas.findByText("Design")).toBeInTheDocument();
    await expect(api.get).not.toHaveBeenCalledWith("/api/v1/projects/project-1/modules/traceability/health");
    await userEvent.click(canvas.getByRole("tab", { name: "Governance health" }));
    await expect(await canvas.findByRole("table", { name: "Progress by record category" })).toBeInTheDocument();
    await expect(canvas.queryByText("Design")).not.toBeInTheDocument();
  },
};

/** A project that has not used its stages opens on Governance health, and keeps the Stages tab. */
export const StagesUnusedWithGovernanceHealth: Story = {
  decorators: at(),
  beforeEach: () => mockReads({ modules: governance(), stagesInUse: false }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "Governance health", selected: true })).toBeInTheDocument();
    await expect(await canvas.findByRole("table", { name: "Progress by record category" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("tab", { name: "Stages" }));
    await expect(await canvas.findByText("Design")).toBeInTheDocument();
    await expect(canvas.getByRole("tab", { name: "Stages", selected: true })).toBeInTheDocument();
  },
};

/** The tab named in the address is the one shown. */
export const AddressNamesTheTab: Story = {
  decorators: at(`${PATH}?view=governance-health`),
  beforeEach: () => mockReads({ modules: governance() }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "Governance health", selected: true })).toBeInTheDocument();
    await expect(await canvas.findByText("62% (5 of 8)")).toBeInTheDocument();
  },
};

/** With the Governance health part off, an address naming its tab shows the stages and no tab strip. */
export const GovernanceHealthOff: Story = {
  decorators: at(`${PATH}?view=governance-health`),
  beforeEach: () => mockReads({ modules: governance(["governance_health"]) }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Design")).toBeInTheDocument();
    await expect(canvas.queryByRole("tablist")).not.toBeInTheDocument();
  },
};

/** A person with no role in the project is offered no module tab. */
export const NoRoleInTheProjectOffersNoModuleTab: Story = {
  decorators: at(),
  beforeEach: () => mockReads({ modules: governance(), stagesInUse: null }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Design")).toBeInTheDocument();
    await expect(canvas.queryByRole("tab", { name: "Governance health" })).not.toBeInTheDocument();
    await expect(api.get).not.toHaveBeenCalledWith("/api/v1/projects/project-1/modules/traceability/health");
  },
};

/** The title follows the name given to the page's navigation entry. */
export const RenamedPage: Story = {
  decorators: [
    (Story) => (
      <NavLabelValue.Provider value={{ [PATH]: "Delivery" }}>
        <Story />
      </NavLabelValue.Provider>
    ),
    ...at(),
  ],
  beforeEach: () => mockReads(),
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("heading", { level: 1, name: "Delivery" })).toBeInTheDocument();
  },
};

export const DarkTheme: Story = { ...StagesUsedWithGovernanceHealth, globals: { theme: "dark" } };
