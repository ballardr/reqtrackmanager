/**
 * Module: components/RequiredByBadge
 *
 * Marks a group whose access something requires of the project (`services.managed_grants`): the project cannot delete it
 * or change the roles it was given. The badge's tooltip names what requires it.
 *
 * Dependencies: `Badge`, `Tooltip`.
 */
import { useStrings } from "../context/TerminologyContext";
import { Badge } from "./Badge";
import { Tooltip } from "./Tooltip";

/**
 * @param sources The names of what requires the group; nothing is drawn when empty.
 */
export function RequiredByBadge({ sources }: { sources: string[] | undefined }) {
  const strings = useStrings();
  if (!sources || sources.length === 0) return null;
  return (
    <Tooltip label={strings.admin.requiredGroupTooltip(sources.join(", "))} wrap>
      {/* Focusable so the tooltip is reachable by keyboard and touch. */}
      <span tabIndex={0} style={{ display: "inline-flex" }}>
        <Badge>{strings.admin.requiredGroupBadge}</Badge>
      </span>
    </Tooltip>
  );
}
