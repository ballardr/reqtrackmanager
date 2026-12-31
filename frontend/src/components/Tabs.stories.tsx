import type { Meta, StoryObj } from "@storybook/react-vite";
import { useId, useState } from "react";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { Tabs, tabPanelProps } from "./Tabs";

type TabKey = "overview" | "stages" | "reports";

function Interactive() {
  // A fresh id per mounted instance: Storybook may keep several stories' DOM at once, and a shared literal idPrefix would
  // let `document.getElementById` (the arrow-key focus move) resolve to another story's element.
  const idPrefix = useId();
  const [active, setActive] = useState<TabKey>("overview");
  const tabs = [
    { key: "overview" as const, label: "Overview" },
    { key: "stages" as const, label: "Stages" },
    { key: "reports" as const, label: "Reports" },
  ];
  return (
    <div className="stack">
      <Tabs idPrefix={idPrefix} tabs={tabs} active={active} onChange={setActive} />
      {active === "overview" && (
        <div {...tabPanelProps(idPrefix, "overview")} className="card">
          Overview panel
        </div>
      )}
      {active === "stages" && (
        <div {...tabPanelProps(idPrefix, "stages")} className="card">
          Stages panel
        </div>
      )}
      {active === "reports" && (
        <div {...tabPanelProps(idPrefix, "reports")} className="card">
          Reports panel
        </div>
      )}
    </div>
  );
}

const meta: Meta<typeof Interactive> = {
  title: "Components/Tabs",
  component: Interactive,
};
export default meta;

type Story = StoryObj<typeof Interactive>;

export const ClickSwitchesTab: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("tab", { name: "Overview", selected: true })).toBeInTheDocument();
    await expect(canvas.getByText("Overview panel")).toBeInTheDocument();

    await userEvent.click(canvas.getByRole("tab", { name: "Stages" }));
    await expect(canvas.getByRole("tab", { name: "Stages", selected: true })).toBeInTheDocument();
    await expect(canvas.getByText("Stages panel")).toBeInTheDocument();
    await expect(canvas.queryByText("Overview panel")).not.toBeInTheDocument();
  },
};

/** The tablist/tabpanel relationship is real, not just visual — each
 * panel's `aria-labelledby` points at its tab's own `id`, and vice versa
 * via `aria-controls`. */
export const PanelsAreLabelledByTheirTab: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const tab = canvas.getByRole("tab", { name: "Overview" });
    const panel = canvas.getByRole("tabpanel");
    await expect(tab.getAttribute("aria-controls")).toBe(panel.id);
    await expect(panel.getAttribute("aria-labelledby")).toBe(tab.id);
  },
};

/** Only the active tab is in the Tab-key order (roving tabindex) —
 * arrow keys are how you move between tabs, matching the WAI-ARIA APG
 * "Tabs with automatic activation" pattern. */
export const ArrowKeysNavigateAndActivate: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const overviewTab = canvas.getByRole("tab", { name: "Overview" });
    const stagesTab = canvas.getByRole("tab", { name: "Stages" });
    const reportsTab = canvas.getByRole("tab", { name: "Reports" });

    await expect(overviewTab).toHaveAttribute("tabindex", "0");
    await expect(stagesTab).toHaveAttribute("tabindex", "-1");

    overviewTab.focus();
    await userEvent.keyboard("{ArrowRight}");
    await expect(stagesTab).toHaveFocus();
    await expect(stagesTab).toHaveAttribute("aria-selected", "true");
    await expect(canvas.getByText("Stages panel")).toBeInTheDocument();

    await userEvent.keyboard("{End}");
    await expect(reportsTab).toHaveFocus();
    await expect(reportsTab).toHaveAttribute("aria-selected", "true");

    // Wraps past the last tab back to the first.
    await userEvent.keyboard("{ArrowRight}");
    await expect(overviewTab).toHaveFocus();

    await userEvent.keyboard("{Home}");
    await expect(overviewTab).toHaveFocus();
  },
};

const MANY = [
  "Overview", "Required groups", "Lifecycle", "Approval", "Review", "Link review", "Baseline", "Configuration", "Rules", "Matrices",
].map((label) => ({ key: label, label }));

/** More tabs than fit: a narrow box on a page or on a card. */
function Overflowing({ width = 360, initial = "Overview", card = false }: { width?: number; initial?: string; card?: boolean }) {
  const idPrefix = useId();
  const [active, setActive] = useState(initial);
  return (
    <div className={card ? "card stack" : "stack"} style={{ width }}>
      <Tabs idPrefix={idPrefix} tabs={MANY} active={active} onChange={setActive} />
      <div {...tabPanelProps(idPrefix, active)}>{active} panel</div>
    </div>
  );
}

/** Whether a tab's whole box is inside the visible part of the strip. */
function showsWhole(tab: HTMLElement): boolean {
  const list = tab.closest("[role='tablist']")!.getBoundingClientRect();
  const box = tab.getBoundingClientRect();
  return box.left >= list.left - 1 && box.right <= list.right + 1;
}

/** Every tab is on one line, and only the edge with tabs beyond it has an arrow. */
export const ManyTabsScrollOnOneLine: Story = {
  render: () => <Overflowing />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const tops = canvas.getAllByRole("tab").map((tab) => tab.getBoundingClientRect().top);
    await expect(new Set(tops).size).toBe(1);
    await expect(await canvas.findByRole("button", { name: "Show later tabs" })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Show earlier tabs" })).not.toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: "Show later tabs" }));
    await userEvent.click(await canvas.findByRole("button", { name: "Show earlier tabs" }));
    await waitFor(() => expect(canvas.queryByRole("button", { name: "Show earlier tabs" })).not.toBeInTheDocument());
  },
};

/** The selected tab is in view from the start, and follows the arrow keys. */
export const SelectedTabIsKeptInView: Story = {
  render: () => <Overflowing initial="Matrices" />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const last = canvas.getByRole("tab", { name: "Matrices" });
    await waitFor(() => expect(showsWhole(last)).toBe(true));
    await expect(canvas.queryByRole("button", { name: "Show later tabs" })).not.toBeInTheDocument();

    last.focus();
    for (const name of ["Overview", "Matrices", "Rules", "Configuration", "Baseline"]) {
      await userEvent.keyboard(name === "Overview" ? "{Home}" : name === "Matrices" ? "{End}" : "{ArrowLeft}");
      const tab = canvas.getByRole("tab", { name, selected: true });
      await waitFor(() => expect(showsWhole(tab)).toBe(true));
    }
  },
};

/** A strip in a box that narrows when its content has loaded, as a scroll bar appearing does. */
function Resizing() {
  const [width, setWidth] = useState(360);
  return (
    <>
      <button type="button" onClick={() => setWidth((was) => was - 12)}>Load content</button>
      <Overflowing width={width} />
    </>
  );
}

/** Scrolled to the far end by its arrows, the strip stays there when the box is resized; choosing a tab follows the selection again. */
export const AResizeLeavesAScrolledStripWhereItIs: Story = {
  render: () => <Resizing />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const list = canvas.getByRole("tablist");
    const last = canvas.getByRole("tab", { name: "Matrices" });
    await canvas.findByRole("button", { name: "Show later tabs" });
    await waitFor(async () => {
      const later = canvas.queryByRole("button", { name: "Show later tabs" });
      if (later) await userEvent.click(later);
      await expect(canvas.queryByRole("button", { name: "Show later tabs" })).not.toBeInTheDocument();
    }, { interval: 200 });
    await waitFor(() => expect(showsWhole(last)).toBe(true));
    const width = list.clientWidth;
    await userEvent.click(canvas.getByRole("button", { name: "Load content" }));
    await waitFor(() => expect(list.clientWidth).toBeLessThan(width));
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    await expect(list.scrollLeft).toBeGreaterThan(100);

    await userEvent.click(last);
    await waitFor(() => expect(showsWhole(last)).toBe(true));
    await userEvent.click(canvas.getByRole("button", { name: "Load content" }));
    await waitFor(() => expect(showsWhole(last)).toBe(true));
  },
};

/** On a card the fade takes the card's own colour. */
export const ManyTabsOnACard: Story = { render: () => <Overflowing card initial="Review" />, globals: { theme: "dark" } };

/** Tabs that all fit draw no arrow. */
export const FittingTabsHaveNoArrows: Story = {
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("button", { name: /tabs$/ })).not.toBeInTheDocument();
  },
};

export const LightTheme: Story = { globals: { theme: "light" } };
export const DarkTheme: Story = { globals: { theme: "dark" } };
