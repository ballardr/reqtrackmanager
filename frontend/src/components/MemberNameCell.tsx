/**
 * Module: components/MemberNameCell
 *
 * The Name cell of a project member row: the display name (its hover card opens on hover or focus) and the Service badge
 * for a service user on a wrapping row under the name. The handle is not drawn here: the table already holds the email, roles
 * and source, and the handle is on the hover card. Used by `ProjectMembersTable` for both the managers' list and the read-only
 * list, so both name a person the same way.
 */
import { BadgeList } from "./BadgeList";
import { CellText } from "./CellText";
import { PersonHoverCard } from "./PersonHoverCard";
import { ServiceBadge } from "./ServiceBadge";

/**
 * @param userId The member, whose hover card the name opens (the name is plain text without it).
 * @param displayName The member's display name.
 * @param isServiceAccount Whether the member is a service user.
 */
export function MemberNameCell({
  userId, displayName, isServiceAccount = false,
}: { userId?: string; displayName: string; isServiceAccount?: boolean }) {
  if (!isServiceAccount && !userId) return <>{displayName}</>;
  const nameStyle = { alignItems: "center", flexWrap: "nowrap", minWidth: 0 } as const;
  const name = <CellText lines={2}>{displayName}</CellText>;
  const nameLine = userId
    ? <PersonHoverCard userId={userId} name={displayName} className="row person-trigger" style={nameStyle}>{name}</PersonHoverCard>
    : <span className="row" style={nameStyle}>{name}</span>;
  if (!isServiceAccount) return nameLine;
  return (
    <div className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
      {nameLine}
      <BadgeList><ServiceBadge /></BadgeList>
    </div>
  );
}
