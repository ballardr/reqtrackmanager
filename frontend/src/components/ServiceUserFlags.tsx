/**
 * Module: components/ServiceUserFlags
 *
 * The access-review flags of a service user as pills, each with a tooltip saying what it means and what to do. One
 * rendering for the list and the detail dialog; the pills wrap as a `BadgeList`.
 */
import type { ReactNode } from "react";

import type { ServiceUserFlag } from "../api/serviceUsers";
import { useStrings } from "../context/TerminologyContext";
import { Badge } from "./Badge";
import { BadgeList } from "./BadgeList";
import { Tooltip } from "./Tooltip";

/**
 * @param flags The flags the server reported; nothing is drawn for none.
 * @param leading A badge drawn ahead of the flags in the same wrapping row (the Service badge in the users list).
 */
export function ServiceUserFlags({ flags, leading }: { flags: ServiceUserFlag[]; leading?: ReactNode }) {
  const text = useStrings().serviceUsers;
  const label: Record<ServiceUserFlag, [string, string]> = {
    no_responsible: [text.flagNoResponsible, text.flagNoResponsibleHint],
    administrator: [text.flagAdministrator, text.flagAdministratorHint],
  };
  return (
    <BadgeList>
      {leading}
      {flags.map((flag) => (
        <Tooltip key={flag} label={label[flag][1]} wrap>
          <Badge tone="warning">{label[flag][0]}</Badge>
        </Tooltip>
      ))}
    </BadgeList>
  );
}
