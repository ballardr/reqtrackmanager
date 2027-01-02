import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildComment, buildPin } from "../../testing/recordCommentsFake";
import { currentLifecycleStep } from "../../testing/lifecycleTrack";
import { expectTooltip } from "../../testing/tooltips";
import { recordActionNames } from "../../testing/recordActions";
import { buildUser, withAuth, withRouter, withToast } from "../../testing/storybook-helpers";
import { buildConnection, buildDiagram, buildDiagramView, buildElement, buildRecordDiagram, mockArchitectureReads, PROJECT_ID } from "./architectureFixtures";
import { ElementDetailPage } from "./ElementDetailPage";
import { asReader } from "../../testing/recordAccessFixtures";
import { expectReaderPage } from "../../testing/readerView";

const PARENT = buildElement({ id: "el-0", unique_code: "ELM-000", name: "Platform", ports: [] });
const ELEMENT = buildElement({ parent_id: "el-0", version: 3, display_note: "Public entry point." });
const CHILD = buildElement({ id: "el-2", unique_code: "ELM-002", name: "Rate limiter", parent_id: "el-1", ports: [] });

const meta: Meta<typeof ElementDetailPage> = {
  title: "Modules/Architecture/ElementDetailPage",
  component: ElementDetailPage,
  decorators: [
    withAuth(buildUser({ id: "user-1" })),
    (Story, context) =>
      withRouter(
        `/projects/${PROJECT_ID}/modules/architecture/elements/${context.parameters.elementId ?? "el-1"}`,
        "/projects/:projectId/modules/architecture/elements/:elementId",
      )(Story, context),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ElementDetailPage>;

export const ShowsPortsChildrenConnectionsAndSharing: Story = {
  beforeEach: () => {
    const get = mockArchitectureReads({ elements: [PARENT, ELEMENT, CHILD], element: ELEMENT, connections: [buildConnection()] });
    return () => get.mockRestore();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: /Gateway/ })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Platform" })).toHaveAttribute("href", `/projects/${PROJECT_ID}/modules/architecture/elements/el-0`);
    await expect(canvas.getByLabelText("Port name", { selector: "input:not([placeholder])" })).toHaveValue("HTTPS API");
    await expect(await canvas.findByRole("link", { name: /ELM-002 Rate limiter/ })).toBeInTheDocument();
    const connections = within(canvas.getByRole("list", { name: "Connections of this element" }));
    await expect(connections.getByRole("link", { name: "CON-001" })).toHaveAttribute("href", `/projects/${PROJECT_ID}/modules/architecture/connections/con-1`);
    await expect(connections.getByText("Client traffic")).toBeInTheDocument();
    await expect(await canvas.findByText("Shared infrastructure · 1 grant")).toBeInTheDocument();
    await expect(currentLifecycleStep(canvasElement)).toBe("Active");
    // The display note (drawn in the box) is shown apart from the description.
    await expect(canvas.getByText("Public entry point.")).toBeInTheDocument();
    await expect(canvas.getByText("Terminates client traffic.")).toBeInTheDocument();
  },
};

/** An element another owner shares is read-only: no Edit, no status menu, no port controls, no Add child. */
/** The Diagrams card is the second card, directly under the details, so another view of the element is the first thing to reach. */
export const DiagramsCardFollowsTheDetailsCard: Story = {
  beforeEach: () => {
    const get = mockArchitectureReads({ elements: [PARENT, ELEMENT, CHILD], element: ELEMENT, recordDiagrams: [buildRecordDiagram()] });
    return () => get.mockRestore();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: /DGM-001 Main system/ });
    const cards = Array.from(canvasElement.querySelectorAll("section.card")).map((c) => c.getAttribute("aria-label"));
    await expect(cards.slice(0, 3)).toEqual(["Details", "Diagrams", "Ports"]);
    await expect(canvas.getByRole("button", { name: "New state machine diagram" })).toBeInTheDocument();
  },
};

/** The Diagrams card's menu adds the element to another block diagram without opening its editor, then reads its list again. */
export const AddsTheElementToADiagramFromItsDiagramsCard: Story = {
  beforeEach: () => {
    const get = mockArchitectureReads({
      elements: [PARENT, ELEMENT, CHILD], element: ELEMENT, recordDiagrams: [buildRecordDiagram()],
      diagrams: [buildDiagram({ id: "dgm-1" }), buildDiagram({ id: "dgm-2", unique_code: "DGM-002", name: "Network view" })],
      diagramViews: { "dgm-2": buildDiagramView({ diagram: buildDiagram({ id: "dgm-2", unique_code: "DGM-002", name: "Network view", version: 7 }) }) },
    });
    const post = spyOn(api, "post").mockResolvedValue(buildDiagram({ id: "dgm-2", version: 8 }));
    return () => { get.mockRestore(); post.mockRestore(); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: /DGM-001 Main system/ });
    const reads = () => (api.get as unknown as { mock: { calls: string[][] } }).mock.calls.filter(([path]) => path.endsWith("/elements/el-1/diagrams")).length;
    const before = reads();
    await userEvent.click(canvas.getByRole("button", { name: "Gateway diagram actions" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Add to a diagram" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Add Gateway to a diagram" }));
    const select = dialog.getByRole("combobox", { name: "Diagram" });
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(2));
    await userEvent.selectOptions(select, "dgm-2");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/architecture/diagrams/dgm-2/placements`, expect.objectContaining({ version: 7, element_id: "el-1" }),
    ));
    await waitFor(() => expect(reads()).toBeGreaterThan(before));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  },
};

export const SharedElementIsReadOnly: Story = {
  parameters: { elementId: "el-9" },
  beforeEach: () => {
    const shared = buildElement({ id: "el-9", project_id: "project-2", shared: true, unique_code: "ELM-009", name: "Identity provider", ports: [] });
    const get = mockArchitectureReads({ elements: [PARENT], shared: [shared], element: shared, connections: [] });
    return () => get.mockRestore();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: /Identity provider/ })).toBeInTheDocument();
    await expect(canvas.getByText("Shared")).toBeInTheDocument();
    await expect(currentLifecycleStep(canvasElement)).toBe("Active");
    await expect(canvas.queryByRole("button", { name: /^Next step/ })).not.toBeInTheDocument();
    await expect(await recordActionNames(canvas, "Element")).not.toContain("Withdraw");
    await expect(canvas.queryByRole("button", { name: "Add child" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Add port" })).not.toBeInTheDocument();
    await expect(canvas.getByText(/only its owner changes it/)).toBeInTheDocument();
  },
};

/** The track promotes to the next main-path step and the actions menu offers the other moves the server returned. */
export const ChangeStateOffersTheServersMoves: Story = {
  beforeEach: () => {
    const draft = buildElement({ status: "draft", version: 3 });
    const get = mockArchitectureReads({ elements: [PARENT, draft], element: draft, connections: [] });
    return () => get.mockRestore();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Next step: Under review" })).toBeInTheDocument();
    await expect((await recordActionNames(canvas, "Element")).slice(0, 4)).toEqual(["Promote to Under review", "Copy", "Activate directly", "Reject"]);
  },
};

/** The next step's Promote button moves the record, sending the version the page was based on. */
export const PromoteMovesToTheNextStep: Story = {
  beforeEach: () => {
    const draft = buildElement({ status: "draft", version: 3 });
    const get = mockArchitectureReads({ elements: [PARENT, draft], element: draft, connections: [] });
    const post = spyOn(api, "post").mockResolvedValue({ ...draft, status: "under_review", version: 4 } as never);
    return () => { get.mockRestore(); post.mockRestore(); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Next step: Under review" }));
    await userEvent.click(within(document.body).getByRole("button", { name: "Promote to Under review" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/architecture/elements/el-1/status`, { version: 3, status: "under_review" },
    ));
    await waitFor(() => expect(currentLifecycleStep(canvasElement)).toBe("Under review"));
  },
};

/** Each step's tooltip says what the state means. */
export const TrackStepsDescribeEveryState: Story = {
  beforeEach: () => {
    const get = mockArchitectureReads({ elements: [PARENT, ELEMENT], element: ELEMENT, connections: [] });
    return () => get.mockRestore();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expectTooltip(await canvas.findByText("Under review", { selector: ".lifecycle-step__label *" }), "Put forward for consideration");
  },
};

/** Edit sends only the fields that changed, with the version. */
export const EditSendsOnlyTheChangedFields: Story = {
  beforeEach: () => {
    const get = mockArchitectureReads({ elements: [PARENT, ELEMENT], element: ELEMENT, connections: [] });
    const put = spyOn(api, "put").mockResolvedValue({ ...ELEMENT, name: "Edge gateway", version: 4 } as never);
    return () => { get.mockRestore(); put.mockRestore(); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Edit/ }));
    const dialog = within(within(document.body).getByRole("dialog"));
    const name = dialog.getByLabelText("Name");
    await userEvent.clear(name);
    await userEvent.type(name, "Edge gateway");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/architecture/elements/el-1`, { version: 3, name: "Edge gateway" },
    ));
  },
};

export const MissingElementShowsNotFound: Story = {
  parameters: { elementId: "missing" },
  beforeEach: () => {
    const get = spyOn(api, "get").mockRejectedValue(new Error("Element not found."));
    return () => get.mockRestore();
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/Element not found|could not be found/)).toBeInTheDocument();
  },
};


/** The element's own comments are listed, and the threads pinned to it on diagrams link to those diagrams with the thread open. */
export const ShowsItsCommentsAndTheThreadsPinnedToItOnDiagrams: Story = {
  beforeEach: () => {
    const get = mockArchitectureReads({
      elements: [PARENT, ELEMENT, CHILD], element: ELEMENT, connections: [],
      comments: { comments: [buildComment({ id: "c-1", body: "Check the TLS settings." })] },
      anchoredComments: [{
        record_type: "architecture_diagram", record_id: "dgm-1", record_label: "DGM-001 Platform overview",
        pin: buildPin({ id: "p-9", anchor_kind: "node", anchor_key: "el-1", comment_count: 1, resolved: true }),
        comments: [buildComment({ id: "c-9", pin_id: "p-9", body: "Move this behind the proxy." })],
      }],
    });
    return () => get.mockRestore();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Check the TLS settings.")).toBeInTheDocument();
    const link = await canvas.findByRole("link", { name: "Open DGM-001 Platform overview" });
    await expect(link).toHaveAttribute("href", `/projects/${PROJECT_ID}/modules/architecture/diagrams/dgm-1?pin=p-9`);
    await expect(canvas.getByText("Move this behind the proxy.")).toBeInTheDocument();
    await expect(canvas.getByText("Resolved")).toBeInTheDocument();
  },
};

/** An element's description is Markdown, while its display note (text drawn in the box) stays plain. */
export const DescriptionIsFormattedAndTheDisplayNoteIsPlain: Story = {
  beforeEach: () => {
    const marked = buildElement({
      parent_id: "el-0", version: 3, description: "Handles **all** inbound traffic:\n\n- auth\n- routing", display_note: "Use **as is**",
    });
    const get = mockArchitectureReads({ elements: [PARENT, marked], element: marked, connections: [] });
    return () => get.mockRestore();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: /Gateway/ })).toBeInTheDocument();
    await expect(canvasElement.querySelector(".markdown-view strong")).toHaveTextContent("all");
    await expect(canvasElement.querySelectorAll(".markdown-view li")).toHaveLength(2);
    await expect(canvas.getByText("Use **as is**")).toBeInTheDocument();
  },
};

/** A person who may only read sees the record with no control they may not use, and a padlock on a next step. */
export const AReaderSeesNoControls: Story = {
  beforeEach: () => {
    mockArchitectureReads({ elements: [PARENT, ELEMENT, CHILD], element: { ...ELEMENT, status: "draft", allowed_status_moves: ["under_review"] }, connections: [buildConnection()] });
    asReader();
  },
  play: async ({ canvasElement }) => {
    await expectReaderPage(canvasElement, { heading: /Gateway/, noun: "Element", padlockTo: "Under review", absent: ["Add child", "New connection", "New state machine diagram", /^Remove/] });
  },
};
