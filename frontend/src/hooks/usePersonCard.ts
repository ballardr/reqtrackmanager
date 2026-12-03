import { useEffect, useState } from "react";

import { fetchPersonCard, type PersonCard, type PersonCardScope } from "../api/personCard";

/** The lookup's progress: `loading`, then `ready` (a card), `missing` (no card for this person here) or `failed`. */
export type PersonCardState =
  | { status: "loading" }
  | { status: "ready"; card: PersonCard }
  | { status: "missing" }
  | { status: "failed" };

/**
 * Looks a person's hover card up once the card is opened.
 *
 * @param scope The project or organisation the card is read in.
 * @param userId The person.
 * @returns The state of the lookup; a changed person or scope starts again at `loading`.
 */
export function usePersonCard(scope: PersonCardScope, userId: string): PersonCardState {
  const [result, setResult] = useState<{ key: string; state: PersonCardState }>({ key: "", state: { status: "loading" } });
  const { projectId, organizationId } = scope;
  const key = `${projectId ?? ""}|${organizationId ?? ""}|${userId}`;

  useEffect(() => {
    let cancelled = false;
    fetchPersonCard({ projectId, organizationId }, userId).then(
      (card) => !cancelled && setResult({ key, state: card ? { status: "ready", card } : { status: "missing" } }),
      () => !cancelled && setResult({ key, state: { status: "failed" } }),
    );
    return () => {
      cancelled = true;
    };
  }, [key, projectId, organizationId, userId]);

  return result.key === key ? result.state : { status: "loading" };
}
