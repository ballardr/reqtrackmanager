/**
 * Stories of the button chrome rule (docs/ux-style-guide.md, "Pattern: button chrome"): each variant as drawn, in both
 * themes, and the check that reads them (`testing/buttonChrome.ts`), including a deliberate defect so the check itself
 * is covered.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Bell, Download, PanelLeftClose, Plus } from "lucide-react";
import { expect, fn, within } from "storybook/test";
import { Link, MemoryRouter } from "react-router-dom";

import { buttonChromeViolations } from "../testing/buttonChrome";
import { ActionMenu } from "./ActionMenu";
import { MenuButton } from "./MenuButton";
import { SplitButtonTrigger } from "./SplitButtonTrigger";

const meta: Meta = { title: "Components/ButtonChrome" };
export default meta;

type Story = StoryObj;

const TRANSPARENT = "rgba(0, 0, 0, 0)";

/** A bar like the application header, holding quiet controls beside page content. */
function Regions({ outlinedInHeader = false }: { outlinedInHeader?: boolean }) {
  return (
    <div className="stack" style={{ gap: "var(--space-4)" }}>
      <header className="app-header" aria-label="Header">
        <span>Application</span>
        <div className="app-header__actions">
          <button type="button" className={outlinedInHeader ? "btn" : "btn btn-quiet"} aria-label="Notifications"><Bell /></button>
        </div>
      </header>
      <div className="row" style={{ gap: "var(--space-3)", alignItems: "center", flexWrap: "wrap" }}>
        <button type="button" className="btn btn-primary"><Plus /> New record</button>
        <button type="button" className="btn">Secondary</button>
        <MenuButton label="New" items={[{ label: "Persona", onSelect: fn() }, { label: "Need", onSelect: fn() }]} />
        <SplitButtonTrigger
          icon={<Plus />} label="New requirement" menuTitle="New requirement" moreOptionsLabel="More options"
          onDefaultAction={fn()} alternatives={[{ label: "Import from CSV", onSelect: fn() }]}
        />
        <ActionMenu triggerLabel="Record actions" items={[{ label: "Export", icon: <Download />, onSelect: fn() }]} />
      </div>
      <div className="row" style={{ gap: "var(--space-3)" }}>
        <button type="button" className="btn btn-icon btn-sm btn-round btn-floating" aria-label="Collapse navigation"><PanelLeftClose /></button>
      </div>
    </div>
  );
}

/** Application chrome has no outline; a secondary button in page content keeps its outline; a primary button is filled. */
export const EachVariantAsDrawn: Story = {
  render: () => <Regions />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const bell = canvas.getByRole("button", { name: "Notifications" });
    await expect(getComputedStyle(bell).borderTopColor).toBe(TRANSPARENT);

    const secondary = canvas.getByRole("button", { name: "Secondary" });
    await expect(getComputedStyle(secondary).borderTopWidth).toBe("1px");
    await expect(getComputedStyle(secondary).borderTopColor).not.toBe(TRANSPARENT);
    const primary = canvas.getByRole("button", { name: "New record" });
    await expect(getComputedStyle(primary).backgroundColor).not.toBe(TRANSPARENT);

    const floating = canvas.getByRole("button", { name: "Collapse navigation" });
    await expect(getComputedStyle(floating).borderTopColor).toBe(TRANSPARENT);
    await expect(getComputedStyle(floating).boxShadow).not.toBe("none");
    await expect(buttonChromeViolations(canvasElement)).toEqual([]);
  },
};

export const EachVariantAsDrawnDark: Story = { ...EachVariantAsDrawn, globals: { theme: "dark" } };

/** A chevron marks a control that opens a choice (a labelled menu, a split button); an icon-only kebab has none. */
export const ChevronOnlyWhereAChoiceOpens: Story = {
  render: () => <Regions />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const hasChevron = (button: HTMLElement) => button.querySelector("svg.lucide-chevron-down") !== null;
    await expect(hasChevron(canvas.getByRole("button", { name: "New" }))).toBe(true);
    await expect(hasChevron(canvas.getByRole("button", { name: "More options" }))).toBe(true);
    await expect(hasChevron(canvas.getByRole("button", { name: "Record actions" }))).toBe(false);
    await expect(hasChevron(canvas.getByRole("button", { name: "Notifications" }))).toBe(false);
  },
};

/** The check reports an outlined control in the header, so a stylesheet that restores an outline there fails every story. */
export const TheCheckFindsAnOutlinedHeaderControl: Story = {
  parameters: { buttonChromeMayDiffer: "shows the defect the check exists to find" },
  render: () => <Regions outlinedInHeader />,
  play: async ({ canvasElement }) => {
    const found = buttonChromeViolations(canvasElement);
    await expect(found).toHaveLength(1);
    await expect(found[0]).toContain("Notifications: outlined");
  },
};

/** The check reports a chevron inside an icon-only button. */
export const TheCheckFindsAChevronInAnIconButton: Story = {
  parameters: { buttonChromeMayDiffer: "shows the defect the check exists to find" },
  render: () => (
    <button type="button" className="btn btn-icon" aria-label="Choose">
      <svg className="lucide lucide-chevron-down" width="16" height="16" aria-hidden="true" />
    </button>
  ),
  play: async ({ canvasElement }) => {
    await expect(buttonChromeViolations(canvasElement)).toEqual(["Choose: a chevron inside an icon-only button"]);
  },
};

/** A link drawn as a button (`<a class="btn">`) is not underlined like running text, in either variant. */
export const ALinkDrawnAsAButtonHasNoUnderline: Story = {
  render: () => (
    <MemoryRouter>
      <div className="row" style={{ gap: "var(--space-3)" }}>
        <Link to="/new" className="btn btn-primary">New record</Link>
        <Link to="/reports" className="btn">Reports</Link>
      </div>
    </MemoryRouter>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (const name of ["New record", "Reports"]) {
      await expect(getComputedStyle(canvas.getByRole("link", { name })).textDecorationLine).toBe("none");
    }
  },
};
