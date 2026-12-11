import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { expectStressStable, STRESS_TEXT } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { ItemRow } from "./ItemRow";
import { TreeRow, TreeRowDetails } from "./TreeRow";
import { treeGuides } from "./treeGuides";

interface Node {
  id: string;
  name: string;
  depth: number;
  children: number;
}

const nodes = (long: boolean): Node[] => [
  { id: "a", name: long ? STRESS_TEXT.name : "Examine", depth: 0, children: 2 },
  { id: "b", name: long ? STRESS_TEXT.word : "Take a sample", depth: 1, children: 0 },
  { id: "c", name: "Label", depth: 1, children: 1 },
  { id: "d", name: long ? STRESS_TEXT.name : "Seal", depth: 2, children: 0 },
  { id: "e", name: "Report", depth: 0, children: 0 },
];

/** Rows of a tree in a list: a parent that folds, a child with a child of its own and a leaf at the root. */
function Tree({ long = false, details = false }: { long?: boolean; details?: boolean }) {
  const [folded, setFolded] = useState<ReadonlySet<string>>(new Set());
  const rows: Node[] = [];
  let hiddenBelow: number | null = null;
  for (const n of nodes(long)) {
    if (hiddenBelow !== null && n.depth > hiddenBelow) continue;
    hiddenBelow = folded.has(n.id) ? n.depth : null;
    rows.push(n);
  }
  const guides = treeGuides(rows.map((n) => n.depth));
  return (
    <ul style={{ listStyle: "none", margin: 0, padding: 0, width: 420, ["--tree-pad-y" as string]: "var(--space-2)" }}>
      {rows.map((n, i) => (
        <li key={n.id}>
          <div className="tree-host">
            <ItemRow as="div" align="start" data-stress-row actions={<button type="button" className="btn btn-sm" aria-label={`Actions for ${n.name}`}>…</button>}>
              <TreeRow
                depth={n.depth} guides={guides[i]} hasChildren={n.children > 0} expanded={!folded.has(n.id)} name={n.name}
                onToggle={() => setFolded((f) => { const next = new Set(f); if (next.has(n.id)) next.delete(n.id); else next.add(n.id); return next; })}
              >
                <span>{n.name}</span>
              </TreeRow>
            </ItemRow>
          </div>
          {details && n.id === "c" && (
            <div className="tree-host">
              <TreeRowDetails depth={n.depth} guides={guides[i]} childrenBelow={!folded.has("c")}><p>Details of {n.name}</p></TreeRowDetails>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Rows of fields of different heights: a child's branch and the end of the last child's line are placed by the row's own layout. */
function FieldTree() {
  const rows = [
    { id: "p", name: "Clinic", depth: 0, children: 3, height: 36 },
    { id: "a", name: "Nurse", depth: 1, children: 0, height: 36 },
    { id: "b", name: "Doctor", depth: 1, children: 0, height: 64 },
    { id: "c", name: "Technician", depth: 1, children: 0, height: 36 },
    { id: "d", name: "Laboratory", depth: 0, children: 0, height: 36 },
  ];
  const guides = treeGuides(rows.map((n) => n.depth));
  return (
    <ul style={{ listStyle: "none", margin: 0, padding: 0, width: 420, ["--tree-pad-y" as string]: "var(--space-1)" }}>
      {rows.map((n, i) => (
        <li key={n.id}>
          <div className="tree-host">
            <ItemRow
              as="div" data-stress-row actionsFollowContent
              actions={<button type="button" className="btn btn-sm" aria-label={`Actions for ${n.name}`}>…</button>}
            >
              <TreeRow align="field" depth={n.depth} guides={guides[i]} hasChildren={n.children > 0} expanded name={n.name} onToggle={() => undefined}>
                <input aria-label={`${n.name} name`} defaultValue={n.name} style={{ boxSizing: "border-box", height: n.height, width: "calc(200px - var(--tree-depth, 0) * var(--tree-indent))" }} />
              </TreeRow>
            </ItemRow>
          </div>
        </li>
      ))}
    </ul>
  );
}

/** The one row of a tree in a list or table cell: guide lines from the chevron to the last child's elbow, a plain chevron. */
const meta: Meta<typeof Tree> = { title: "Components/TreeRow", component: Tree };
export default meta;

type Story = StoryObj<typeof Tree>;

const centre = (e: Element) => e.getBoundingClientRect().left + e.getBoundingClientRect().width / 2;

/** A parent's line starts at its chevron's foot, in line with its centre, and the last child's branch ends it. */
export const LineReachesTheChevronAndEndsAtTheLastChild: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const items = canvas.getAllByRole("listitem");
    const chevron = canvas.getByRole("button", { name: "Collapse Examine" });
    const stem = items[0].querySelector(".tree-row__stem")!;
    const box = chevron.getBoundingClientRect();
    await expect(stem.getBoundingClientRect().top).toBeGreaterThan(box.top + box.height / 2);
    await expect(stem.getBoundingClientRect().top).toBeLessThanOrEqual(box.bottom + 1);
    await expect(Math.abs(centre(stem) - centre(chevron))).toBeLessThan(1.5);
    await expect(items[1].querySelector(".tree-row__line")).not.toHaveClass("tree-row__line--end");
    await expect(items[1].querySelector(".tree-row__line")).toHaveClass("tree-row__line--leaf");
    // The second child has a child of its own: its line goes on, and the grandchild draws only its own level.
    await expect(items[2].querySelector(".tree-row__line")).toHaveClass("tree-row__line--end");
    await expect(items[2].querySelector(".tree-row__stem")).not.toBeNull();
    await expect(items[3].querySelectorAll(".tree-row__line")).toHaveLength(1);
    await expect(items[3].querySelector(".tree-row__line")).toHaveClass("tree-row__line--end");
    await expect(items[4].querySelector(".tree-row__line")).toBeNull();
  },
};

/** The chevron is plain, folds and unfolds by mouse and keyboard and keeps its name; folding removes the line. */
export const FoldsByMouseAndKeyboard: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const chevron = canvas.getByRole("button", { name: "Collapse Examine" });
    await expect(getComputedStyle(chevron).borderTopStyle).toBe("none");
    await userEvent.click(chevron);
    await expect(canvas.queryByText("Take a sample")).not.toBeInTheDocument();
    const closed = canvas.getByRole("button", { name: "Expand Examine" });
    await expect(closed).toHaveAttribute("aria-expanded", "false");
    await expect(canvasElement.querySelector(".tree-row__stem")).toBeNull();
    closed.focus();
    await userEvent.keyboard(" ");
    await expect(canvas.getByText("Take a sample")).toBeInTheDocument();
  },
};

/** A panel under a row keeps the lines that pass behind it unbroken. */
export const LinesPassBehindADetailsPanel: Story = {
  args: { details: true },
  play: async ({ canvasElement }) => {
    const panel = within(canvasElement).getByText("Details of Label").closest(".tree-row--details")!;
    await expect(panel.querySelector(".tree-row__stem--through")).not.toBeNull();
    await expect(panel.querySelectorAll(".tree-row__line")).toHaveLength(0);
  },
};

/**
 * In a row of fields every branch meets the middle of its field, whatever the field's height, and the line of the last
 * child ends on its branch instead of running past it; the row's actions follow the field.
 */
export const BranchesMeetTheMiddleOfFieldRowsAndTheLastLineStops: Story = {
  render: () => <FieldTree />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const items = canvas.getAllByRole("listitem");
    for (const item of items.slice(1, 4)) {
      const line = item.querySelector(".tree-row__line")!;
      const field = item.querySelector("input")!.getBoundingClientRect();
      const lineBox = line.getBoundingClientRect();
      const branchY = lineBox.top + parseFloat(getComputedStyle(line, "::after").top) + 0.5;
      await expect(Math.abs(branchY - (field.top + field.height / 2))).toBeLessThan(1.5);
      if (line.classList.contains("tree-row__line--end")) await expect(lineBox.bottom - branchY).toBeLessThan(1.5);
    }
    await expect(items[3].querySelector(".tree-row__line")).toHaveClass("tree-row__line--end");
    for (const item of items) {
      const field = item.querySelector("input")!.getBoundingClientRect();
      const actions = within(item as HTMLElement).getByRole("button", { name: /^Actions for/ }).getBoundingClientRect();
      await expect(actions.left - field.right).toBeGreaterThanOrEqual(0);
      await expect(actions.left - field.right).toBeLessThan(16);
    }
  },
};

/** Rows of fields of any height keep their lines, branches and actions with long text in every cell. */
export const LongTextInFieldRows: Story = {
  render: () => <TextStress width={420} render={() => <FieldTree />} />,
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

export const LongText: Story = {
  render: () => <TextStress width={420} render={(long) => <Tree long={long} />} />,
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
