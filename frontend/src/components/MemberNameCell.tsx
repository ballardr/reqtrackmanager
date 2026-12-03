/**
 * Module: components/MemberNameCell
 *
 * The Name cell of a project member row: the display name, the handle in muted text beside it while the organisation
 * shows handles, and the Service badge for a service user. Shared by the managers' members table
 * (`ProjectMembersTable`) and the read-only member list (`ProjectMemberRolesTable`) so both name a person the same way.
 */
import { PersonHoverCard } from "./PersonHoverCard";
import { ServiceBadge } from "./ServiceBadge";

/**
 * @param userId The member, whose hover card the name opens (the name is plain text without it).
 * @param displayName The member's display name.
 * @param handle Their handle without the `@`, or null/undefined while handles are hidden.
 * @param isServiceAccount Whether the member is a service user.
 */
export function MemberNameCell({
  userId, displayName, handle, isServiceAccount = false,
}: { userId?: string; displayName: string; handle?: string | null; isServiceAccount?: boolean }) {
  const handleText = handle ? <span className="text-muted">@{handle}</span> : null;
  if (!isServiceAccount && !handleText && !userId) return <>{displayName}</>;
  const row = (
    <>
      {displayName}
      {handleText}
      {isServiceAccount && <ServiceBadge />}
    </>
  );
  const style = { gap: "var(--space-2)", alignItems: "center" } as const;
  if (!userId) return <span className="row" style={style}>{row}</span>;
  return <PersonHoverCard userId={userId} name={displayName} className="row person-trigger" style={style}>{row}</PersonHoverCard>;
}
