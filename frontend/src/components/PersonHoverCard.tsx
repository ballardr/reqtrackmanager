/**
 * Module: components/PersonHoverCard
 *
 * The one hover card for a person wherever one is named (an owner badge, a picker option, a member table). It opens on
 * hover, keyboard focus or tap (`HoverCard`) and shows the display name and handle, and the email address and project
 * roles to those who may see them: the server applies every rule (`GET .../people/{id}/card`), so what arrives is what the
 * viewer may read and nothing is hidden here.
 *
 * Responsibilities:
 * - Read the scope the card is looked up in (the page's project, else its organisation) from `ProjectContext`; with no
 *   scope the children render unchanged, so a surface outside an organisation shows no card.
 * - Draw the card: name and handle, email, project roles (or that there are none), and the Service and Archived markers.
 *
 * Design decisions:
 * - The lookup starts when the card opens, never per row, and answers are reused for a short time (`api/personCard`).
 * - A lookup that finds nothing still shows the name already known, so the card never opens empty.
 *
 * Dependencies: `HoverCard`, `usePersonCard`, `ProjectContext`, `PROJECT_ROLE_LABEL`.
 */
import { useContext, type CSSProperties, type ReactNode } from "react";

import type { PersonCard, PersonCardScope } from "../api/personCard";
import { PROJECT_ROLE_LABEL } from "../api/types";
import { ProjectContext } from "../context/ProjectContextValue";
import { useStrings } from "../context/TerminologyContext";
import { usePersonCard } from "../hooks/usePersonCard";
import { Badge } from "./Badge";
import { HoverCard } from "./HoverCard";
import { ServiceBadge } from "./ServiceBadge";

/**
 * The card's content for one person.
 *
 * @param card The looked-up card.
 */
export function PersonCardView({ card }: { card: PersonCard }) {
  const strings = useStrings().personCard;
  const roles = card.roles === null ? null : [...card.roles.map((role) => PROJECT_ROLE_LABEL[role]), ...card.module_roles];
  return (
    <div className="hover-card__body">
      <div className="hover-card__title">
        <strong>{card.display_name}</strong>
        {card.is_service_account && <ServiceBadge />}
        {card.is_archived && <Badge tone="muted">{strings.archived}</Badge>}
      </div>
      <dl className="hover-card__facts">
        {card.handle && <><dt>{strings.handle}</dt><dd>@{card.handle}</dd></>}
        {card.email && <><dt>{strings.email}</dt><dd>{card.email}</dd></>}
        {roles && <><dt>{strings.projectRoles}</dt><dd>{roles.length > 0 ? roles.join(", ") : strings.noProjectRole}</dd></>}
      </dl>
    </div>
  );
}

/** The card as the hover card draws it: a loading line, then the looked-up facts, or the name alone when none exist. */
function PersonCardContent({ scope, userId, name }: { scope: PersonCardScope; userId: string; name: string }) {
  const strings = useStrings().personCard;
  const state = usePersonCard(scope, userId);
  if (state.status === "ready") return <PersonCardView card={state.card} />;
  return (
    <div className="hover-card__body">
      <div className="hover-card__title"><strong>{name}</strong></div>
      <p className="text-muted" role="status" style={{ margin: 0 }}>
        {state.status === "loading" ? strings.loading : strings.unavailable}
      </p>
    </div>
  );
}

/**
 * Makes `children` the trigger of a person's hover card.
 *
 * @param userId The person.
 * @param name The name already known, shown while the lookup runs and when it finds nothing.
 * @param children The trigger's content (the name, or a badge).
 * @param scope The project or organisation to read the card in; each part left out is the page's own.
 * @param focusable Whether the trigger takes keyboard focus (false for a list option).
 * @param className / style Applied to the trigger element, which replaces the markup it wraps.
 */
export function PersonHoverCard({
  userId, name, children, scope, focusable = true, className, style,
}: {
  userId: string; name: string; children: ReactNode; scope?: PersonCardScope; focusable?: boolean;
  className?: string; style?: CSSProperties;
}) {
  const page = useContext(ProjectContext);
  const where = { projectId: scope?.projectId ?? page.projectId, organizationId: scope?.organizationId ?? page.organizationId };
  if (!where.projectId && !where.organizationId) return <span className={className} style={style}>{children}</span>;
  return (
    <HoverCard
      focusable={focusable} className={className} style={style}
      card={() => <PersonCardContent scope={where} userId={userId} name={name} />}
    >
      {children}
    </HoverCard>
  );
}
