/**
 * Module: components/MemberNameCell
 *
 * The Name cell of a project member row: the display name, the handle in muted text beside it while the organisation
 * shows handles, and the Service badge for a service user. Shared by the managers' members table
 * (`ProjectMembersTable`) and the read-only member list (`ProjectMemberRolesTable`) so both name a person the same way.
 */
import { ServiceBadge } from "./ServiceBadge";

/**
 * @param displayName The member's display name.
 * @param handle Their handle without the `@`, or null/undefined while handles are hidden.
 * @param isServiceAccount Whether the member is a service user.
 */
export function MemberNameCell({
  displayName, handle, isServiceAccount = false,
}: { displayName: string; handle?: string | null; isServiceAccount?: boolean }) {
  const handleText = handle ? <span className="text-muted">@{handle}</span> : null;
  if (isServiceAccount) {
    return (
      <span className="row" style={{ gap: "var(--space-2)", alignItems: "center" }}>
        {displayName}
        {handleText}
        <ServiceBadge />
      </span>
    );
  }
  if (handleText) {
    return (
      <span className="row" style={{ gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
        {displayName}
        {handleText}
      </span>
    );
  }
  return <>{displayName}</>;
}
