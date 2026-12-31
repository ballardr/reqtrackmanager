import type { Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter, Navigate, Route, Routes, useParams } from "react-router-dom";
import { page } from "vitest/browser";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { ResourceMenu, type ResourceMenuGroupDef } from "./ResourceMenu";

type GroupKey = "overview" | "people" | "settings";

const GROUPS: ResourceMenuGroupDef<GroupKey>[] = [
  { key: "overview", label: "Overview", href: "/demo/overview" },
  { key: "people", label: "People", href: "/demo/people" },
  { key: "settings", label: "Settings", href: "/demo/settings" },
];

/** Reads the active group straight from the route (`:group`), the same way
 * `OrgAdminPage` does — this is what makes the menu's selection a real
 * navigation rather than client-only state. */
function Demo() {
  const { group } = useParams<{ group?: string }>();
  const active = GROUPS.find((g) => g.key === group)?.key ?? "overview";
  return (
    <ResourceMenu title="Acme Corp" subtitle="Organisation admin" ariaLabel="Demo sections" groups={GROUPS} active={active}>
      {active === "overview" && <div className="card">Overview panel</div>}
      {active === "people" && <div className="card">People panel</div>}
      {active === "settings" && <div className="card">Settings panel</div>}
    </ResourceMenu>
  );
}

const meta: Meta<typeof Demo> = {
  title: "Components/ResourceMenu",
  component: Demo,
  decorators: [
    (Story) => (
      <MemoryRouter initialEntries={["/demo/overview"]}>
        <Routes>
          <Route path="/demo/:group" element={<Story />} />
        </Routes>
      </MemoryRouter>
    ),
  ],
};
export default meta;

type Story = StoryObj<typeof Demo>;

export const ClickSwitchesGroup: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
    await expect(canvas.getByText("Overview panel")).toBeInTheDocument();

    await userEvent.click(canvas.getByRole("link", { name: "People" }));
    await expect(canvas.getByRole("link", { name: "People" })).toHaveAttribute("aria-current", "page");
    await expect(canvas.getByText("People panel")).toBeInTheDocument();
    // Non-active groups' content is unmounted, not just hidden — matching
    // CollapsibleSection's own collapsed-state behaviour elsewhere in this
    // codebase.
    await expect(canvas.queryByText("Overview panel")).not.toBeInTheDocument();
  },
};

/** A page reached from another one draws the way back above its title; without `back` there is no such link. */
export const TheWayBackIsAboveTheTitle: Story = {
  render: () => (
    <ResourceMenu
      back={{ to: "/server/organisations", label: "Organisations" }} title="Acme Corp" ariaLabel="Demo sections" active="overview" groups={GROUPS}
    >
      <div className="card">Overview panel</div>
    </ResourceMenu>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const back = canvas.getByRole("link", { name: "← Organisations" });
    await expect(back).toHaveAttribute("href", "/server/organisations");
    await expect(back.getBoundingClientRect().bottom).toBeLessThanOrEqual(canvas.getByRole("heading", { level: 1 }).getBoundingClientRect().top);
  },
};

/** An entry marked as the start of another kind of entry has a line above it; the others have none. */
export const ALineSeparatesTheKindsOfEntry: Story = {
  render: () => (
    <ResourceMenu
      title="Acme Corp" subtitle="Organisation admin" ariaLabel="Demo sections" active="overview"
      groups={[...GROUPS, { key: "risks" as GroupKey, label: "Risks", href: "/demo/risks", dividerBefore: true }]}
    >
      <div className="card">Overview panel</div>
    </ResourceMenu>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const lineAbove = (name: string) => getComputedStyle(canvas.getByRole("link", { name }).closest("li")!).borderTopWidth;
    await expect(lineAbove("Risks")).toBe("1px");
    await expect(lineAbove("Settings")).toBe("0px");
  },
};

/** Only the active group's link carries `aria-current="page"` — a real
 * link-list semantic, not `aria-selected` from the ARIA "tab" pattern,
 * since each group is a real URL rather than client-only state. */
export const OnlyActiveGroupHasAriaCurrent: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
    await expect(canvas.getByRole("link", { name: "People" })).not.toHaveAttribute("aria-current");
    await expect(canvas.getByRole("link", { name: "Settings" })).not.toHaveAttribute("aria-current");
  },
};

/** Vertical arrow-key navigation (`ArrowUp`/`ArrowDown`, plus `Home`/`End`), modelled on Tabs.tsx's automatic
 * activation but driving real routing: moving focus with an arrow key also navigates, wrapping past the last item. */
export const ArrowKeysNavigateAndActivate: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const overviewLink = canvas.getByRole("link", { name: "Overview" });
    const peopleLink = canvas.getByRole("link", { name: "People" });
    const settingsLink = canvas.getByRole("link", { name: "Settings" });

    overviewLink.focus();
    await userEvent.keyboard("{ArrowDown}");
    await expect(peopleLink).toHaveFocus();
    await expect(peopleLink).toHaveAttribute("aria-current", "page");
    await expect(canvas.getByText("People panel")).toBeInTheDocument();

    await userEvent.keyboard("{End}");
    await expect(settingsLink).toHaveFocus();
    await expect(settingsLink).toHaveAttribute("aria-current", "page");

    // Wraps past the last group back to the first.
    await userEvent.keyboard("{ArrowDown}");
    await expect(overviewLink).toHaveFocus();

    await userEvent.keyboard("{Home}");
    await expect(overviewLink).toHaveFocus();
  },
};

/** The `title`/`subtitle` (the entity being administered) render once above the menu and content grid and stay in the
 * document across a group switch, since they belong to no one group's content. */
export const ShowsTitleAndSubtitle: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("heading", { level: 1, name: "Acme Corp" })).toBeInTheDocument();
    await expect(canvas.getByText("Organisation admin")).toBeInTheDocument();

    await userEvent.click(canvas.getByRole("link", { name: "People" }));
    await expect(canvas.getByRole("heading", { level: 1, name: "Acme Corp" })).toBeInTheDocument();
    await expect(canvas.getByText("Organisation admin")).toBeInTheDocument();
  },
};

/** `titleAdornment` renders inline with the `<h1>` (e.g. an `EntitySwitcher` chevron) for a consumer whose title is
 * rendered by `ResourceMenu` itself. Every other story omits it, confirming it changes nothing when absent. */
function TitleAdornmentDemo() {
  const { group } = useParams<{ group?: string }>();
  const active = GROUPS.find((g) => g.key === group)?.key ?? "overview";
  return (
    <ResourceMenu
      title="Acme Corp"
      subtitle="Organisation admin"
      titleAdornment={<button type="button" aria-label="Switch organisation">▾</button>}
      ariaLabel="Demo sections"
      groups={GROUPS}
      active={active}
    >
      {active === "overview" && <div className="card">Overview panel</div>}
    </ResourceMenu>
  );
}

export const RendersTitleAdornment: Story = {
  render: () => <TitleAdornmentDemo />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const heading = canvas.getByRole("heading", { level: 1, name: "Acme Corp" });
    const adornment = canvas.getByRole("button", { name: "Switch organisation" });
    await expect(heading).toBeInTheDocument();
    await expect(adornment).toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...ClickSwitchesGroup, globals: { theme: "light" } };
export const DarkTheme: Story = { ...ClickSwitchesGroup, globals: { theme: "dark" } };

/** `groups.length <= 1` skips the menu strip (`<nav>`/`<ul>` of group links) and renders `children` directly, since a
 * single link would always be active. Covers the one-group case (`OrgOverviewPage.tsx` with no module section) and the
 * zero-group case. */
const SINGLE_GROUP: ResourceMenuGroupDef<"only"> = { key: "only", label: "Only group", href: "/single/only" };

function SingleGroupDemo() {
  return (
    <ResourceMenu ariaLabel="Single-group demo" groups={[SINGLE_GROUP]} active="only">
      <div className="card">Only group's content, rendered with no menu chrome around it.</div>
    </ResourceMenu>
  );
}

export const HidesMenuChromeWithOneGroup: Story = {
  render: () => <SingleGroupDemo />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Only group's content, rendered with no menu chrome around it.")).toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: "Only group" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("navigation")).not.toBeInTheDocument();
  },
};

/** A single group that has sub-pages keeps the menu: its sub-pages are the only way to choose between them. */
const ONLY_WITH_CHILDREN: ResourceMenuGroupDef<string>[] = [
  {
    key: "licences", label: "Licences", href: "/single/a",
    children: [{ key: "a", label: "First page", href: "/single/a" }, { key: "b", label: "Second page", href: "/single/b" }],
  },
];

export const KeepsMenuForOneGroupWithSubPages: Story = {
  render: () => (
    <ResourceMenu ariaLabel="One group with pages" groups={ONLY_WITH_CHILDREN} active="a">
      <div className="card">Content</div>
    </ResourceMenu>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("navigation", { name: "One group with pages" })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Second page" })).toBeInTheDocument();
  },
};

const NO_GROUPS: ResourceMenuGroupDef<string>[] = [];

function NoGroupsDemo() {
  return (
    <ResourceMenu ariaLabel="No-groups demo" groups={NO_GROUPS} active="none">
      <div className="card">Content with no groups at all.</div>
    </ResourceMenu>
  );
}

export const HidesMenuChromeWithZeroGroups: Story = {
  render: () => <NoGroupsDemo />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Content with no groups at all.")).toBeInTheDocument();
    await expect(canvas.queryByRole("navigation")).not.toBeInTheDocument();
  },
};

/** Baseline: with more than one group, the menu chrome renders as before. */
export const ShowsMenuChromeWithManyGroups: Story = {
  play: async ({ canvasElement }) => {
    await page.viewport(1280, 800);
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("navigation", { name: "Demo sections" })).toBeInTheDocument());
    await expect(canvas.getByRole("link", { name: "People" })).toBeInTheDocument();
  },
};

/** Below `MOBILE_BREAKPOINT_PX` the vertical link list is replaced with a single `<select>`, so a long group list does
 * not push the selected group's content below the fold on a phone. Covers the dropdown existing, carrying the right
 * options and driving real navigation (not client-only state) like the link list. */
export const CollapsesToDropdownOnNarrowViewport: Story = {
  play: async ({ canvasElement }) => {
    await page.viewport(400, 800);
    const canvas = within(canvasElement);
    // The `matchMedia` "change" listener behind `useNarrowViewport` fires after `page.viewport()` resolves
    // (see FilterPanel.stories.tsx's `MobileCollapsedByDefault`), so the link list to select swap is awaited.
    // control returns here.
    const select = await waitFor(() => canvas.getByRole("combobox", { name: "Demo sections" }));
    await expect(canvas.queryByRole("navigation")).not.toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: "People" })).not.toBeInTheDocument();
    await expect(canvas.getByText("Overview panel")).toBeInTheDocument();

    await userEvent.selectOptions(select, "People");
    await expect(canvas.getByText("People panel")).toBeInTheDocument();
    await expect(canvas.queryByText("Overview panel")).not.toBeInTheDocument();
  },
};

/** A list longer than the window: the section list is a sticky column with its own scroll area, a deep link to an
 * entry near its end shows that entry inside the list, and choosing a section while the page is scrolled past the
 * start of the content brings the content back to its top. */
const LONG_SECTIONS = Array.from({ length: 40 }, (_, i) => ({
  key: `section-${i + 1}`,
  label: `Section ${i + 1}`,
  href: `/demo/section-${i + 1}`,
}));

function LongListDemo() {
  const { group } = useParams<{ group?: string }>();
  // The shared decorator opens `/demo/overview`; a deep link to a section near the end of the list replaces it.
  if (!LONG_SECTIONS.some((s) => s.key === group)) return <Navigate to="/demo/section-38" replace />;
  const active = group as string;
  const label = LONG_SECTIONS.find((s) => s.key === active)?.label ?? "";
  return (
    <ResourceMenu title="Acme Corp" ariaLabel="Long list sections" groups={LONG_SECTIONS} active={active}>
      <h2>{label} heading</h2>
      <div className="card" style={{ minHeight: "150vh" }}>
        Tall content for {label}
      </div>
    </ResourceMenu>
  );
}

export const LongListScrollsSeparately: Story = {
  render: () => <LongListDemo />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const nav = canvas.getByRole("navigation", { name: "Long list sections" });
    const style = getComputedStyle(nav);
    await expect(style.position).toBe("sticky");
    await expect(style.overflowY).toBe("auto");
    await expect(nav.scrollHeight).toBeGreaterThan(nav.clientHeight);

    // Deep link to section 38: the entry sits inside the list's own visible area.
    const current = canvas.getByRole("link", { name: "Section 38" });
    await waitFor(() => {
      const navBox = nav.getBoundingClientRect();
      const linkBox = current.getBoundingClientRect();
      expect(linkBox.top).toBeGreaterThanOrEqual(navBox.top);
      expect(linkBox.bottom).toBeLessThanOrEqual(navBox.bottom);
    });

    // Choosing a section while the page is scrolled past the start shows the new content's heading.
    window.scrollTo(0, document.documentElement.scrollHeight);
    await userEvent.click(canvas.getByRole("link", { name: "Section 39" }));
    const heading = await canvas.findByRole("heading", { name: "Section 39 heading" });
    await waitFor(() => {
      const box = heading.getBoundingClientRect();
      expect(box.top).toBeGreaterThanOrEqual(0);
      expect(box.bottom).toBeLessThanOrEqual(window.innerHeight);
    });
  },
};

/** The list is measured before the page has been scrolled: it ends inside the window and scrolls by itself, because
 * its height follows where it starts (below the title), not where it would start once stuck. */
async function expectListWithinWindowUnscrolled(canvasElement: HTMLElement, label: string, windowHeight: number) {
  await page.viewport(1280, windowHeight);
  const nav = within(canvasElement).getByRole("navigation", { name: label });
  window.scrollTo(0, 0);
  await waitFor(() => {
    expect(nav.getBoundingClientRect().bottom).toBeLessThanOrEqual(window.innerHeight);
  });
  // Longer than the space it was given, so it scrolls on its own and the page does not grow to hold it.
  // (The page's own height is asserted in the end-to-end spec: Storybook's canvas adds its own padding.)
  await expect(nav.scrollHeight).toBeGreaterThan(nav.clientHeight);

  // The last entry is reached with the list's own scrollbar, with the page still unscrolled.
  nav.scrollTop = nav.scrollHeight;
  const last = within(nav).getByRole("link", { name: "Section 40" });
  await waitFor(() => {
    expect(last.getBoundingClientRect().bottom).toBeLessThanOrEqual(window.innerHeight);
  });
  await expect(window.scrollY).toBe(0);
}

/** A page whose own content is short, so the page itself never needs to scroll. */
function ShortPageDemo({ sections }: { sections: typeof LONG_SECTIONS }) {
  const { group } = useParams<{ group?: string }>();
  if (!sections.some((s) => s.key === group)) return <Navigate to={`/demo/${sections[0].key}`} replace />;
  return (
    <ResourceMenu title="Acme Corp" subtitle="Organisation admin" ariaLabel="Fit sections" groups={sections} active={group as string}>
      <div className="card">Short content</div>
    </ResourceMenu>
  );
}

export const ListFitsWindowFromFirstView800: Story = {
  render: () => <ShortPageDemo sections={LONG_SECTIONS} />,
  play: async ({ canvasElement }) => {
    await expectListWithinWindowUnscrolled(canvasElement, "Fit sections", 800);
  },
};

export const ListFitsWindowFromFirstView1100: Story = {
  render: () => <ShortPageDemo sections={LONG_SECTIONS} />,
  play: async ({ canvasElement }) => {
    await expectListWithinWindowUnscrolled(canvasElement, "Fit sections", 1100);
  },
};

/** After the page scrolls until the list sticks, the list is still inside the window and has grown to the full height. */
export const ListStaysWithinWindowAfterScroll: Story = {
  render: () => <LongListDemo />,
  play: async ({ canvasElement }) => {
    await page.viewport(1280, 800);
    const nav = within(canvasElement).getByRole("navigation", { name: "Long list sections" });
    window.scrollTo(0, 0);
    await waitFor(() => expect(nav.getBoundingClientRect().bottom).toBeLessThanOrEqual(window.innerHeight));
    const heightAtTop = nav.getBoundingClientRect().height;
    window.scrollTo(0, document.documentElement.scrollHeight);
    await waitFor(() => {
      const box = nav.getBoundingClientRect();
      expect(box.bottom).toBeLessThanOrEqual(window.innerHeight);
      // It grows while the page scrolls up under the header, to the height it has once stuck.
      expect(box.height).toBeGreaterThan(heightAtTop);
    });
  },
};

/** A list that fits has nothing to scroll: its content is no taller than its box. */
export const ShortListDoesNotScroll: Story = {
  render: () => <ShortPageDemo sections={GROUPS.map((g) => ({ ...g }))} />,
  play: async ({ canvasElement }) => {
    await page.viewport(1280, 800);
    const nav = within(canvasElement).getByRole("navigation", { name: "Fit sections" });
    await expect(nav.scrollHeight).toBeLessThanOrEqual(nav.clientHeight);
  },
};
