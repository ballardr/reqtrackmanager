import type { Meta, StoryObj } from "@storybook/react-vite";
import { useEffect, useState } from "react";
import { Download, Pencil } from "lucide-react";
import { expect, fireEvent, fn, userEvent, waitFor, within } from "storybook/test";

import { contrastRatio } from "../utils/color";
import { ActionMenu, HOVER_OPEN_DELAY_MS } from "./ActionMenu";

const meta: Meta<typeof ActionMenu> = {
  title: "Components/ActionMenu",
  component: ActionMenu,
  args: {
    triggerLabel: "Acme Corp actions",
    items: [
      { label: "Rename", icon: <Pencil size={14} />, onSelect: fn() },
      { label: "Export Acme Corp bundle", icon: <Download size={14} />, onSelect: fn() },
    ],
  },
};
export default meta;

type Story = StoryObj<typeof ActionMenu>;

/** The trigger is a single icon-only kebab button, named by `triggerLabel` (Principle 8: every interactive
 * control has a real name), not a generic "More actions". Clicking it reveals both items as `role="menuitem"`
 * rows inside a `role="menu"` container. */
export const OpensMenuWithBothActions: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const trigger = canvas.getByRole("button", { name: "Acme Corp actions" });
    await expect(within(document.body).queryByRole("menu")).not.toBeInTheDocument();

    await userEvent.click(trigger);
    const menu = within(document.body).getByRole("menu", { name: "Acme Corp actions" });
    await expect(within(menu).getByRole("menuitem", { name: "Rename" })).toBeInTheDocument();
    await expect(within(menu).getByRole("menuitem", { name: "Export Acme Corp bundle" })).toBeInTheDocument();
  },
};

/** Selecting an item closes the menu and calls that item's own `onSelect`
 * — callers don't have to close the menu themselves. */
export const SelectingAnItemClosesMenuAndFires: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Acme Corp actions" }));
    const menu = within(document.body).getByRole("menu", { name: "Acme Corp actions" });

    await userEvent.click(within(menu).getByRole("menuitem", { name: "Rename" }));
    await expect(args.items[0].onSelect).toHaveBeenCalledOnce();
    await expect(args.items[1].onSelect).not.toHaveBeenCalled();
    await expect(within(document.body).queryByRole("menu")).not.toBeInTheDocument();
  },
};

/** Shared `Popover` outside-click-close behaviour — this component doesn't
 * reimplement it. */
export const OutsideClickClosesTheMenu: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Acme Corp actions" }));
    await expect(within(document.body).getByRole("menu")).toBeInTheDocument();

    await userEvent.click(document.body);
    await expect(within(document.body).queryByRole("menu")).not.toBeInTheDocument();
  },
};

/** `disabled` disables the trigger itself — used by `OrgAdminPage` while an
 * export triggered from this same menu is already in flight. */
export const Disabled: Story = {
  args: { disabled: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "Acme Corp actions" })).toBeDisabled();
  },
};

/** An item is inserted ahead of the others while the menu is open (Org Admin adds "Rename" once its settings
 * load). Each button keeps its own action: the rows are keyed by label, so clicking "Export" never runs Rename. */
export const ItemsChangeWhileOpen: Story = {
  render: () => {
    function Harness() {
      const [loaded, setLoaded] = useState(false);
      const [ran, setRan] = useState("");
      useEffect(() => {
        const timer = setTimeout(() => setLoaded(true), 300);
        return () => clearTimeout(timer);
      }, []);
      return (
        <>
          <ActionMenu
            triggerLabel="Organisation actions"
            items={[
              ...(loaded ? [{ label: "Rename", onSelect: () => setRan("rename") }] : []),
              { label: "Export", onSelect: () => setRan("export") },
            ]}
          />
          <output>{ran}</output>
        </>
      );
    }
    return <Harness />;
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Organisation actions" }));
    const body = within(document.body);
    const exportItem = await body.findByRole("menuitem", { name: "Export" });
    // "Rename" appears ahead of it while the menu is open.
    await body.findByRole("menuitem", { name: "Rename" });
    await userEvent.click(exportItem);
    await expect(canvas.getByRole("status")).toHaveTextContent("export");
  },
};

/** A menu taller than the window (the Add block menu grows with every block type) is capped to the room and
 * scrolls inside: scrolling it must stay put (the popover once re-measured on its own scroll and reset it to the
 * top), so the last entry can be reached and stays in view when it takes focus. */
export const AMenuTallerThanTheWindowScrollsToItsLastEntry: Story = {
  args: {
    items: Array.from({ length: 30 }, (_, i) => ({ label: `Entry ${String(i + 1)}`, onSelect: fn() })),
  },
  decorators: [(Story) => <div style={{ height: 300, overflow: "hidden" }}><Story /></div>],
  parameters: { viewport: { defaultViewport: "mobile1" } },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Acme Corp actions" }));
    const popover = within(document.body).getByRole("dialog", { name: "Acme Corp actions" });
    const menu = within(popover).getByRole("menu");
    const last = within(menu).getByRole("menuitem", { name: "Entry 30" });
    await waitFor(() => expect(popover.scrollHeight).toBeGreaterThan(popover.clientHeight));
    await expect(popover.getBoundingClientRect().bottom).toBeLessThanOrEqual(window.innerHeight);

    last.focus();
    await waitFor(() => expect(popover.scrollTop).toBeGreaterThan(0));
    const scrolled = popover.scrollTop;
    // Let the scroll event (and any re-measure it wrongly triggers) settle, then check the offset held.
    await new Promise((resolve) => setTimeout(resolve, 100));
    await expect(popover.scrollTop).toBe(scrolled);
    const rect = last.getBoundingClientRect();
    await expect(rect.bottom).toBeLessThanOrEqual(window.innerHeight);
    await expect(rect.top).toBeGreaterThanOrEqual(0);
  },
};

export const LightTheme: Story = { globals: { theme: "light" } };
export const DarkTheme: Story = { globals: { theme: "dark" } };

const submenuItems = () => [
  { label: "Rename", onSelect: fn() },
  {
    label: "Download items",
    onSelect: fn(),
    children: [
      { label: "CSV", hint: "re-imports", onSelect: fn() },
      { label: "ODT", title: "OpenDocument text", onSelect: fn() },
    ],
  },
  { label: "Delete", danger: true, onSelect: fn() },
];

/** An item with `children` is a parent row: `aria-expanded`, opened and closed by a click, its rows in a labelled group
 * beneath it, and its own `onSelect` is never called. The first parent starts open. Choosing a child closes the whole
 * menu and calls the child's `onSelect`. */
export const AParentExpandsInPlaceAndItsItemRunsInsteadOfTheParent: Story = {
  args: { items: submenuItems() },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Acme Corp actions" }));
    const body = within(document.body);
    const parent = body.getByRole("menuitem", { name: "Download items" });
    await expect(parent).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(parent);
    await expect(parent).toHaveAttribute("aria-expanded", "false");
    await expect(body.queryByRole("group", { name: "Download items" })).not.toBeInTheDocument();
    await userEvent.click(parent);
    const group = within(await body.findByRole("group", { name: "Download items" }));
    await userEvent.click(group.getByRole("menuitem", { name: "ODT" }));
    const parentItem = args.items[1];
    await expect(parentItem.children?.[1].onSelect).toHaveBeenCalledOnce();
    await expect(parentItem.onSelect).not.toHaveBeenCalled();
    await expect(body.queryByRole("menu")).not.toBeInTheDocument();
  },
};

/** Arrow keys move through the visible rows and Home/End jump; Right opens a parent on its first row, Left returns to
 * the parent and closes its level, and Escape closes only that level (the menu stays), then the menu. */
export const ATreeIsOperableFromTheKeyboard: Story = {
  args: { items: submenuItems() },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Acme Corp actions" }));
    const body = within(document.body);
    body.getByRole("menuitem", { name: "Rename" }).focus();
    await userEvent.keyboard("{End}");
    await expect(body.getByRole("menuitem", { name: "Delete" })).toHaveFocus();
    await userEvent.keyboard("{ArrowUp}");
    await expect(body.getByRole("menuitem", { name: "ODT" })).toHaveFocus();
    await userEvent.keyboard("{ArrowLeft}");
    await expect(body.getByRole("menuitem", { name: "Download items" })).toHaveFocus();
    await expect(body.queryByRole("group", { name: "Download items" })).not.toBeInTheDocument();
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(body.getByRole("menuitem", { name: /^CSV/ })).toHaveFocus());
    await userEvent.keyboard("{Escape}");
    await expect(body.getByRole("menuitem", { name: "Download items" })).toHaveFocus();
    await expect(body.getByRole("menu")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await expect(body.queryByRole("menu")).not.toBeInTheDocument();
  },
};

/** Tab leaves the menu: it closes and focus returns to the trigger. */
export const TabClosesTheMenu: Story = {
  play: async ({ canvasElement }) => {
    const trigger = within(canvasElement).getByRole("button", { name: "Acme Corp actions" });
    await userEvent.click(trigger);
    await expect(within(document.body).getByRole("menu")).toBeInTheDocument();
    await userEvent.keyboard("{Tab}");
    await expect(within(document.body).queryByRole("menu")).not.toBeInTheDocument();
    await expect(trigger).toHaveFocus();
  },
};

/** Items sharing a `group` become a parent row named for the group (a lone grouped item keeps the name as a heading);
 * every row is a plain text row, never a `btn`. */
export const GroupsBecomeParentsAndRowsAreNotButtons: Story = {
  args: {
    items: [
      { label: "Service", group: "New software element", onSelect: fn() },
      { label: "Module", group: "New software element", onSelect: fn() },
      { label: "Board", group: "New hardware element", onSelect: fn() },
      { label: "Chip", group: "New hardware element", onSelect: fn() },
      { label: "Set up", group: "Settings", onSelect: fn() },
    ],
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Acme Corp actions" }));
    const body = within(document.body);
    // The first group starts open, the second is closed, the lone item sits flat under its heading.
    await expect(body.getByRole("menuitem", { name: "New software element" })).toHaveAttribute("aria-expanded", "true");
    await expect(body.getByRole("menuitem", { name: "Service" })).toBeInTheDocument();
    await expect(body.getByRole("menuitem", { name: "New hardware element" })).toHaveAttribute("aria-expanded", "false");
    await expect(body.queryByRole("menuitem", { name: "Board" })).not.toBeInTheDocument();
    await expect(body.getByText("Settings")).toBeInTheDocument();
    await userEvent.click(body.getByRole("menuitem", { name: "New hardware element" }));
    await expect(await body.findByRole("menuitem", { name: "Board" })).toBeInTheDocument();
    for (const row of body.getAllByRole("menuitem")) await expect(row).not.toHaveClass("btn");
  },
};

/** A tree nests to three levels: a group, an item with children, and the items under it. */
export const ATreeNestsToThreeLevels: Story = {
  args: {
    items: [
      { label: "Export", onSelect: fn(), children: [{ label: "Documents", onSelect: fn(), children: [{ label: "PDF", onSelect: fn() }] }] },
    ],
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Acme Corp actions" }));
    const body = within(document.body);
    await userEvent.click(body.getByRole("menuitem", { name: "Documents" }));
    await expect(await body.findByRole("menuitem", { name: "PDF" })).toBeInTheDocument();
  },
};

/** A click on a surface that stops `mousedown` before it reaches the document (React Flow's pane and boxes do, through
 * d3) still closes a menu opened over it. The menu once stayed open because it listened on the bubbling `mousedown`. */
export const AClickOnASurfaceThatStopsMouseDownClosesTheMenu: Story = {
  decorators: [
    (Story) => (
      <div>
        <Story />
        <div
          data-testid="swallows"
          style={{ width: 200, height: 80 }}
          ref={(el) => el?.addEventListener("mousedown", (e) => e.stopPropagation())}
        >
          Pane
        </div>
      </div>
    ),
  ],
  play: async ({ canvasElement }) => {
    const trigger = within(canvasElement).getByRole("button", { name: "Acme Corp actions" });
    await userEvent.click(trigger);
    await expect(within(document.body).getByRole("menu")).toBeInTheDocument();
    await userEvent.click(within(canvasElement).getByTestId("swallows"));
    await waitFor(() => expect(within(document.body).queryByRole("menu")).not.toBeInTheDocument());
    await expect(trigger).toHaveFocus();
  },
};

const manyGroups = () => [
  { label: "Add existing", emphasised: true, onSelect: fn() },
  { label: "Service", group: "New software element", onSelect: fn() },
  { label: "Module", group: "New software element", onSelect: fn() },
  { label: "Board", group: "New hardware element", onSelect: fn() },
  { label: "Chip", group: "New hardware element", onSelect: fn() },
  { label: "Lens", group: "New optical element", onSelect: fn() },
  { label: "Mirror", group: "New optical element", onSelect: fn() },
];

/** The viewport coordinates of the middle of an element. */
function middleOf(element: HTMLElement) {
  const box = element.getBoundingClientRect();
  return { clientX: box.left + box.width / 2, clientY: box.top + box.height / 2 };
}

/** A mouse that remembers where it is, so moving it on tells the row it left. */
function mouse() {
  const user = userEvent.setup();
  return (row: HTMLElement, coords = middleOf(row)) => user.pointer({ target: row, coords });
}

/** Waits well past the hover delay, for asserting that nothing happened. */
const pastTheDelay = () => new Promise((resolve) => setTimeout(resolve, HOVER_OPEN_DELAY_MS * 2));

/** Opens the menu and returns finders for its group rows. */
async function openGroupMenu(canvasElement: HTMLElement) {
  await userEvent.click(within(canvasElement).getByRole("button", { name: "Acme Corp actions" }));
  const body = within(document.body);
  const group = (name: string) => body.getByRole("menuitem", { name: `New ${name} element` });
  return { body, software: group("software"), hardware: () => group("hardware"), optical: () => group("optical") };
}

/** An `emphasised` row is bold; the others are not. */
export const AnEmphasisedRowIsBold: Story = {
  args: { items: manyGroups() },
  play: async ({ canvasElement }) => {
    const { body } = await openGroupMenu(canvasElement);
    await expect(getComputedStyle(body.getByRole("menuitem", { name: "Add existing" })).fontWeight).toBe("700");
    await expect(getComputedStyle(body.getByRole("menuitem", { name: "Service" })).fontWeight).toBe("400");
  },
};

/** Without `openGroupsOnHover` a resting pointer opens nothing: a menu opens its groups by click and key alone. */
export const HoverOpensNothingByDefault: Story = {
  args: { items: manyGroups() },
  play: async ({ canvasElement }) => {
    const pointAt = mouse();
    const { hardware } = await openGroupMenu(canvasElement);
    await pointAt(hardware());
    await pastTheDelay();
    await expect(hardware()).toHaveAttribute("aria-expanded", "false");
  },
};

/** With `openGroupsOnHover` a group the pointer rests on opens and the one open before closes; resting on an ordinary
 * row or leaving the menu closes nothing. */
export const ARestingPointerOpensAGroupAndClosesTheOther: Story = {
  args: { items: manyGroups(), openGroupsOnHover: true },
  play: async ({ canvasElement }) => {
    const pointAt = mouse();
    const { body, software, hardware } = await openGroupMenu(canvasElement);
    await expect(software).toHaveAttribute("aria-expanded", "true");
    await pointAt(hardware());
    await expect(hardware()).toHaveAttribute("aria-expanded", "false"); // not before the delay
    await waitFor(() => expect(hardware()).toHaveAttribute("aria-expanded", "true"));
    await expect(software).toHaveAttribute("aria-expanded", "false");
    await pointAt(body.getByRole("menuitem", { name: "Add existing" }));
    await userEvent.unhover(body.getByRole("menuitem", { name: "Add existing" }));
    await pastTheDelay();
    await expect(hardware()).toHaveAttribute("aria-expanded", "true");
  },
};

/** A pointer that crosses a group and moves on before the delay opens nothing. */
export const APointerCrossingAGroupOpensNothing: Story = {
  args: { items: manyGroups(), openGroupsOnHover: true },
  play: async ({ canvasElement }) => {
    const pointAt = mouse();
    const { body, software, hardware } = await openGroupMenu(canvasElement);
    await pointAt(hardware());
    await pointAt(body.getByRole("menuitem", { name: "Add existing" }));
    await pastTheDelay();
    await expect(hardware()).toHaveAttribute("aria-expanded", "false");
    await expect(software).toHaveAttribute("aria-expanded", "true");
  },
};

/** Closing a group above moves the rows below it, so after hover opens a group the pointer must travel a few pixels
 * before hover opens another: a tremor on the row that arrived under it opens nothing. */
export const ATremorAfterAHoverOpensNothingFurther: Story = {
  args: { items: manyGroups(), openGroupsOnHover: true },
  play: async ({ canvasElement }) => {
    const pointAt = mouse();
    const { hardware, optical } = await openGroupMenu(canvasElement);
    const rested = middleOf(hardware());
    await pointAt(hardware(), rested);
    await waitFor(() => expect(hardware()).toHaveAttribute("aria-expanded", "true"));
    await pointAt(optical(), { clientX: rested.clientX + 2, clientY: rested.clientY + 2 });
    await pastTheDelay();
    await expect(optical()).toHaveAttribute("aria-expanded", "false");
    await pointAt(optical());
    await waitFor(() => expect(optical()).toHaveAttribute("aria-expanded", "true"));
    await expect(hardware()).toHaveAttribute("aria-expanded", "false");
  },
};

/** A click on the group hover has just opened leaves it open; the next click closes it. */
export const AClickOnAGroupJustOpenedByHoverKeepsItOpen: Story = {
  args: { items: manyGroups(), openGroupsOnHover: true },
  play: async ({ canvasElement }) => {
    const pointAt = mouse();
    const { hardware } = await openGroupMenu(canvasElement);
    await pointAt(hardware());
    await waitFor(() => expect(hardware()).toHaveAttribute("aria-expanded", "true"));
    await userEvent.click(hardware());
    await expect(hardware()).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(hardware());
    await expect(hardware()).toHaveAttribute("aria-expanded", "false");
    await pastTheDelay();
    await expect(hardware()).toHaveAttribute("aria-expanded", "false");
  },
};

/** Touch has no hover: a finger moving over a row opens nothing, and a tap opens and closes it. */
export const TouchOpensByTapOnly: Story = {
  args: { items: manyGroups(), openGroupsOnHover: true },
  play: async ({ canvasElement }) => {
    const { software, hardware } = await openGroupMenu(canvasElement);
    await fireEvent.pointerMove(hardware(), { pointerType: "touch", clientX: 40, clientY: 40 });
    await pastTheDelay();
    await expect(hardware()).toHaveAttribute("aria-expanded", "false");
    await fireEvent.click(hardware(), { detail: 1 });
    await expect(hardware()).toHaveAttribute("aria-expanded", "true");
    await expect(software).toHaveAttribute("aria-expanded", "false");
  },
};

/** The keys open and close groups as in any menu, one branch at a time; and when a hover closes the group holding the
 * focus, the focus moves to the group being opened. */
export const KeysWorkAndFocusSurvivesAHover: Story = {
  args: { items: manyGroups(), openGroupsOnHover: true },
  play: async ({ canvasElement }) => {
    const pointAt = mouse();
    const { body, software, hardware, optical } = await openGroupMenu(canvasElement);
    hardware().focus();
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(body.getByRole("menuitem", { name: "Board" })).toHaveFocus());
    await expect(software).toHaveAttribute("aria-expanded", "false");
    await pointAt(optical());
    await waitFor(() => expect(optical()).toHaveAttribute("aria-expanded", "true"));
    await expect(optical()).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    await expect(optical()).toHaveAttribute("aria-expanded", "false");
  },
};

/** A hover opens a nested group without closing the groups it sits in. */
export const AHoverKeepsTheGroupsAboveANestedOneOpen: Story = {
  args: {
    openGroupsOnHover: true,
    items: [
      { label: "Export", onSelect: fn(), children: [{ label: "Documents", onSelect: fn(), children: [{ label: "PDF", onSelect: fn() }] }] },
      { label: "Import", onSelect: fn(), children: [{ label: "CSV", onSelect: fn() }] },
    ],
  },
  play: async ({ canvasElement }) => {
    const pointAt = mouse();
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Acme Corp actions" }));
    const body = within(document.body);
    await pointAt(body.getByRole("menuitem", { name: "Documents" }));
    await expect(await body.findByRole("menuitem", { name: "PDF" })).toBeInTheDocument();
    await expect(body.getByRole("menuitem", { name: "Export" })).toHaveAttribute("aria-expanded", "true");
    await pointAt(body.getByRole("menuitem", { name: "Import" }));
    await expect(await body.findByRole("menuitem", { name: "CSV" })).toBeInTheDocument();
    await expect(body.getByRole("menuitem", { name: "Export" })).toHaveAttribute("aria-expanded", "false");
  },
};

/** A menu near the foot of the window that grows past the room below stays on the side it opened on and scrolls, so its
 * rows do not jump to the other side of the trigger; and it does not narrow when a group with long rows closes. */
export const AHoverMenuStaysWhereItOpened: Story = {
  args: {
    openGroupsOnHover: true,
    items: [
      { label: "A long entry name that sets the width of the open menu", group: "First", onSelect: fn() },
      { label: "Second entry", group: "First", onSelect: fn() },
      ...Array.from({ length: 12 }, (_, i) => ({ label: `Entry ${String(i + 1)}`, group: "Many", onSelect: fn() })),
    ],
  },
  decorators: [(Story) => <div style={{ position: "fixed", left: 200, bottom: 170 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const pointAt = mouse();
    const trigger = within(canvasElement).getByRole("button", { name: "Acme Corp actions" });
    await userEvent.click(trigger);
    const body = within(document.body);
    const popover = body.getByRole("dialog", { name: "Acme Corp actions" });
    await waitFor(() => expect(popover.dataset.side).toBeDefined());
    const side = popover.dataset.side;
    const width = popover.getBoundingClientRect().width;
    const many = body.getByRole("menuitem", { name: "Many" });
    const refused: string[] = [];
    const listen = (e: ErrorEvent) => refused.push(e.message);
    window.addEventListener("error", listen);
    await pointAt(many);
    await waitFor(() => expect(many).toHaveAttribute("aria-expanded", "true"));
    await waitFor(() => expect(popover.scrollHeight).toBeGreaterThan(popover.clientHeight));
    await expect(popover.getBoundingClientRect().width).toBeGreaterThanOrEqual(width - 1);
    if (side === "below") await expect(popover.getBoundingClientRect().top).toBeGreaterThan(trigger.getBoundingClientRect().bottom);
    else await expect(popover.getBoundingClientRect().bottom).toBeLessThan(trigger.getBoundingClientRect().top);
    const row = many.getBoundingClientRect();
    await expect(row.top).toBeGreaterThanOrEqual(popover.getBoundingClientRect().top - 1);
    await expect(row.bottom).toBeLessThanOrEqual(popover.getBoundingClientRect().bottom + 1);
    // Resizing the panel as its content grows raises no resize loop error.
    window.removeEventListener("error", listen);
    await expect(refused).toEqual([]);
  },
};

/** A computed `rgb(r, g, b)` colour as `#rrggbb`, for `contrastRatio`. */
function rgbToHex(rgb: string): string {
  const parts = rgb.match(/\d+/g)?.slice(0, 3).map(Number) ?? [0, 0, 0];
  return `#${parts.map((n) => n.toString(16).padStart(2, "0")).join("")}`;
}

/** The colour a token resolves to on the page, as `#rrggbb`. */
function tokenHex(name: string): string {
  const probe = document.createElement("span");
  probe.style.color = `var(${name})`;
  document.body.appendChild(probe);
  const hex = rgbToHex(getComputedStyle(probe).color);
  probe.remove();
  return hex;
}

/** The open entry of a tree takes the product's selected-state colour (the primary slate, in a heavier weight), never
 * the green accent, and is readable on the menu's surface in the active theme. */
async function expectOpenEntryUsesPrimary(canvasElement: HTMLElement): Promise<void> {
  await userEvent.click(within(canvasElement).getByRole("button", { name: "Acme Corp actions" }));
  const parent = within(document.body).getByRole("menuitem", { name: "Download items" });
  await expect(parent).toHaveAttribute("aria-expanded", "true");
  const colour = rgbToHex(getComputedStyle(parent).color);
  await expect(colour).toBe(tokenHex("--color-primary"));
  await expect(colour).not.toBe(tokenHex("--color-accent"));
  await expect(Number(getComputedStyle(parent).fontWeight)).toBeGreaterThanOrEqual(600);
  const surface = rgbToHex(getComputedStyle(parent.closest(".popover-menu") ?? document.body).backgroundColor);
  await expect(contrastRatio(colour, surface)).toBeGreaterThanOrEqual(4.5);
}

export const TheOpenEntryTakesTheProductColourInLightTheme: Story = {
  args: { items: submenuItems() },
  globals: { theme: "light" },
  play: async ({ canvasElement }) => expectOpenEntryUsesPrimary(canvasElement),
};

export const TheOpenEntryTakesTheProductColourInDarkTheme: Story = {
  args: { items: submenuItems() },
  globals: { theme: "dark" },
  play: async ({ canvasElement }) => expectOpenEntryUsesPrimary(canvasElement),
};
