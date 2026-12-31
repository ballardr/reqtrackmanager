/**
 * Module: components/Tabs
 *
 * The one tab strip of the product (style guide "Pattern: Tabs").
 *
 * Responsibilities:
 * - Draw the tab buttons on one line, with the WAI-ARIA tablist semantics and keyboard moves.
 * - Scroll the line sideways when the tabs do not fit, with an arrow and a fade at each edge that has hidden tabs.
 * - Keep the selected tab wholly visible, clear of the arrows, until the person scrolls the line away from it.
 *
 * Design decisions: the arrows are pointer aids outside the tablist and out of the Tab order, because the arrow keys
 * already reach every tab. Only the strip is ever scrolled, never the page.
 *
 * Dependencies: `Tooltip`, the `ResizeObserver` of the browser.
 */
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useCallback, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";

import { useStrings } from "../context/TerminologyContext";
import { Tooltip } from "./Tooltip";

/** Width each edge arrow covers, which a revealed tab stays clear of; matches `.tabs-scroll` in theme.css. */
const ARROW_PX = 48;
/** Share of the visible width one press of an arrow moves. */
const PAGE_SHARE = 0.75;

export interface TabDef<K extends string> {
  key: K;
  label: string;
}

/**
 * A shared, accessible horizontal tab bar following the WAI-ARIA APG "Tabs" pattern with automatic activation (arrow
 * keys both move focus and switch the active tab, as a click does).
 *
 * Renders only the tab strip, on one line at any width. Pair each panel's wrapper element with `tabPanelProps(idPrefix, key)` so the
 * tablist/tabpanel relationship (`aria-controls`/`aria-labelledby`) is wired up; `idPrefix` must be the same stable
 * string passed to both.
 */
export function Tabs<K extends string>({
  idPrefix,
  tabs,
  active,
  onChange,
}: {
  idPrefix: string;
  tabs: TabDef<K>[];
  active: K;
  onChange: (key: K) => void;
}) {
  // Every tab button is always rendered (only its panel is conditional), so the target of an arrow-key move exists in the
  // DOM and a direct ref `focus()` is synchronous.
  const buttonRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const strings = useStrings();
  const listRef = useRef<HTMLDivElement>(null);
  const [hidden, setHidden] = useState({ start: false, end: false });
  const activeIndex = tabs.findIndex((tb) => tb.key === active);
  // Changes when a tab is added, removed or relabelled, each of which can change what fits.
  const signature = tabs.map((tb) => tb.label).join("\n");

  /** True once the person has scrolled the selected tab out of view: a resize (content loading, a scroll bar appearing) must
   * then leave the line where they put it. Choosing a tab ends it. */
  const browsing = useRef(false);

  /** Whether any of the selected tab is outside the visible line. */
  const activeIsHidden = useCallback(() => {
    const list = listRef.current;
    const tab = buttonRefs.current[activeIndex];
    if (!list || !tab) return false;
    const box = list.getBoundingClientRect();
    const rect = tab.getBoundingClientRect();
    return rect.left < box.left - 1 || rect.right > box.right + 1;
  }, [activeIndex]);

  /** Records which edges have tabs beyond them. */
  const measure = useCallback(() => {
    const list = listRef.current;
    if (!list) return;
    const start = list.scrollLeft > 1;
    const end = list.scrollLeft + list.clientWidth < list.scrollWidth - 1;
    setHidden((was) => (was.start === start && was.end === end ? was : { start, end }));
  }, []);

  /** Scrolls the strip by as little as shows the selected tab clear of both arrows. */
  const revealActive = useCallback(() => {
    const list = listRef.current;
    const tab = buttonRefs.current[activeIndex];
    if (!list || !tab) return;
    const box = list.getBoundingClientRect();
    const rect = tab.getBoundingClientRect();
    const before = rect.left - (box.left + (activeIndex > 0 ? ARROW_PX : 0));
    const after = rect.right - (box.right - (activeIndex < tabs.length - 1 ? ARROW_PX : 0));
    if (before < 0) list.scrollLeft += before;
    else if (after > 0) list.scrollLeft += Math.min(after, before);
  }, [activeIndex, tabs.length]);

  useLayoutEffect(() => {
    const list = listRef.current;
    if (!list) return undefined;
    const update = () => {
      if (!browsing.current) revealActive();
      measure();
    };
    browsing.current = false;
    update();
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(update);
    observer.observe(list);
    buttonRefs.current.forEach((button) => button && observer.observe(button));
    return () => observer.disconnect();
  }, [measure, revealActive, signature]);

  /** Moves the strip most of its width towards one edge. */
  function scrollTowards(direction: -1 | 1) {
    const list = listRef.current;
    if (!list) return;
    startBrowsing();
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    list.scrollBy({ left: direction * list.clientWidth * PAGE_SHARE, behavior: still ? "auto" : "smooth" });
  }

  /** Notes that the person is moving the line; a scroll the strip makes itself never counts. */
  function startBrowsing() {
    browsing.current = true;
  }

  /** Ends it when the line comes to rest with the selected tab in view. */
  function settle() {
    if (browsing.current) browsing.current = activeIsHidden();
  }

  function arrow(side: "start" | "end") {
    const label = side === "start" ? strings.common.earlierTabs : strings.common.laterTabs;
    const Icon = side === "start" ? ChevronLeft : ChevronRight;
    return (
      <Tooltip label={label} className={`tabs-edge tabs-edge--${side}`}>
        <button type="button" className="tabs-scroll" tabIndex={-1} aria-label={label} onClick={() => scrollTowards(side === "start" ? -1 : 1)}>
          <Icon size={16} aria-hidden="true" />
        </button>
      </Tooltip>
    );
  }

  function handleKeyDown(e: KeyboardEvent<HTMLButtonElement>, index: number) {
    let nextIndex: number | null = null;
    if (e.key === "ArrowRight") nextIndex = (index + 1) % tabs.length;
    else if (e.key === "ArrowLeft") nextIndex = (index - 1 + tabs.length) % tabs.length;
    else if (e.key === "Home") nextIndex = 0;
    else if (e.key === "End") nextIndex = tabs.length - 1;
    if (nextIndex === null) return;
    e.preventDefault();
    onChange(tabs[nextIndex].key);
    buttonRefs.current[nextIndex]?.focus();
  }

  return (
    <div className="tabs">
      <div
        ref={listRef} className="tabs-list" role="tablist" onScroll={measure} onScrollEnd={settle}
        onWheel={startBrowsing} onTouchMove={startBrowsing}
      >
        {tabs.map((tb, i) => (
          <button
            key={tb.key}
            ref={(el) => {
              buttonRefs.current[i] = el;
            }}
            id={tabId(idPrefix, tb.key)}
            type="button"
            role="tab"
            aria-selected={active === tb.key}
            aria-controls={panelId(idPrefix, tb.key)}
            tabIndex={active === tb.key ? 0 : -1}
            className={`tabs-tab ${active === tb.key ? "tabs-tab--active" : ""}`}
            onClick={() => onChange(tb.key)}
            onKeyDown={(e) => handleKeyDown(e, i)}
          >
            {tb.label}
          </button>
        ))}
      </div>
      {hidden.start && arrow("start")}
      {hidden.end && arrow("end")}
    </div>
  );
}

/** Spread onto each tab panel's own wrapper element — the other half of
 * the `Tabs`/`tabPanelProps` pair, sharing the same `idPrefix`. */
export function tabPanelProps(idPrefix: string, key: string) {
  return {
    id: panelId(idPrefix, key),
    role: "tabpanel" as const,
    "aria-labelledby": tabId(idPrefix, key),
    tabIndex: 0,
  };
}

function tabId(idPrefix: string, key: string): string {
  return `${idPrefix}-tab-${key}`;
}

function panelId(idPrefix: string, key: string): string {
  return `${idPrefix}-panel-${key}`;
}
