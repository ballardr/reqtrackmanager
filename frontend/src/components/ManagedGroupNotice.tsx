/**
 * Module: components/ManagedGroupNotice
 *
 * The warning shown wherever a role is granted to a group that has managers: managers may add anyone to the group,
 * so a role given to it reaches whoever they add. It informs a security-relevant choice, so it stays visible rather
 * than in a tooltip.
 *
 * Responsibilities: draw nothing for a group with no managers; otherwise one warning line, or a warning badge with
 * the same sentence as its tooltip where a table cell has room for a few words only.
 *
 * Dependencies: `InlineMessage`, `Badge`, `Tooltip`.
 */
import { useStrings } from "../context/TerminologyContext";
import { Badge } from "./Badge";
import { InlineMessage } from "./InlineMessage";
import { Tooltip } from "./Tooltip";

/**
 * @param count The group's `manager_count`.
 * @param compact Draw a badge ("2 managers") with the full sentence in its tooltip, for a table cell.
 */
export function ManagedGroupNotice({ count, compact = false }: { count: number; compact?: boolean }) {
  const strings = useStrings();
  if (count <= 0) return null;
  const sentence = strings.groupManagers.notice(count);
  if (compact) {
    return (
      <Tooltip label={sentence} style={{ flex: "none" }}>
        <Badge tone="warning">{strings.groupManagers.noticeShort(count)}</Badge>
      </Tooltip>
    );
  }
  return <InlineMessage tone="warning">{sentence}</InlineMessage>;
}
