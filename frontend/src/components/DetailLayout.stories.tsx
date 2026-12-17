// module-ownership-ok: the layout is a core component; a Traceability status panel is the sample contribution
import type { Meta, StoryObj } from "@storybook/react-vite";
import { page } from "vitest/browser";
import { expect, spyOn, userEvent, within } from "storybook/test";

import { api } from "../api/client";
import { buildRecordStatus } from "../modules/traceability/ruleFixtures";
import { buildGraph, buildLinksApi, LINKS_ARTEFACT_ID, LINKS_PROJECT_ID } from "../testing/artefactLinksFixtures";
import { buildFileAsset, buildUser, withRouter, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { whenPresent } from "../testing/whenPresent";
import { ArtefactLinksPanel } from "./ArtefactLinksPanel";
import { DetailCard } from "./DetailCard";
import { DetailLayout } from "./DetailLayout";
import { MarkdownEditor } from "./MarkdownEditor";

/**
 * Artefact detail page frame: content plus a collapsible aside (the Links panel). Collapse is stored per user;
 * below 1280px the aside stacks and has no toggle.
 */
const meta: Meta<typeof DetailLayout> = {
  title: "Components/DetailLayout",
  component: DetailLayout,
  decorators: [withStatefulAuth(buildUser()), withToast(), withRouter("/")],
  args: {
    children: <h1 style={{ margin: 0 }}>Page content</h1>,
    aside: <div className="card">Aside content</div>,
  },
};
export default meta;

type Story = StoryObj<typeof DetailLayout>;

export const ShowsTheAsideBesideTheContent: Story = {
  parameters: { viewport: { defaultViewport: "desktop" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Page content")).toBeInTheDocument();
    await expect(canvas.getByRole("complementary", { name: "Links" })).toBeInTheDocument();
  },
};

/** The wide layout's aside sticks below the application header and the announcement banner, never under them. */
export const AsideSticksBelowTheHeaderAndBanner: Story = {
  play: async ({ canvasElement }) => {
    await page.viewport(1400, 900);
    const root = document.documentElement;
    root.style.setProperty("--announcement-height", "40px");
    try {
      const aside = within(canvasElement).getByRole("complementary", { name: "Links" });
      const style = getComputedStyle(aside);
      await expect(style.position).toBe("sticky");
      const header = parseFloat(getComputedStyle(root).getPropertyValue("--header-height"));
      await expect(parseFloat(style.top)).toBeGreaterThanOrEqual(header + 40);
      await expect(parseFloat(style.maxHeight)).toBeLessThanOrEqual(window.innerHeight - header - 40);
    } finally {
      root.style.removeProperty("--announcement-height");
    }
  },
};

export const CollapsesAndRestoresTheAside: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // The toggle only exists in the wide layout; skip the interaction in a narrow viewport.
    const hide = canvas.queryByRole("button", { name: "Hide links panel" });
    if (!hide) return;
    await userEvent.click(hide);
    await expect(canvas.queryByText("Aside content")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Show links panel" }));
    await expect(canvas.getByText("Aside content")).toBeInTheDocument();
  },
};

export const RendersContentAloneWithoutAnAside: Story = {
  args: { aside: null },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("complementary")).not.toBeInTheDocument();
  },
};

/** A page's own tab (the record's Watching tab) follows Links, and is selected like the others. */
export const ShowsAnExtraTabAfterLinks: Story = {
  args: { extraTabs: [{ key: "watching", label: "Watching (2)", content: <div>Watching content</div> }] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["Links", "Watching (2)"]);
    await expect(canvas.getByText("Watching content")).not.toBeVisible();
    await userEvent.click(canvas.getByRole("tab", { name: "Watching (2)" }));
    await expect(canvas.getByText("Watching content")).toBeVisible();
    await expect(canvas.getByText("Aside content")).not.toBeVisible();
  },
};

/** A tab's `order` places it in the strip: Links is 0 and Activity 10, so a negative one comes first. */
export const PlacesATabByItsOrder: Story = {
  args: {
    activity: <div>Activity content</div>,
    extraTabs: [
      { key: "last", label: "Last", content: <div>Last</div> },
      { key: "first", label: "First", order: -1, content: <div>First</div> },
      { key: "middle", label: "Middle", order: 5, content: <div>Middle</div> },
    ],
  },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["First", "Links", "Middle", "Activity", "Last"]);
  },
};

/** A tab marked `defaultOpen` is selected until the viewer chooses one. */
export const OpensTheDefaultTabUntilTheViewerChooses: Story = {
  args: { extraTabs: [{ key: "proposals", label: "Proposals", defaultOpen: true, content: <div>Proposals content</div> }] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("tab", { name: "Proposals" })).toHaveAttribute("aria-selected", "true");
    await expect(canvas.getByText("Proposals content")).toBeVisible();
    await userEvent.click(canvas.getByRole("tab", { name: "Links" }));
    await expect(canvas.getByRole("tab", { name: "Links" })).toHaveAttribute("aria-selected", "true");
    await expect(canvas.getByText("Aside content")).toBeVisible();
  },
};

/** A viewer's stored choice of Links is kept over a page's default tab. */
export const AStoredChoiceBeatsTheDefaultTab: Story = {
  decorators: [withStatefulAuth(buildUser({ ui_preferences: { detail_aside_tab: "links" } }))],
  args: { extraTabs: [{ key: "proposals", label: "Proposals", defaultOpen: true, content: <div>Proposals content</div> }] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("tab", { name: "Links" })).toHaveAttribute("aria-selected", "true");
  },
};

export const ShowsLinksAndActivityTabsWhenGivenBoth: Story = {
  args: { activity: <div className="card">Activity content</div> },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("tab", { name: "Links" })).toHaveAttribute("aria-selected", "true");
    await expect(canvas.getByText("Aside content")).toBeVisible();
    await expect(canvas.queryByText("Activity content")).not.toBeInTheDocument();

    await userEvent.click(canvas.getByRole("tab", { name: "Activity" }));
    await expect(canvas.getByText("Activity content")).toBeInTheDocument();
    // The Links panel stays mounted (its state survives) but is hidden.
    await expect(canvas.getByText("Aside content")).not.toBeVisible();

    await userEvent.click(canvas.getByRole("tab", { name: "Links" }));
    await expect(canvas.getByText("Aside content")).toBeVisible();
    await expect(canvas.queryByText("Activity content")).not.toBeInTheDocument();
  },
};

export const NoTabsWithoutAnActivityPanel: Story = {
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("tablist")).not.toBeInTheDocument();
  },
};

const linksPanel = (
  <ArtefactLinksPanel
    projectId={LINKS_PROJECT_ID} artefactType="requirement" artefactId={LINKS_ARTEFACT_ID}
    api={buildLinksApi({ graph: async () => buildGraph([]) })}
  />
);

/** The aside is one card: the tab strip is its title, and the Links panel inside draws no card or heading of its own. */
export const OneCardWithTheTabStripAsItsTitle: Story = {
  args: { aside: linksPanel, activity: <p>Activity content</p> },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const aside = canvas.getByRole("complementary", { name: "Links" });
    await expect(await within(aside).findByRole("button", { name: "Add link" })).toBeInTheDocument();
    // "Links" is the tab, once; the panel adds no heading of its own.
    await expect(within(aside).getAllByText("Links", { selector: "button, h2, h3" })).toHaveLength(1);
    await expect(within(aside).queryByRole("heading", { name: "Links" })).not.toBeInTheDocument();
    // One card holds the tab strip and the panel.
    const cards = aside.querySelectorAll(".card");
    await expect(cards).toHaveLength(1);
    await expect(cards[0]).toContainElement(within(aside).getByRole("tablist"));
  },
};

/** With no activity there is no tab strip, so the aside's single heading says "Links" once. */
export const SingleHeadingWithoutActivity: Story = {
  args: { aside: linksPanel },
  play: async ({ canvasElement }) => {
    const aside = within(canvasElement).getByRole("complementary", { name: "Links" });
    await expect(await within(aside).findByRole("button", { name: "Add link" })).toBeInTheDocument();
    await expect(within(aside).getAllByRole("heading", { name: "Links" })).toHaveLength(1);
    await expect(aside.querySelectorAll(".card")).toHaveLength(1);
  },
};

/** Collapsed to its toggle, the aside draws no card. */
export const CollapsedAsideHasNoCard: Story = {
  args: { aside: linksPanel },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const hide = canvas.queryByRole("button", { name: "Hide links panel" });
    if (!hide) return; // narrow viewport: the aside cannot collapse
    await userEvent.click(hide);
    await expect(canvasElement.querySelector(".detail-layout__aside .card")).toBeNull();
  },
};

/**
 * The default card order: cards written in any order are drawn header, details and purpose cards, organising,
 * supporting, then comments last (docs/ux-style-guide.md, "Pattern: detail page card order").
 */
export const DrawsTheCardsInTheDefaultOrder: Story = {
  args: {
    aside: null,
    children: (
      <>
        <DetailCard heading="Discussion" rank="discussion"><p>Comments</p></DetailCard>
        <DetailCard heading="Versions" rank="supporting"><p>Versions</p></DetailCard>
        <DetailCard heading="Components and codes" rank="organising"><p>Places</p></DetailCard>
        <DetailCard heading="Details"><p>Fields</p></DetailCard>
        <>
          <DetailCard heading="Review"><p>Review</p></DetailCard>
          {false}
        </>
      </>
    ),
  },
  play: async ({ canvasElement }) => {
    const headings = within(canvasElement).getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    await expect(headings).toEqual(["Details", "Review", "Components and codes", "Versions", "Discussion"]);
  },
};

/** A page whose sections are arranged by the person keeps the order it is given. */
export const KeepsTheGivenOrderWhenTheCardsAreNotOrdered: Story = {
  args: {
    aside: null,
    orderCards: false,
    children: (
      <>
        <DetailCard heading="Discussion" rank="discussion"><p>Comments</p></DetailCard>
        <DetailCard heading="Details"><p>Fields</p></DetailCard>
      </>
    ),
  },
  play: async ({ canvasElement }) => {
    const headings = within(canvasElement).getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    await expect(headings).toEqual(["Discussion", "Details"]);
  },
};

/** A page that passes its attachments gives every Markdown field in its content (the edit form included) a Picture button. */
export const PicturesGiveItsMarkdownFieldsAPictureButton: Story = {
  args: {
    pictures: { files: [buildFileAsset({ id: "3f2c9a52-6c1e-4f6e-9b7a-0a1b2c3d4e5f", filename: "plot.png", content_type: "image/png" })] },
    children: <MarkdownEditor value="" onChange={() => {}} ariaLabel="Description" rows={3} />,
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("textbox", { name: "Description" }));
    await userEvent.click(await canvas.findByRole("button", { name: "Picture" }));
    await expect(await within(document.body).findByRole("button", { name: "Picture plot.png" })).toBeInTheDocument();
  },
};

/** A page with no attachments passes nothing, so its Markdown fields have no Picture button. */
export const WithoutPicturesThereIsNoPictureButton: Story = {
  args: { children: <MarkdownEditor value="" onChange={() => {}} ariaLabel="Description" rows={3} /> },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("textbox", { name: "Description" }));
    await expect(await canvas.findByRole("button", { name: "Bold" })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Picture" })).toBeNull();
  },
};

/** A page that names its record shows the cards of the modules enabled for its project, placed by their rank. */
export const ShowsModuleRecordCards: Story = {
  args: {
    record: { projectId: "p-1", artefactType: "requirement", artefactId: "req-1" },
    children: <DetailCard heading="Details">Page content</DetailCard>,
  },
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/enabled-modules")) return [{ module_key: "traceability" }];
      if (path.includes("/modules/traceability/status/")) return buildRecordStatus();
      if (path.includes("/modules/traceability/exceptions?")) return [];
      throw new Error(`Unmocked GET: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // A module's card is code fetched when first drawn, so the story waits for the card itself.
    const added = await whenPresent(canvasElement, () => canvas.queryByRole("region", { name: "Traceability" }));
    const own = canvas.getByRole("region", { name: "Details" });
    await expect(own.compareDocumentPosition(added) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await expect(await whenPresent(canvasElement, () => canvas.queryByRole("region", { name: "Exceptions" }))).toBeInTheDocument();
  },
};

/**
 * Module cards arrive after the page, once the project's modules are read: the page's own content stays mounted, so
 * what a person has typed (or opened) by then is kept.
 */
export const ModuleCardsArrivingKeepThePageMounted: Story = {
  args: {
    aside: null,
    record: { projectId: "p-1", artefactType: "requirement", artefactId: "req-1" },
    children: <DetailCard heading="Details"><input aria-label="Draft note" /></DetailCard>,
  },
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/enabled-modules")) {
        await new Promise((resolve) => setTimeout(resolve, 300));
        return [{ module_key: "traceability" }];
      }
      if (path.includes("/status/")) return buildRecordStatus();
      return [];
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const note = canvas.getByRole("textbox", { name: "Draft note" });
    await userEvent.type(note, "half written");
    await whenPresent(canvasElement, () => canvas.queryByRole("heading", { name: "Traceability" }));
    await expect(canvas.getByRole("textbox", { name: "Draft note" })).toBe(note);
    await expect(note).toHaveValue("half written");
  },
};
