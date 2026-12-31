import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within, type Mock } from "storybook/test";

import type { ArtefactLinkFinderParams } from "../api/artefactLinks";
import { notifyRecordRelationsChanged } from "../api/recordChanges";
import { ProjectContext } from "../context/ProjectContextValue";
import {
  buildBrowseStep, buildCandidate, buildGraph, buildGraphNode, buildLinksApi, buildOption, buildRelatedProject,
  LINKS_ARTEFACT_ID, LINKS_PROJECT_ID, openAddLinkDialog,
} from "../testing/artefactLinksFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { orphanedControlViolations } from "../testing/orphanedControls";
import { ArtefactLinksPanel } from "./ArtefactLinksPanel";

const DECISION = buildGraphNode();
const PAIN = buildGraphNode({
  type: "pain_point", id: "pp-1", type_label: "Pain Point", label: "Reports arrive late", status: "accepted",
});
const CHILD_REQ = buildGraphNode({
  type: "requirement", id: "req-2", type_label: "Requirement", label: "REQ-007 Handle disconnect", status: "approved",
  project_id: "project-child", project_name: "Software module",
});

/**
 * The Links panel every artefact detail page shows beside its content. All calls go through an injected fake API.
 */
const meta: Meta<typeof ArtefactLinksPanel> = {
  title: "Components/ArtefactLinksPanel",
  component: ArtefactLinksPanel,
  decorators: [withToast(), withRouter("/"), withStatefulAuth(buildUser())],
  // The labels are hidden by default in the product; most stories read them, so they start shown.
  args: { projectId: LINKS_PROJECT_ID, artefactType: "requirement", artefactId: LINKS_ARTEFACT_ID, showRelationships: true },
};
export default meta;

type Story = StoryObj<typeof ArtefactLinksPanel>;

export const GroupsLinksByRecordType: Story = {
  args: {
    api: buildLinksApi({
      graph: fn(async () =>
        buildGraph([
          [DECISION],
          [PAIN, { phrase: "Is motivated by", flow: "upstream" }],
          [CHILD_REQ, { phrase: "Is refined by", cross_project: true }],
        ], { hidden_count: 2, unavailable_count: 1 })),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
    // Type headings, phrases and label-mapped statuses (never the raw `in_review`-style value).
    await expect(canvas.getByRole("heading", { name: "Decision" })).toBeInTheDocument();
    await expect(canvas.getByRole("heading", { name: "Pain Point" })).toBeInTheDocument();
    await expect(canvas.getByText("Is implemented by")).toBeInTheDocument();
    await expect(canvas.getByText("Draft")).toBeInTheDocument();
    await expect(canvas.getByText("Accepted")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "REQ-007 Handle disconnect" })).toHaveAttribute(
      "href", "/projects/project-child/requirements/req-2",
    );
    // A record in another project carries a badge that links to that project.
    await expect(canvas.getByRole("link", { name: "In Software module" })).toHaveAttribute("href", "/projects/project-child");
    await expect(canvas.getByText(/2 linked records are not shown/)).toBeInTheDocument();
    await expect(canvas.getByText(/1 linked record cannot be displayed/)).toBeInTheDocument();
  },
};

/** A link made elsewhere on the page (a withdrawal that names a successor) appears without a reload of the page. */
export const ReadsAgainWhenRecordRelationsChange: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph()) }) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No links yet.")).toBeInTheDocument());
    (args.api?.graph as Mock).mockImplementation(async () => buildGraph([[DECISION, { phrase: "Is superseded by" }]]));
    notifyRecordRelationsChanged();
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
  },
};

/** Each type group collapses to its heading and count; a page can start chosen types collapsed, and the viewer's toggle wins. */
export const GroupsCollapseAndAPageCanStartSomeCollapsed: Story = {
  args: {
    collapsedTypes: ["pain_point"],
    api: buildLinksApi({
      graph: fn(async () => buildGraph([[DECISION], [PAIN, { phrase: "Is motivated by" }]])),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
    const pain = canvas.getByRole("button", { name: "Pain Point" });
    await expect(pain).toHaveAttribute("aria-expanded", "false");
    await expect(canvas.queryByRole("link", { name: "Reports arrive late" })).not.toBeInTheDocument();
    // A collapsed group still says how many links it holds; an open group with one link needs no count.
    await expect(canvas.getAllByLabelText("1 link")).toHaveLength(1);
    await userEvent.click(pain);
    await expect(pain).toHaveAttribute("aria-expanded", "true");
    await expect(canvas.getByRole("link", { name: "Reports arrive late" })).toBeInTheDocument();
    const decision = canvas.getByRole("button", { name: "Decision" });
    await userEvent.click(decision);
    await expect(canvas.queryByRole("link", { name: "DEC-001 Use Postgres" })).not.toBeInTheDocument();
  },
};

/** The header's buttons keep one order in both layouts: Add link, Trace, then View options at the end. */
export const HeaderButtonsKeepOneOrderInBothLayouts: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION]])) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
    const order = () =>
      [...canvasElement.querySelectorAll(".artefact-links__buttons button")].map((b) => (b.getAttribute("aria-label") ?? b.textContent ?? "").trim());
    await waitFor(() => expect(order()).toEqual(["Add link", "Trace", "View options"]));
    await userEvent.click(canvas.getByRole("button", { name: "View options" }));
    await userEvent.click(within(within(document.body).getByRole("dialog", { name: "View options" })).getByRole("checkbox", { name: "Compact view" }));
    await expect(order()).toEqual(["Add link", "Trace", "View options"]);
  },
};

/** Relationship labels are off by default (each row's hover text names it); "View options" turns them and the compact layout on or off. */
export const ViewOptionsToggleRelationshipsAndCompact: Story = {
  args: {
    showRelationships: false,
    api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION], [PAIN, { phrase: "Is motivated by" }]])) }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
    // No relationship text; it is on the row's hover text instead.
    await expect(canvas.queryByText("Is implemented by")).not.toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" }).closest("li")).toHaveAttribute("title", "Is implemented by");
    await expect(canvasElement.querySelector(".card")).not.toBeNull();
    await userEvent.click(canvas.getByRole("button", { name: "View options" }));
    const options = within(within(document.body).getByRole("dialog", { name: "View options" }));
    await userEvent.click(options.getByRole("checkbox", { name: /Show relationships/ }));
    await expect(canvas.getByText("Is implemented by")).toBeInTheDocument();
    await userEvent.click(options.getByRole("checkbox", { name: "Compact view" }));
    await expect(canvasElement.querySelector(".card")).toBeNull();
    // The popover stays open while the layout flips, so it can be used again straight away.
    await expect(options.getByRole("checkbox", { name: "Compact view" })).toBeChecked();
    await userEvent.click(options.getByRole("checkbox", { name: /Show relationships/ }));
    await expect(canvas.queryByText("Is implemented by")).not.toBeInTheDocument();
  },
};

const PEOPLE = ["Dana Whitfield", "Pat Okafor", "Lee Harbour"].map((name, i) =>
  buildGraphNode({ type: "stakeholder", id: `st-${i}`, type_label: "Stakeholder", label: name, status: i === 0 ? "active" : null }),
);

/** Several links of one kind read as one relationship label with a count over a list of rows; no pill is repeated on each row. */
export const SeveralLinksOfOneKindShareOneLabelWithACount: Story = {
  args: {
    api: buildLinksApi({
      graph: fn(async () => buildGraph([
        ...PEOPLE.map((p): [typeof p, { phrase: string }] => [p, { phrase: "Has participant" }]),
        [buildGraphNode({ type: "research_finding", id: "f-1", type_label: "Research finding", label: "FND-003 Skips the checklist", status: null }), { phrase: "Has finding" }],
      ])),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "Dana Whitfield" })).toBeInTheDocument());
    // The group and the relationship both say how many.
    await expect(canvas.getAllByLabelText("3 links")).toHaveLength(2);
    await expect(canvas.getAllByText("Has participant")).toHaveLength(1);
    await expect(canvasElement.querySelectorAll(".badge")).toHaveLength(0);
    // A code is a small suffix after the title; the link keeps the full name for assistive technology.
    const finding = canvas.getByRole("link", { name: "FND-003 Skips the checklist" });
    await expect(finding).toHaveTextContent("Skips the checklist");
    await expect(canvas.getByText("FND-003")).toHaveClass("artefact-links__code");
    // A group or relationship with a single link shows no count at all.
    await expect(canvas.queryByLabelText("1 link")).not.toBeInTheDocument();
  },
};

const ENGAGEMENT = buildGraphNode({
  type: "engagement", id: "eng-1", type_label: "Engagement", label: "Launch-site focus group", status: null,
});

/** Compact (inside another record's card): no card chrome, icon buttons beside a small title, and the engagement hidden from the list. */
export const CompactSitsInsideACardWithIconButtonsAndHidesTypes: Story = {
  args: {
    compact: true,
    hideLinkedTypes: ["engagement"],
    api: buildLinksApi({
      graph: fn(async () => buildGraph([[ENGAGEMENT, { phrase: "Is a finding of" }], [PAIN, { phrase: "Raised" }]])),
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "Reports arrive late" })).toBeInTheDocument());
    // The engagement is hidden from the list; it is still in the graph the trace walks.
    await expect(canvas.queryByRole("link", { name: "Launch-site focus group" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("heading", { name: "Engagement" })).not.toBeInTheDocument();
    // No card, no text buttons: the title has a (+) and a trace icon next to it, both named.
    await expect(canvasElement.querySelector(".card")).toBeNull();
    await expect(canvas.getByRole("button", { name: "Trace" })).toBeInTheDocument();
    await openAddLinkDialog(canvas);
    await waitFor(() => expect(within(document.body).getByRole("dialog", { name: "Add a link" })).toBeInTheDocument());
    await expect(args.api!.options).toHaveBeenCalled();
  },
};

/** Enough links to run past the window's height; each is a decision numbered from DEC-100. */
const MANY_LINKS = Array.from({ length: 60 }, (_, index) => [
  buildGraphNode({ id: `dec-${index}`, label: `DEC-${100 + index} Decision number ${index}` }),
] as [ReturnType<typeof buildGraphNode>]);

/** A panel taller than the window offers a search box, which narrows the links and says when none match. */
export const OffersASearchWhenTheLinksRunPastTheWindow: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph(MANY_LINKS)) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const search = await canvas.findByRole("textbox", { name: "Search links" });
    await expect(canvas.getAllByRole("listitem")).toHaveLength(60);
    await userEvent.type(search, "number 42");
    await waitFor(() => expect(canvas.getAllByRole("listitem")).toHaveLength(1));
    await expect(canvas.getByRole("link", { name: "DEC-142 Decision number 42" })).toBeInTheDocument();
    // The box stays while a search is typed, even though the list is now short.
    await expect(canvas.getByRole("textbox", { name: "Search links" })).toBeInTheDocument();
    await userEvent.clear(search);
    await userEvent.type(search, "nothing like this");
    await expect(await canvas.findByText("No links match the search.")).toBeInTheDocument();
    await userEvent.clear(search);
    await waitFor(() => expect(canvas.getAllByRole("listitem")).toHaveLength(60));
  },
};

/** A short list shows no search box. */
export const ShowsNoSearchForAShortList: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION], [PAIN]])) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: "DEC-001 Use Postgres" });
    await expect(canvas.queryByRole("textbox", { name: "Search links" })).not.toBeInTheDocument();
  },
};

export const Empty: Story = {
  args: { api: buildLinksApi() },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByText("No links yet.")).toBeInTheDocument());
  },
};

export const ShowsWhereACarriedOverLinkWasCopiedFrom: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION, { note: "Copied from SW-PERF-001" }]])) }) },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByText("Copied from SW-PERF-001")).toBeInTheDocument());
  },
};

/** A dedicated link says what its module records about it, beside the record, and has no Remove control. */
export const ShowsWhatTheKeepingModuleSaysAboutADedicatedLink: Story = {
  decorators: [(Story) => <div style={{ width: 340 }}><Story /></div>],
  args: {
    api: buildLinksApi({
      graph: fn(async () => buildGraph([
        [DECISION, { phrase: "Involves", dedicated: true, detail: "Lanes: Pilot, Supercalifragilisticexpialidocious_Supercalifragilisticexpial" }],
      ])),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const detail = await canvas.findByText(/^Lanes: Pilot/);
    await expect(detail.scrollWidth).toBeLessThanOrEqual(detail.clientWidth + 1);
    await expect(canvas.queryByRole("button", { name: /^Remove link:/ })).not.toBeInTheDocument();
  },
};

export const ConfirmsACarriedOverLinkFromTheRowMenu: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION, { note: "Copied from SW-PERF-001" }]])) }) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Actions for link:/ }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Confirm link" }));
    await waitFor(() => expect(args.api!.confirm).toHaveBeenCalledWith(LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, expect.any(String)));
    await expect(args.api!.remove).not.toHaveBeenCalled();
  },
};

export const ConfirmsACarriedOverLinkThatCannotBeRemovedHere: Story = {
  args: {
    api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION, { note: "Copied from SW-PERF-001", dedicated: true }]])) }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /^Confirm link:/ }));
    await waitFor(() => expect(args.api!.confirm).toHaveBeenCalled());
    await expect(canvas.queryByRole("button", { name: /^Remove link:/ })).not.toBeInTheDocument();
  },
};

const REVIEW_MARK = {
  kind: "withdrawn" as const, state: "withdrawn", marked_at: "2026-12-01T09:00:00Z", ended_side: "to" as const,
};

export const MarksALinkWhoseRecordLeftForce: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION, { review: REVIEW_MARK }]], { review_count: 1 })) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Review required")).toBeInTheDocument());
    await expect(canvas.getByText("Review required")).toHaveAttribute(
      "title", "The linked record is withdrawn and no longer in force. Confirm the link, replace it or remove it.",
    );
  },
};

export const ConfirmsAMarkedLinkFromTheRowMenu: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION, { review: REVIEW_MARK }]])) }) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Actions for link:/ }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Confirm link" }));
    await waitFor(() => expect(args.api!.confirm).toHaveBeenCalledWith(LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, "link-dec-1"));
  },
};

export const OffersTheSuccessorOfASupersededRecordInOneStep: Story = {
  args: {
    api: buildLinksApi({
      graph: fn(async () => buildGraph([[DECISION, {
        review: { ...REVIEW_MARK, successor_type: "decision", successor_id: "dec-9", successor_label: "DEC-009 Use Aurora" },
      }]])),
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Actions for link:/ }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Replace with DEC-009 Use Aurora" }));
    await waitFor(() => expect(args.api!.replace).toHaveBeenCalledWith(
      LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, "link-dec-1", { other_type: "decision", other_id: "dec-9" },
    ));
  },
};

export const ReplacesAMarkedLinkWithAnotherRecord: Story = {
  args: {
    onChanged: fn(),
    api: buildLinksApi({
      graph: fn(async () => buildGraph([[DECISION, { review: REVIEW_MARK }]])),
      options: fn(async () => [buildOption({
        link_type_id: "lt-1", forward_name: "Implements", reverse_name: "Is implemented by", direction: "incoming",
        phrase: "Is implemented by", other_types: [{ type: "decision", label: "Decision", can_create: false }],
      })]),
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Actions for link:/ }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Replace link…" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Replace a link" }));
    await userEvent.selectOptions(await dialog.findByLabelText("Record"), "dec-2");
    await expect(dialog.queryByLabelText("Relationship")).not.toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Replace link" }));
    await waitFor(() => expect(args.api!.replace).toHaveBeenCalledWith(
      LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, "link-dec-1", { other_type: "decision", other_id: "dec-2", other_project_id: undefined },
    ));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
  },
};

export const CountsMarkedLinksTheViewerCannotOpen: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION]], { hidden_count: 2, hidden_review_count: 2, review_count: 2 })) }) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("2 of the links you cannot open point to a record that is no longer in force.")).toBeInTheDocument();
  },
};

export const FlagsALinkItsTypeNoLongerPermitsAndKeepsDedicatedLinksUnremovable: Story = {
  args: {
    api: buildLinksApi({
      graph: fn(async () =>
        buildGraph([
          [DECISION, { nesting_permitted: false, cross_project: true }],
          [PAIN, { phrase: "Supersedes", dedicated: true }],
        ])),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No longer permitted by its link type")).toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: /Remove link: Is implemented by/ })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /Remove link: Supersedes/ })).not.toBeInTheDocument();
  },
};

export const ReadOnlyWithoutManagePermission: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION]], { can_link: false })) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: "Add link" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /Remove link/ })).not.toBeInTheDocument();
  },
};

/** A person without the Link permission cannot remove a link, so the row offers a request to the people who hold it and
 * says why in the menu. */
export const AsksTheLinkHoldersToRemoveALink: Story = {
  args: {
    api: buildLinksApi({
      graph: fn(async () => buildGraph([[DECISION]], { can_link: false, can_propose: true, link_blocked_by: "approved" })),
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Actions for link:/ }));
    const body = within(document.body);
    await expect(await body.findByText(/Links of an approved requirement can be changed directly only with the Link permission/)).toBeVisible();
    await expect(body.queryByRole("menuitem", { name: "Request confirmation" })).not.toBeInTheDocument();
    await userEvent.click(await body.findByRole("menuitem", { name: "Request removal" }));
    const dialog = within(await body.findByRole("dialog"));
    const send = dialog.getByRole("button", { name: "Send request" });
    await expect(send).toBeDisabled();
    await expect(dialog.getByRole("textbox", { name: "Reason" })).toBeRequired();
    await userEvent.type(dialog.getByRole("textbox", { name: "Reason" }), "  Created in error ");
    await userEvent.click(send);
    await waitFor(() => expect(args.api!.requestChange).toHaveBeenCalledWith(
      LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, "link-dec-1", { action: "remove", reason: "Created in error" },
    ));
    await expect(await body.findByText("Request sent to the people who hold the Link permission.")).toBeVisible();
    await expect(args.api!.remove).not.toHaveBeenCalled();
    await expect(args.api!.confirm).not.toHaveBeenCalled();
  },
};

export const KeepsTheRequestDialogOpenWhenItFails: Story = {
  args: {
    api: buildLinksApi({
      graph: fn(async () => buildGraph([[DECISION]], { can_link: false, link_blocked_by: "permission" })),
      requestChange: fn(async () => { throw new Error("You can change this link yourself, so there is no one to ask."); }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Actions for link:/ }));
    const body = within(document.body);
    await expect(await body.findByText("Changing links needs the Link permission. Ask the people who hold it.")).toBeVisible();
    await userEvent.click(await body.findByRole("menuitem", { name: "Request removal" }));
    const dialog = within(await body.findByRole("dialog"));
    await userEvent.type(dialog.getByRole("textbox", { name: "Reason" }), "Wrong record");
    await userEvent.click(dialog.getByRole("button", { name: "Send request" }));
    await expect(await body.findByText(/there is no one to ask/)).toBeVisible();
    await expect(body.getByRole("dialog")).toBeInTheDocument();
  },
};

/** A carried-over link may be confirmed only by a Link holder, so the row offers asking for it beside asking for removal. */
export const AsksTheLinkHoldersToConfirmACarriedOverLink: Story = {
  args: {
    api: buildLinksApi({
      graph: fn(async () => buildGraph([[DECISION, { note: "Copied from SW-PERF-001" }]], { can_link: false, link_blocked_by: "permission" })),
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Actions for link:/ }));
    const body = within(document.body);
    await userEvent.click(await body.findByRole("menuitem", { name: "Request confirmation" }));
    const dialog = within(await body.findByRole("dialog"));
    await userEvent.type(dialog.getByRole("textbox", { name: "Reason" }), "Still needed");
    await userEvent.click(dialog.getByRole("button", { name: "Send request" }));
    await waitFor(() => expect(args.api!.requestChange).toHaveBeenCalledWith(
      LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, "link-dec-1", { action: "confirm", reason: "Still needed" },
    ));
  },
};

/** A project that sends link removals through a change request still cannot confirm one that way, so confirming is asked
 * of the Link holders and the removal stays a change request. */
export const AsksForConfirmationWhereAChangeRequestCarriesTheRemoval: Story = {
  args: {
    changeRequest: { onPropose: fn(async () => undefined), onProposeRemove: fn(async () => undefined) },
    api: buildLinksApi({
      graph: fn(async () => buildGraph([[DECISION, { note: "Copied from SW-PERF-001" }]], {
        can_link: false, can_propose: true, link_blocked_by: "approved",
      })),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Actions for link:/ }));
    const body = within(document.body);
    await expect(await body.findByRole("menuitem", { name: "Request confirmation" })).toBeVisible();
    await expect(body.getByRole("menuitem", { name: "Remove link" })).toBeVisible();
    await expect(body.queryByRole("menuitem", { name: "Request removal" })).not.toBeInTheDocument();
  },
};

/** A link that belongs to its own action cannot be removed here, so nothing is offered to remove it. */
export const OffersNoRemovalRequestForADedicatedLink: Story = {
  args: {
    api: buildLinksApi({
      graph: fn(async () => buildGraph([[DECISION, { dedicated: true }]], { can_link: false, link_blocked_by: "permission" })),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: /Actions for link:/ })).not.toBeInTheDocument();
  },
};

/** An approved requirement whose links go through change requests: someone who cannot link it
 * directly (a stakeholder) still gets the add control, since they may propose the link. */
export const OffersProposingToSomeoneWhoCannotLinkDirectly: Story = {
  args: {
    changeRequest: { onPropose: fn(async () => undefined), onProposeRemove: fn(async () => undefined) },
    api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION]], { can_link: false, can_propose: true })) }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: "Add link" })).toBeInTheDocument();
  },
};

/** Without the change-request route, the same person sees no controls on an approved record. */
export const ShowsNoControlsWhenOnlyProposingIsAllowedAndLinksAreNotLocked: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION]], { can_link: false, can_propose: true })) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: "Add link" })).not.toBeInTheDocument();
  },
};

export const HidesStructuralLinksWhenThePageListsThemItself: Story = {
  args: {
    hideStructuralLinks: true,
    api: buildLinksApi({
      graph: fn(async () =>
        buildGraph([
          [DECISION],
          [buildGraphNode({ type: "requirement_action", id: "act-1", type_label: "Action", label: "ACT-001 Review", status: null }), {
            link_type_id: null, phrase: null, dedicated: true,
          }],
        ])),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
    await expect(canvas.queryByRole("link", { name: "ACT-001 Review" })).not.toBeInTheDocument();
  },
};

export const OrganisationRecordShowsANoteInsteadOfControls: Story = {
  args: { projectId: undefined, api: buildLinksApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/Links are managed from within a project/)).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Add link" })).not.toBeInTheDocument();
  },
};

export const ShowsPageSuppliedActionsBesideAddLink: Story = {
  args: { api: buildLinksApi(), actions: <button className="btn">Supersede another Decision</button> },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByRole("button", { name: "Supersede another Decision" })).toBeInTheDocument());
  },
};

export const RemovesALinkAfterConfirmation: Story = {
  args: { onChanged: fn(), api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION]])) }) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Remove link: Is implemented by DEC-001 Use Postgres" }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    await userEvent.click(dialog.getByRole("button", { name: "Remove link" }));
    await waitFor(() => expect(args.api!.remove).toHaveBeenCalledWith(LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, "link-dec-1"));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
  },
};

export const AddsALinkChoosingRecordTypeRelationshipAndRecord: Story = {
  args: {
    onChanged: fn(),
    api: buildLinksApi({
      options: fn(async () => [
        buildOption(),
        buildOption({
          link_type_id: "lt-impl", forward_name: "Implements", reverse_name: "Is implemented by", direction: "incoming",
          phrase: "Is implemented by", other_types: [{ type: "decision", label: "Decision", can_create: false }],
        }),
      ]),
      candidates: fn(async (_p: string, _t: string, _i: string, params: { otherType: string }) => ({
        items: params.otherType === "decision" ? [buildCandidate()] : [buildCandidate({ type: "pain_point", id: "pp-9", label: "Slow login" })],
        truncated: false,
      })),
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await openAddLinkDialog(canvas);
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add a link" }));
    await userEvent.selectOptions(await dialog.findByLabelText("Link to"), "decision");
    await dialog.findByRole("option", { name: "DEC-002 Use Redis" });
    // The relationship is chosen after the record, from those usable for it; "Related to" is the default.
    await expect(dialog.queryByLabelText("Relationship")).not.toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByLabelText("Record"), "dec-2");
    await waitFor(() => expect(dialog.getByLabelText("Relationship")).toHaveValue("lt-related:outgoing"));
    await userEvent.selectOptions(dialog.getByLabelText("Relationship"), "lt-impl:incoming");
    await userEvent.click(dialog.getByRole("button", { name: "Add link" }));
    await waitFor(() =>
      expect(args.api!.create).toHaveBeenCalledWith(LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, {
        link_type_id: "lt-impl", direction: "incoming", other_type: "decision", other_id: "dec-2", other_project_id: undefined,
      }),
    );
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
  },
};

/** The finder searches every record type from two characters and labels each result with its type. */
export const SearchesEveryRecordTypeFromTwoCharacters: Story = {
  args: {
    api: buildLinksApi({
      candidates: fn(async (_p: string, _t: string, _i: string, params: ArtefactLinkFinderParams) => ({
        items: params.otherType === undefined && params.query === "re"
          ? [buildCandidate(), buildCandidate({ type: "pain_point", type_label: "Pain Point", id: "pp-9", label: "Reports are slow" })]
          : [],
        truncated: false,
      })),
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await openAddLinkDialog(canvas);
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add a link" }));
    // Nothing is searched until a type is chosen or two characters are typed.
    await expect(await dialog.findByText(/Type at least two characters to search every record type/)).toBeInTheDocument();
    await expect(args.api!.candidates).not.toHaveBeenCalled();
    await userEvent.type(dialog.getByLabelText("Search"), "r");
    await expect(args.api!.candidates).not.toHaveBeenCalled();
    await userEvent.type(dialog.getByLabelText("Search"), "e");
    await dialog.findByRole("option", { name: "Decision: DEC-002 Use Redis" });
    await expect(dialog.getByRole("option", { name: "Pain Point: Reports are slow" })).toBeInTheDocument();
    await expect(args.api!.candidates).toHaveBeenLastCalledWith(LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, {
      otherType: undefined, otherProjectId: undefined, selected: undefined, query: "re",
    });
    // Picking a result offers only the relationships usable for its type.
    await userEvent.selectOptions(dialog.getByLabelText("Record"), "pp-9");
    await waitFor(() => expect(dialog.getByLabelText("Relationship")).toHaveValue("lt-related:outgoing"));
  },
};

/** A type's browse levels narrow the search step by step; changing an earlier level resets the later ones. */
export const NarrowsATypeByItsBrowseLevels: Story = {
  args: {
    api: buildLinksApi({
      options: fn(async () => [buildOption({ other_types: [{ type: "compliance_requirement", label: "Compliance standard clause", can_create: false }] })]),
      browse: fn(async (_p: string, _t: string, _i: string, params: ArtefactLinkFinderParams) => {
        const chosen = params.selected ?? [];
        if (chosen.length === 0) {
          return buildBrowseStep({
            key: "standard", label: "Standard",
            options: [{ id: "std-1", label: "ISO-27001 Information security" }, { id: "std-2", label: "SOC-2 Trust services" }],
          });
        }
        if (chosen.length === 1) {
          return buildBrowseStep({
            key: "version", label: "Version",
            options: [{ id: `ver-${chosen[0][1]}`, label: "v2.0" }],
          });
        }
        return null;
      }),
      candidates: fn(async () => ({
        items: [buildCandidate({
          type: "compliance_requirement", type_label: "Compliance standard clause", id: "clause-1",
          label: "ISO-27001 v2.0 · A.5.15 Logical access control", project_id: null,
        })],
        truncated: false,
      })),
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await openAddLinkDialog(canvas);
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add a link" }));
    // One type is offered, so it is preselected and its first level appears.
    await userEvent.selectOptions(await dialog.findByLabelText("Standard"), "std-1");
    await userEvent.selectOptions(await dialog.findByLabelText("Version"), "ver-std-1");
    await waitFor(() =>
      expect(args.api!.candidates).toHaveBeenLastCalledWith(LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, {
        otherType: "compliance_requirement", otherProjectId: undefined,
        selected: [["standard", "std-1"], ["version", "ver-std-1"]], query: undefined,
      }),
    );
    // Changing the standard drops the version choice and offers the new standard's versions.
    await userEvent.selectOptions(dialog.getByLabelText("Standard"), "std-2");
    await waitFor(() => expect(dialog.getByLabelText("Version")).toHaveValue(""));
    await expect(within(dialog.getByLabelText("Version")).getByRole("option", { name: "v2.0" })).toHaveValue("ver-std-2");
    // Back to "Any standard" removes the later level altogether.
    await userEvent.selectOptions(dialog.getByLabelText("Standard"), "");
    await waitFor(() => expect(dialog.queryByLabelText("Version")).not.toBeInTheDocument());
    // The record is chosen from the narrowed results; the relationship follows.
    await userEvent.selectOptions(dialog.getByLabelText("Record"), "clause-1");
    await waitFor(() => expect(dialog.getByLabelText("Relationship")).toHaveValue("lt-related:outgoing"));
    await userEvent.click(dialog.getByRole("button", { name: "Add link" }));
    await waitFor(() =>
      expect(args.api!.create).toHaveBeenCalledWith(LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, {
        link_type_id: "lt-related", direction: "outgoing", other_type: "compliance_requirement", other_id: "clause-1",
        other_project_id: undefined,
      }),
    );
  },
};

/** A long level offers its own filter so a long list (all standards, all components) is itself searchable. */
export const FiltersALongBrowseLevel: Story = {
  args: {
    api: buildLinksApi({
      options: fn(async () => [buildOption({ other_types: [{ type: "requirement", label: "Requirement", can_create: false }] })]),
      browse: fn(async (_p: string, _t: string, _i: string, params: ArtefactLinkFinderParams) =>
        buildBrowseStep({
          key: "component", label: "Component", truncated: true,
          options: params.query ? [{ id: "c-7", label: "Navigation unit" }] : [{ id: "c-1", label: "Airframe" }],
        })),
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await openAddLinkDialog(canvas);
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add a link" }));
    await userEvent.type(await dialog.findByLabelText("Filter component options"), "nav");
    await dialog.findByRole("option", { name: "Navigation unit" });
    await expect(args.api!.browse).toHaveBeenLastCalledWith(
      LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID,
      expect.objectContaining({ otherType: "requirement", query: "nav" }),
    );
    await expect(dialog.getByText(/Only the first options are shown/)).toBeInTheDocument();
  },
};

export const OffersAParentProjectAndSearchesIt: Story = {
  args: {
    api: buildLinksApi({
      projects: fn(async () => ({ items: [buildRelatedProject()], truncated: false })),
      options: fn(async () => [buildOption({ other_types: [{ type: "decision", label: "Decision", can_create: false }] })]),
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await openAddLinkDialog(canvas);
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add a link" }));
    await userEvent.selectOptions(await dialog.findByLabelText("Project"), "project-parent");
    await waitFor(() =>
      expect(args.api!.options).toHaveBeenLastCalledWith(LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, {
        otherProjectId: "project-parent",
      }),
    );
    await userEvent.type(await dialog.findByLabelText("Search"), "redis");
    await waitFor(() =>
      expect(args.api!.candidates).toHaveBeenLastCalledWith(LINKS_PROJECT_ID, "requirement", LINKS_ARTEFACT_ID, {
        otherType: "decision", otherProjectId: "project-parent", query: "redis",
      }),
    );
  },
};

export const ProposesThroughAChangeRequestWhenLinksAreLocked: Story = {
  args: {
    api: buildLinksApi({ graph: fn(async () => buildGraph([[CHILD_REQ]])) }),
    changeRequest: { onPropose: fn(async () => undefined), onProposeRemove: fn(async () => undefined) },
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Remove link: Is refined by|Remove link: Is implemented by/ }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    const confirm = dialog.getByRole("button", { name: "Request removal" });
    await expect(confirm).toBeDisabled();
    await userEvent.type(dialog.getByLabelText("Reason for change"), "Obsolete");
    await userEvent.click(confirm);
    await waitFor(() => expect(args.changeRequest!.onProposeRemove).toHaveBeenCalledWith("link-req-2", "Obsolete"));
    await expect(args.api!.remove).not.toHaveBeenCalled();
  },
};

export const OpensTheTraceOnlyWhenThereAreLinks: Story = {
  args: { api: buildLinksApi({ graph: fn(async () => buildGraph([[DECISION]])) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Trace" }));
    await expect(await within(document.body).findByRole("dialog", { name: "Trace: REQ-001 Root" })).toBeInTheDocument();
    await expect(await within(document.body).findByRole("tab", { name: "Map" })).toBeInTheDocument();
  },
};

export const HasNoTraceWithoutLinks: Story = {
  args: { api: buildLinksApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No links yet.")).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: "Trace" })).not.toBeInTheDocument();
  },
};

/** A 200-character linked title wraps in its own box; the Remove button stays on the row, and the status and project chips follow the title. */
export const LongLinkedTitleKeepsRemoveBesideIt: Story = {
  decorators: [(Story) => <div style={{ width: 340 }}><Story /></div>],
  args: {
    api: buildLinksApi({
      graph: fn(async () =>
        buildGraph([
          [buildGraphNode({
            label: `DEC-009 ${"An exceptionally long decision title that keeps going ".repeat(4)}`, status: "draft",
          })],
        ])),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const remove = await waitFor(() => canvas.getByRole("button", { name: /^Remove/ }));
    await expect(remove.getBoundingClientRect().height).toBeLessThan(40);
    await expect(orphanedControlViolations(canvasElement)).toEqual([]);
  },
};

/** A record in another project shows that project's code in front of its own code; one in this project follows the viewer's preference. */
export const OtherProjectRecordCodeIsQualified: Story = {
  decorators: [
    (Story) => (
      <ProjectContext.Provider value={{ terminology: {}, projectCode: "ACME", enforceCodeEverywhere: false }}>
        <Story />
      </ProjectContext.Provider>
    ),
  ],
  args: {
    api: buildLinksApi({
      graph: fn(async () =>
        buildGraph([
          [buildGraphNode({ label: "DEC-001 Use Postgres" })],
          [{ ...CHILD_REQ, project_code: "SWM" }, { phrase: "Is refined by", cross_project: true }],
        ])),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "REQ-007 Handle disconnect" })).toBeInTheDocument());
    await expect(canvas.getByText("SWM-REQ-007")).toBeInTheDocument();
    await expect(canvas.getByText("ACME-DEC-001")).toBeInTheDocument();
  },
};

/** A record the organisation owns (no project) shows the organisation's code in front of its own code. */
export const OrganisationOwnedRecordCodeIsQualified: Story = {
  decorators: [
    (Story) => (
      <ProjectContext.Provider value={{ terminology: {}, projectCode: "ACME", enforceCodeEverywhere: false }}>
        <Story />
      </ProjectContext.Provider>
    ),
  ],
  args: {
    api: buildLinksApi({
      graph: fn(async () =>
        buildGraph([
          [buildGraphNode({ label: "DEC-001 Use Postgres" })],
          [
            buildGraphNode({
              type: "persona", id: "persona-1", type_label: "Persona", label: "PER-004 Field technician", status: "active",
              project_id: null, project_name: null, organization_code: "GLOBEX",
            }),
            { phrase: "Is informed by" },
          ],
        ])),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("GLOBEX-PER-004")).toBeInTheDocument());
    await expect(canvas.getByText("ACME-DEC-001")).toBeInTheDocument();
  },
};
