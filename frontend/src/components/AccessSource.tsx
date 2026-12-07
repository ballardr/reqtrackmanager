/**
 * Module: components/AccessSource
 *
 * The Source cell of an access list: why a person or a group has access to a project, in one phrase ("Direct",
 * "Group", "By policy" and their combinations), with the groups and requirements behind it in a card.
 *
 * Responsibilities: draw the phrase of an `AccessOrigin` (`utils/accessSource`) and its card, for a group row through
 * `GroupAccessSource`.
 *
 * Design decisions:
 * - Access that is direct only is plain text; anything else opens a `HoverCard` (hover, keyboard focus or tap).
 * - The phrase never names a requirement; the card does.
 *
 * Dependencies: `utils/accessSource`, `HoverCard`; the `.source-trigger` rules in `styles/theme.css`.
 */
import { Info } from "lucide-react";

import { useStrings } from "../context/TerminologyContext";
import { accessSourceLabel, groupAccessOrigin, type AccessOrigin, type SourcedGroup } from "../utils/accessSource";
import { HoverCard } from "./HoverCard";

/**
 * @param origin How the access is held; the phrase shown.
 * @param title The card's heading, naming whose access it is.
 * @param details The card's lines; unused for access that is direct only.
 */
export function AccessSource({ origin, title, details }: { origin: AccessOrigin; title: string; details: string[] }) {
  const strings = useStrings();
  const label = accessSourceLabel(strings, origin);
  if (!origin.group && !origin.policy) return <span className="text-muted">{label}</span>;
  return (
    <HoverCard
      className="source-trigger"
      card={() => (
        <div className="hover-card__body" style={{ overflowWrap: "anywhere" }}>
          <strong>{title}</strong>
          {details.map((line, index) => (
            <span key={index}>{line}</span>
          ))}
        </div>
      )}
    >
      <Info size={14} aria-hidden="true" />
      {label}
    </HoverCard>
  );
}

/**
 * A group row's Source: "Direct", "By policy" or both, the card naming what requires the group and what that locks.
 *
 * @param name The group's name.
 * @param group The group's requirement fields.
 */
export function GroupAccessSource({ name, group }: { name: string; group: SourcedGroup }) {
  const strings = useStrings();
  const origin = groupAccessOrigin(group);
  const details = origin.policy
    ? [
        ...(origin.direct ? [strings.admin.groupAddedDirectly] : []),
        strings.admin.requiredGroupSource((group.required_by ?? []).join(", ")),
      ]
    : [];
  return <AccessSource origin={origin} title={strings.membersTable.sourceSummaryDetailTitle(name)} details={details} />;
}
