import { ChevronDown, ChevronUp } from "lucide-react";
import { useId, type ReactNode } from "react";

import { useUiPreference } from "../hooks/useUiPreference";
import { Badge } from "./Badge";
import { FieldHelp } from "./FieldHelp";

/**
 * A section that can be collapsed to its title, remembering the choice per `sectionKey` in the user's
 * `ui_preferences` (`section_collapsed:<sectionKey>`) across visits and devices.
 *
 * `variant="card"` (default) draws its own `.card`, for top-level sections; `"plain"` draws only header and
 * children, for a subsection nested in a card (a card inside a card reads as heavy).
 *
 * The bar carries no summary, count or "changed" pill: what a section holds is read by opening it. The one exception is
 * `problem`, a danger pill that keeps the section open (toggle inert) while it holds something the person must see; its
 * text is part of the bar's accessible name, so the visible words are in the name.
 *
 * `collapsible={false}` draws a headed card with no toggle, for the only or every section of a page (style guide
 * Principle 1). `help` puts a `(?)` beside the heading, in the open and collapsed forms alike.
 */
export function CollapsibleSection({
  sectionKey,
  title,
  variant = "card",
  defaultCollapsed = false,
  problem,
  collapsible = true,
  help,
  children,
}: {
  sectionKey: string;
  title: ReactNode;
  variant?: "card" | "plain";
  defaultCollapsed?: boolean;
  /** Danger pill text for a problem inside the section; present: the section stays open and its toggle is inert. */
  problem?: string;
  /** False: a headed card with no toggle (default true). */
  collapsible?: boolean;
  /** Help text for a `(?)` beside the heading; `title` must then be a string. */
  help?: string;
  children: ReactNode;
}) {
  const [stored, setCollapsed] = useUiPreference<boolean>(`section_collapsed:${sectionKey}`, defaultCollapsed);
  const locked = problem !== undefined;
  const collapsed = locked ? false : stored;
  const toggle = () => { if (!locked) setCollapsed(!stored); };
  const contentId = useId();
  // Distinguishes this toggle's accessible name from a same-named control in its content (a "Change password"
  // section holding a "Change password" button), for assistive technology and role+name locators. A problem pill's
  // words are in the name because they are visible on the bar.
  const label = typeof title === "string" ? `${title}${problem ? ` ${problem}` : ""} section` : undefined;

  const heading =
    variant === "card" ? (
      <h2 style={{ margin: 0, fontSize: "1.1rem" }}>{title}</h2>
    ) : (
      <strong>{title}</strong>
    );
  // The help button sits in the toggle bar, so its clicks and keys must not also toggle the section.
  const helpButton = help && typeof title === "string" ? (
    <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      <FieldHelp label={title} help={help} />
    </span>
  ) : null;
  const header = problem || helpButton ? (
    <span className="row" style={{ gap: "var(--space-2)" }}>
      {heading}
      {helpButton}
      {problem && <Badge tone="danger">{problem}</Badge>}
    </span>
  ) : heading;

  if (!collapsible) {
    return (
      <div className={variant === "card" ? "card stack" : "stack"}>
        {header}
        <div className="stack">{children}</div>
      </div>
    );
  }

  if (collapsed) {
    // The whole collapsed bar is the click target (not just the title/arrow
    // text) — for `variant="card"` that means the entire card, padding
    // included, since a collapsed section visually reads as one solid bar.
    return (
      <div
        className={variant === "card" ? "card row" : "row"}
        style={{ justifyContent: "space-between", cursor: "pointer" }}
        role="button"
        tabIndex={0}
        onClick={toggle}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            toggle();
          }
        }}
        aria-expanded={false}
        aria-label={label}
      >
        {header}
        <ChevronDown size={16} />
      </div>
    );
  }

  return (
    <div className={variant === "card" ? "card stack" : "stack"}>
      {/* `role="button"` on a <div>, not a <button>: `title` is any ReactNode and a caller nests a real <button>
          (ToggleSwitch) in it, and a <button> inside a <button> is invalid HTML. Mirrors the collapsed branch above. */}
      <div
        onClick={toggle}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            toggle();
          }
        }}
        role="button"
        tabIndex={0}
        className="row"
        style={{
          justifyContent: "space-between",
          cursor: "pointer",
          width: "100%",
          textAlign: "left",
          color: "inherit",
        }}
        aria-expanded={true}
        aria-controls={contentId}
        aria-disabled={locked || undefined}
        aria-label={label}
      >
        {header}
        <ChevronUp size={16} />
      </div>
      <div id={contentId} className="stack">{children}</div>
    </div>
  );
}
