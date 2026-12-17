import type { Meta, StoryObj } from "@storybook/react-vite";
import { useRef, useState } from "react";
import { expect, fn, userEvent, within } from "storybook/test";

import { buttonHeightViolations } from "../testing/buttonHeights";
import { STRESS_TEXT } from "../testing/stressFixtures";
import { withThemeProvider } from "../testing/storybook-helpers";
import { type IssueRow, IssuesButton } from "./IssuesButton";

const ERROR: IssueRow = { key: "e1", severity: "error", message: "The workflow has no end event." };
const STEP_ERROR: IssueRow = { key: "e2", severity: "error", message: '"Fly the pattern" has no failure path.', subject: "step-2", subjectLabel: "STP-002" };
const STEP_WARNING: IssueRow = { key: "w1", severity: "warning", message: '"Usable?" has outgoing connections with no label.', subject: "step-3", subjectLabel: "STP-003" };

/** Holds the open state the page holds, so the button can be pressed in a story. */
function Host({ issues, onSelect, onCheck, initiallyOpen = false, focusSubject = null }: {
  issues: IssueRow[] | null; onSelect: (subject: string) => void; onCheck?: () => void; initiallyOpen?: boolean; focusSubject?: string | null;
}) {
  const [open, setOpen] = useState(initiallyOpen);
  return (
    <div className="row" role="toolbar" aria-label="Toolbar" style={{ gap: "var(--space-2)", padding: "var(--space-4)" }}>
      <button type="button" className="btn btn-sm">Save</button>
      <IssuesButton
        label="Flow check" help="What the check covers." groupLabel="Problems found" issues={issues} open={open} onOpenChange={setOpen}
        onSelect={onSelect} focusSubject={focusSubject} onCheck={onCheck} checkLabel="Check workflow"
        blockingNote="Errors stop the workflow being activated." emptyText="No problems found."
      />
      <button type="button" className="btn btn-sm">Comment</button>
    </div>
  );
}

/** A list opened from another control: no button is drawn and no check is offered. */
function AnchoredHost({ issues, onSelect }: { issues: IssueRow[]; onSelect: (subject: string) => void }) {
  const [open, setOpen] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);
  return (
    <div className="row" style={{ padding: "var(--space-4)" }}>
      <button ref={anchor} type="button" className="badge badge--danger" onClick={() => setOpen(!open)}>No longer valid</button>
      <IssuesButton
        label="Flow check" help="What the check covers." groupLabel="Problems found" issues={issues} open={open} onOpenChange={setOpen}
        onSelect={onSelect} anchorRef={anchor} blockingNote="Start a revision to correct it."
      />
    </div>
  );
}

/** The shared toolbar button for the issues a check found: a count, and a list that selects what an issue is about. */
const meta: Meta<typeof Host> = {
  title: "Components/IssuesButton",
  component: Host,
  decorators: [withThemeProvider()],
  args: { issues: [], onSelect: fn() },
};
export default meta;
type Story = StoryObj<typeof Host>;

/** Before a manual check the button has no count, and the list offers the check. */
export const NotChecked: Story = {
  args: { issues: null, onCheck: fn() },
  play: async ({ args, canvasElement }) => {
    const button = await within(canvasElement).findByRole("button", { name: "Flow check: not checked" });
    await expect((button.textContent ?? "").trim()).toBe("Flow check");
    await userEvent.click(button);
    const body = within(document.body);
    await expect(await body.findByText("Not checked.")).toBeInTheDocument();
    await userEvent.click(body.getByRole("button", { name: "Check workflow" }));
    await expect(args.onCheck).toHaveBeenCalled();
  },
};

/** A check that found nothing says so, and still offers the check again. */
export const NoProblems: Story = {
  args: { issues: [], onCheck: fn() },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Flow check: no issues" }));
    const list = within(await within(document.body).findByRole("group", { name: "Problems found" }));
    await expect(list.getByText("No problems found.")).toBeInTheDocument();
    await expect(list.getByRole("button", { name: "Check workflow" })).toBeInTheDocument();
  },
};

/** Errors take the count's place before warnings do; a row of a step selects it; an issue about the whole record is text. */
export const ErrorsAreCountedAndARowSelectsItsSubject: Story = {
  args: { issues: [STEP_ERROR, ERROR, STEP_WARNING] },
  play: async ({ args, canvasElement }) => {
    const button = await within(canvasElement).findByRole("button", { name: "Flow check: 2 errors and 1 warning" });
    await expect(button.textContent).toBe("Flow check 2");
    await expect(buttonHeightViolations(canvasElement)).toEqual([]);
    await userEvent.click(button);
    const list = within(await within(document.body).findByRole("group", { name: "Problems found" }));
    await expect(list.getByText("2 errors")).toBeInTheDocument();
    await expect(list.getByText("Errors stop the workflow being activated.")).toBeInTheDocument();
    await expect(list.queryByRole("button", { name: /no end event/ })).not.toBeInTheDocument();
    await userEvent.click(list.getByRole("button", { name: /no failure path.*STP-002/ }));
    await expect(args.onSelect).toHaveBeenCalledWith("step-2");
    await expect(within(document.body).queryByRole("group", { name: "Problems found" })).not.toBeInTheDocument();
  },
};

/** Only warnings: the count takes the warning tone and no blocking note shows. */
export const WarningsAloneAreCounted: Story = {
  args: { issues: [STEP_WARNING], initiallyOpen: true },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("button", { name: "Flow check: 1 warning" })).toBeInTheDocument();
    const list = within(await within(document.body).findByRole("group", { name: "Problems found" }));
    await expect(list.queryByText("Errors stop the workflow being activated.")).not.toBeInTheDocument();
  },
};

/** Opened from a subject's own card, the rows of that subject are marked as current. */
export const RowsOfTheFocusedSubjectAreMarked: Story = {
  args: { issues: [STEP_ERROR, STEP_WARNING], initiallyOpen: true, focusSubject: "step-3" },
  play: async () => {
    const list = within(await within(document.body).findByRole("group", { name: "Problems found" }));
    await expect(list.getByRole("button", { name: /outgoing connections/ })).toHaveAttribute("aria-current", "true");
    await expect(list.getByRole("button", { name: /no failure path/ })).not.toHaveAttribute("aria-current");
  },
};

/** The rows are the shared text rows. */
export const TheListUsesTextRows: Story = {
  args: { issues: [ERROR, STEP_ERROR], initiallyOpen: true },
  play: async () => {
    const list = within(await within(document.body).findByRole("group", { name: "Problems found" }));
    const row = list.getByRole("button", { name: /no failure path/ });
    await expect(row).toHaveClass("menu-item");
    await expect(row).not.toHaveClass("btn");
  },
};

/** Long and unbroken messages never widen the list or push a badge or code to another line. */
export const LongText: Story = {
  args: {
    issues: [1, 2, 3].map((n) => ({
      key: `long-${n}`, severity: n === 1 ? "error" : "warning", message: `${STRESS_TEXT.word} ${STRESS_TEXT.name}`,
      subject: `step-${n}`, subjectLabel: `STP-00${n}`,
    })),
    initiallyOpen: true,
  },
  play: async () => {
    const group = await within(document.body).findByRole("group", { name: "Problems found" });
    const bubble = group.closest<HTMLElement>(".popover-bubble") ?? group;
    await expect(bubble.getBoundingClientRect().width).toBeLessThanOrEqual(32 * 16 + 48);
    await expect(bubble.scrollWidth).toBeLessThanOrEqual(bubble.clientWidth + 1);
    const rows = Array.from(group.querySelectorAll<HTMLElement>("li"));
    await expect(rows).toHaveLength(3);
    // A row clamps its message, so every row has the same height however long its text is.
    const heights = rows.map((row) => Math.round(row.getBoundingClientRect().height));
    await expect(new Set(heights).size).toBe(1);
    for (const row of rows) {
      const parts = Array.from(row.querySelectorAll<HTMLElement>("button > span"));
      const box = row.getBoundingClientRect();
      await expect(parts.filter((part) => part.getBoundingClientRect().right > box.right + 1)).toEqual([]);
    }
  },
};

/** With an anchor there is no toolbar button: the other control opens the list, whose rows still select their subject. */
export const OpenedFromAnotherControl: StoryObj<typeof AnchoredHost> = {
  render: (args) => <AnchoredHost {...args} />,
  args: { issues: [STEP_ERROR], onSelect: fn() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: /^Flow check/ })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "No longer valid" }));
    const list = within(await within(document.body).findByRole("group", { name: "Problems found" }));
    await expect(list.getByText("Start a revision to correct it.")).toBeInTheDocument();
    await expect(list.queryByRole("button", { name: "Check again" })).not.toBeInTheDocument();
    await userEvent.click(list.getByRole("button", { name: /no failure path/ }));
    await expect(args.onSelect).toHaveBeenCalledWith("step-2");
  },
};
