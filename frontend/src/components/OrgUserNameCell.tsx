/**
 * Module: components/OrgUserNameCell
 *
 * The Name cell of the organisation Users list: the display name, and for a service user the Service label and its
 * access-review flags on a wrapping row under the name. A service user's name is a button that opens its dialog (tokens, lifecycle); a person's name
 * opens a person's hover card.
 *
 * Design decisions:
 * - The name is `CellText` on a line of its own, so a long name never shares a line with a badge and the badges wrap
 *   under it instead of squeezing it.
 * - The button uses the table's shared row-trigger style, so it reads like every other row that opens something.
 */
import type { OrgUser } from "../api/types";
import { CellText } from "./CellText";
import { PersonHoverCard } from "./PersonHoverCard";
import { ServiceBadge } from "./ServiceBadge";
import { ServiceUserFlags } from "./ServiceUserFlags";

/**
 * @param user The organisation user of the row.
 * @param onOpenServiceUser Called with the user's id when a service user's name is chosen.
 */
export function OrgUserNameCell({ user, onOpenServiceUser }: { user: OrgUser; onOpenServiceUser: (userId: string) => void }) {
  if (!user.is_service_account) {
    return (
      <PersonHoverCard userId={user.user_id} name={user.display_name} className="person-trigger" style={{ display: "flex", minWidth: 0, maxWidth: "100%" }}>
        <CellText lines={2}>{user.display_name}</CellText>
      </PersonHoverCard>
    );
  }
  return (
    <div className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
      <button type="button" className="directory-table-row-trigger" style={{ minWidth: 0 }} onClick={() => onOpenServiceUser(user.user_id)}>
        <CellText lines={2}>{user.display_name}</CellText>
      </button>
      <ServiceUserFlags flags={user.service_flags ?? []} leading={<ServiceBadge />} />
    </div>
  );
}
