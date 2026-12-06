/**
 * Module: modules/architecture/SelectionCard
 *
 * The "Selection" card of both diagram editors, with the diagram's comments beside what is selected.
 *
 * Responsibilities:
 * - Draw the card (`DetailCard`, titled by what is selected) and, when the page gives it a comments panel, a Properties
 *   and Comments tab strip (the shared `Tabs`) whose Comments tab carries the diagram's comment count.
 * - Show Properties again whenever a different item is selected on the drawing, so a click is always answered by that item.
 *
 * Design decisions:
 * - The comments are the diagram's own thread, not the selected item's: the card only hosts it, so there is one copy of
 *   the thread and no state of its own beyond the chosen tab.
 * - Without a comments panel the card is the plain `DetailCard` (a page that has no thread keeps its old shape).
 */
import { useState, type KeyboardEventHandler, type ReactNode } from "react";

import { DetailCard } from "../../components/DetailCard";
import type { GraphCanvasSelection } from "../../components/GraphCanvas";
import { Tabs, tabPanelProps } from "../../components/Tabs";
import { useStrings } from "../../context/TerminologyContext";

type CardTab = "properties" | "comments";

/** What a page hands the card to show the diagram's comments. */
export interface SelectionComments {
  /** The number of comments on the diagram, shown on the tab. */
  count: number;
  /** The thread (`DiagramCommentsPanel`), drawn without a card of its own. */
  panel: ReactNode;
}

/**
 * @param selection What is selected on the drawing; choosing a different item returns the card to Properties.
 * @param title The heading while Properties is shown (what is selected); Comments is headed "Selection".
 * @param maxHeight The tallest the card may be; the content scrolls inside beyond that.
 * @param onKeyDown Hears key presses bubbling up from the card's controls.
 * @param comments The diagram's comments; absent, the card has no tabs.
 * @param children The Properties content.
 */
export function SelectionCard({
  selection, title, maxHeight, onKeyDown, comments, children,
}: {
  selection: GraphCanvasSelection | null;
  title?: string;
  maxHeight?: number;
  onKeyDown?: KeyboardEventHandler<HTMLElement>;
  comments?: SelectionComments;
  children: ReactNode;
}) {
  const text = useStrings().canvasComments;
  const [tab, setTab] = useState<CardTab>("properties");
  const key = selection ? `${selection.kind}:${selection.id}` : null;
  const [seen, setSeen] = useState(key);
  // A new selection is answered with its own details; clearing the selection leaves the person where they were.
  if (seen !== key) {
    setSeen(key);
    if (key !== null && tab !== "properties") setTab("properties");
  }
  if (!comments) {
    return <DetailCard heading="Selection" title={title} maxHeight={maxHeight} onKeyDown={onKeyDown}>{children}</DetailCard>;
  }
  return (
    <DetailCard heading="Selection" title={tab === "properties" ? title : undefined} maxHeight={maxHeight} onKeyDown={onKeyDown}>
      <Tabs
        idPrefix="selection-card" active={tab} onChange={setTab}
        tabs={[
          { key: "properties", label: text.selectionProperties },
          { key: "comments", label: text.selectionComments(comments.count) },
        ]}
      />
      <div className="stack" {...tabPanelProps("selection-card", tab)}>
        {tab === "properties" ? children : comments.panel}
      </div>
    </DetailCard>
  );
}
