/**
 * Module: components/BackLink
 *
 * The one control that leads back to the list or page a view belongs to: a text link reading "← {destination}". Used by
 * `RecordHeader`, the version view of a Compliance standard, the diagram selection panel, the organisation
 * administration error states and the sign-in pages (docs/ux-style-guide.md, "Pattern: navigation controls").
 *
 * Design decisions:
 * - The label is the destination's name ("Pain Points", "Sign in"), never "Back" or the current record; the link draws
 *   the arrow, so a caller never types it. A name the project or organisation gave the destination's navigation entry
 *   replaces the label (`useNavLabelOverride`).
 * - A destination address returns to the list as it was left: the saved filters and scroll position (`listBackTarget`).
 *   A view that switches between its own states passes `onClick` instead and is drawn as a link-styled button.
 * - It is a navigation control only. The previous step of a multi-step dialog is an ordinary "Back" button.
 *
 * External dependencies: react-router `Link`, `useNavLabelOverride`, `listBackTarget`.
 */
import { Link } from "react-router-dom";

import { useNavLabelOverride } from "../context/NavLabelValue";
import { listBackTarget } from "../hooks/useListPosition";

/** Leading arrow of the link; drawn here so every back control reads the same. */
const BACK_ARROW = "← ";

/**
 * @param to Address of the destination (a list path, with its own query when it needs one).
 * @param onClick Handler for a view that switches itself instead of navigating; used when `to` is absent.
 * @param label The destination's name, without an arrow.
 */
export function BackLink(
  { to, onClick, label }: { label: string } & ({ to: string; onClick?: undefined } | { to?: undefined; onClick: () => void }),
) {
  const named = useNavLabelOverride(to);
  if (to !== undefined) {
    return <Link className="back-link" {...listBackTarget(to)}>{BACK_ARROW}{named ?? label}</Link>;
  }
  return <button type="button" className="link-button back-link" onClick={onClick}>{BACK_ARROW}{label}</button>;
}
