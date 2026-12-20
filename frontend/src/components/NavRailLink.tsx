import { useId, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

import { useNavGroupActive } from "../hooks/useNavGroupActive";
import { isNavPathActive } from "../navigation/projectNav";
import { Tooltip } from "./Tooltip";

/**
 * One nav-rail row. A link with no `help` takes a tooltip only while the rail is collapsed to icons, because an
 * expanded link already shows its text label (`nav-label`); a link with `help` carries it as a tooltip in either state,
 * after the label while collapsed. `.nav-link` is `width: 100%` (theme.css) so the whole row is clickable and
 * highlighted.
 *
 * Exported so a Tier A module's `globalNavItems`/`standaloneWorkspaces` render functions (`modules/types.ts`) can
 * build visually consistent rail links: the module owns its UI and core only mounts it, as `orgAdminSections` does
 * for `OrgAdminPage.tsx`. It lives in its own file so `ProjectNavSection` can use it without a circular import
 * through `Layout`.
 */
export function NavRailLink({
  to, label, icon, exact = false, alsoActiveOn, alsoActiveOnPaths, railCollapsed, onNavigate, help,
}: {
  to: string;
  label: string;
  icon: ReactNode;
  exact?: boolean;
  /** Another route family that also marks this entry active (an entry that redirects to a per-record page). */
  alsoActiveOn?: RegExp;
  /** Routes that also mark this entry active: the pages of the other members of a page group. */
  alsoActiveOnPaths?: string[];
  railCollapsed: boolean;
  /** Called when the link is clicked — lets a popover hosting the link close itself. */
  onNavigate?: () => void;
  /** What the page holds; the link's tooltip and description. */
  help?: string;
}) {
  const location = useLocation();
  const bubbleId = useId();
  const active = isNavPathActive(location.pathname, to, exact, alsoActiveOnPaths) || (alsoActiveOn?.test(location.pathname) ?? false);
  useNavGroupActive(active);
  const link = (
    <Link
      to={to} className={`nav-link${active ? " active" : ""}`} aria-label={label} aria-describedby={help ? bubbleId : undefined}
      onClick={onNavigate}
    >
      {icon} <span className="nav-label">{label}</span>
    </Link>
  );
  if (help) {
    return <Tooltip label={railCollapsed ? `${label}\n${help}` : help} wrap bubbleId={bubbleId}>{link}</Tooltip>;
  }
  return railCollapsed ? <Tooltip label={label}>{link}</Tooltip> : link;
}
