/**
 * Module: components/PageTitle
 *
 * The title of a page scoped to one organisation, project or standard: the name as the page heading, a slot for the
 * quick-switch chevron (`EntitySwitcher`), an optional badge, a subtitle line and the page's actions at the right
 * edge (docs/ux-style-guide.md, "Pattern: navigation controls"). A record page uses `RecordHeader`, whose
 * `titleAddon` slot plays the same part.
 *
 * Design decisions:
 * - One component draws the name and the switcher, so the chevron sits in the same place on every page, and a page
 *   never builds its own heading row.
 * - The name is user text: it wraps inside its own column (`min-width: 0`, `overflow-wrap: anywhere`) and never pushes
 *   the actions off the row; the actions wrap below the name when the window is narrow.
 *
 * External dependencies: none beyond React; callers pass the switcher and actions as elements.
 */
import type { ReactNode } from "react";

/**
 * @param title The entity's name.
 * @param switcher The quick-switch control drawn after the name (an `EntitySwitcher`).
 * @param badge A pill drawn after the name (the Template marker).
 * @param subtitle A muted line under the name.
 * @param actions The page's actions, at the right edge of the title row.
 * @param headingLevel `h1` (default) for a page; `h3` for a view inside a page that already has headings.
 */
export function PageTitle({
  title,
  switcher,
  badge,
  subtitle,
  actions,
  headingLevel = "h1",
}: {
  title: ReactNode;
  switcher?: ReactNode;
  badge?: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  headingLevel?: "h1" | "h2" | "h3";
}) {
  const Heading = headingLevel;
  return (
    <div className="stack page-title" style={{ gap: "0.15rem" }}>
      <div className="row page-title__row">
        <Heading className="page-title__heading">{title}</Heading>
        {badge}
        {switcher}
        {actions && <div className="row page-title__actions">{actions}</div>}
      </div>
      {subtitle && <p className="text-muted" style={{ margin: 0 }}>{subtitle}</p>}
    </div>
  );
}
