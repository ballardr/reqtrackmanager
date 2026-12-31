import { ChevronDown, ChevronUp } from "lucide-react";
import { useId, useState, type KeyboardEvent, type ReactNode } from "react";

import { useUiPreference } from "../hooks/useUiPreference";
import { Badge } from "./Badge";
import { FieldHelp } from "./FieldHelp";
import { HeadingActionsProvider, SaveSlotProvider } from "./headingActions";

/** The properties of a {@link CollapsibleSection}. */
interface CollapsibleSectionProps {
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
  /** True: the open bar has a place for the section's Add control (see `InHeading`) and for a settings group's Save. */
  headingActions?: boolean;
  children: ReactNode;
}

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
 * A bar with a `(?)` or `headingActions` keeps both beside the toggle, never inside it (a control inside a button cannot be
 * operated by assistive technology); a pointer press anywhere on the bar still toggles, the keyboard uses the toggle.
 * `headingActions` offers a place in the open bar's heading row for the one Add control of a list in the section
 * (`InHeading`, `DefinitionList addInHeading`) and for the Save of a settings group (`SettingsForm`); a bar with a `(?)`
 * and a card with no toggle always have the place for Save. A closed section shows no actions.
 *
 * `collapsible={false}` draws a headed card with no toggle, for the only or every section of a page (style guide
 * Principle 1); the card is a region named by its heading. `help` puts a `(?)` beside the heading, in the open and collapsed forms alike.
 */
export function CollapsibleSection(props: CollapsibleSectionProps) {
  return props.collapsible === false ? <Section {...props} /> : <RememberedSection {...props} />;
}

/** A section a person can fold; the state is stored per `sectionKey`. A section with no toggle has no state to read. */
function RememberedSection(props: CollapsibleSectionProps) {
  const [stored, setCollapsed] = useUiPreference<boolean>(`section_collapsed:${props.sectionKey}`, props.defaultCollapsed ?? false);
  return <Section {...props} stored={stored} setCollapsed={setCollapsed} />;
}

/** Draws the section in the given fold state. */
function Section({
  title,
  variant = "card",
  problem,
  collapsible = true,
  help,
  headingActions = false,
  children,
  stored = false,
  setCollapsed,
}: CollapsibleSectionProps & { stored?: boolean; setCollapsed?: (collapsed: boolean) => void }) {
  const [actionsTarget, setActionsTarget] = useState<HTMLElement | null>(null);
  const locked = problem !== undefined;
  const collapsed = locked ? false : stored;
  const toggle = () => { if (!locked) setCollapsed?.(!stored); };
  const contentId = useId();
  const headingId = useId();
  // Distinguishes this toggle's accessible name from a same-named control in its content (a "Change password"
  // section holding a "Change password" button), for assistive technology and role+name locators. A problem pill's
  // words are in the name because they are visible on the bar.
  const label = typeof title === "string" ? `${title}${problem ? ` ${problem}` : ""} section` : undefined;

  const heading =
    variant === "card" ? (
      <h2 id={headingId} style={{ margin: 0, fontSize: "1.1rem" }}>{title}</h2>
    ) : (
      <strong id={headingId}>{title}</strong>
    );
  // The help button is beside the toggle on a bar that also toggles with a press, so its clicks and keys must not toggle it.
  const helpButton = help && typeof title === "string" ? (
    <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      <FieldHelp label={title} help={help} />
    </span>
  ) : null;
  const header = problem ? (
    <span className="row" style={{ gap: "var(--space-2)" }}>
      {heading}
      <Badge tone="danger">{problem}</Badge>
    </span>
  ) : heading;

  // Without a toggle the controls wrap on a narrow screen; beside one they stay on the toggle's line.
  const actionsPlace = (
    <span
      ref={setActionsTarget} className="row save-slot"
      style={collapsible ? { flex: "none", gap: "var(--space-2)", flexWrap: "nowrap" } : { gap: "var(--space-2)", justifyContent: "flex-end" }}
    />
  );
  const inSlots = (content: ReactNode) => (
    <SaveSlotProvider target={actionsTarget}>
      {headingActions ? <HeadingActionsProvider target={actionsTarget}>{content}</HeadingActionsProvider> : content}
    </SaveSlotProvider>
  );

  if (!collapsible) {
    return (
      <section className={variant === "card" ? "card stack" : "stack"} aria-labelledby={headingId}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <span className="row" style={{ gap: "var(--space-2)", minWidth: 0 }}>{header}{helpButton}</span>
          {actionsPlace}
        </div>
        <div className="stack">{inSlots(children)}</div>
      </section>
    );
  }

  const toggleKeys = (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      toggle();
    }
  };

  if (helpButton !== null || headingActions) {
    // The (?) and the actions are beside the toggle, not inside it: a control inside a button is not operable by assistive
    // technology. A press anywhere on the bar still toggles with the pointer; the keyboard uses the toggle.
    const expanded = !collapsed;
    return (
      <div className={variant === "card" ? (expanded ? "card stack" : "card") : (expanded ? "stack" : undefined)}>
        <div className="row" onClick={toggle} style={{ justifyContent: "space-between", flexWrap: "nowrap", width: "100%", cursor: "pointer" }}>
          <div className="row" style={{ flex: "1 1 auto", minWidth: 0, gap: "var(--space-2)", flexWrap: "nowrap" }}>
            <div
              onKeyDown={toggleKeys} role="button" tabIndex={0} className="row" style={{ textAlign: "left", color: "inherit" }}
              aria-expanded={expanded} aria-controls={expanded ? contentId : undefined} aria-disabled={locked || undefined} aria-label={label}
            >
              {heading}
              {problem && <Badge tone="danger">{problem}</Badge>}
            </div>
            {helpButton}
          </div>
          {expanded && actionsPlace}
          {expanded ? <ChevronUp size={16} style={{ flex: "none" }} /> : <ChevronDown size={16} style={{ flex: "none" }} />}
        </div>
        {expanded && (
          <div id={contentId} className="stack">
            {inSlots(children)}
          </div>
        )}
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
      <div id={contentId} className="stack"><SaveSlotProvider target={undefined}>{children}</SaveSlotProvider></div>
    </div>
  );
}
