/**
 * Module: api/personCard
 *
 * The person hover card's lookup (`/orgs/{id}/people/{userId}/card`, `/projects/{id}/people/{userId}/card`): one
 * person's name, handle, email address and, inside a project, effective roles, limited to what the caller may see.
 * Answers are kept for a short time so hovering the same person down a list asks once.
 */
import { api, ApiError } from "./client";
import type { ProjectRole } from "./types";

/** Where a card is looked up: the project when one is in scope (it adds roles), else the organisation. */
export interface PersonCardScope {
  organizationId?: string | null;
  projectId?: string | null;
}

/** What the card shows about one person. */
export interface PersonCard {
  user_id: string;
  display_name: string;
  /** Without the `@`; null while the organisation hides handles. */
  handle: string | null;
  /** The address the organisation directory shows; null for an archived person and for a service user with none. */
  email: string | null;
  is_service_account: boolean;
  is_archived: boolean;
  /** Effective project roles, highest first; null when no project is in scope or the caller may not read roles. */
  roles: ProjectRole[] | null;
  /** The names of the enabled modules' project roles the person holds. */
  module_roles: string[];
}

/** How long an answer is reused; short enough that a changed role shows on the next visit to a page. */
const CARD_LIFETIME_MS = 60_000;

const cards = new Map<string, { at: number; card: Promise<PersonCard | null> }>();

/** The path of a person's card, or `null` when neither a project nor an organisation is in scope. */
export function personCardPath(scope: PersonCardScope, userId: string): string | null {
  if (scope.projectId) return `/api/v1/projects/${scope.projectId}/people/${userId}/card`;
  if (scope.organizationId) return `/api/v1/orgs/${scope.organizationId}/people/${userId}/card`;
  return null;
}

/**
 * Looks a person's card up, reusing a recent answer.
 *
 * @param scope The project or organisation the card is read in.
 * @param userId The person.
 * @returns The card, or `null` when the person is not in the organisation, the lookup is refused or nothing is in scope.
 */
export function fetchPersonCard(scope: PersonCardScope, userId: string): Promise<PersonCard | null> {
  const path = personCardPath(scope, userId);
  if (!path) return Promise.resolve(null);
  const kept = cards.get(path);
  if (kept && Date.now() - kept.at < CARD_LIFETIME_MS) return kept.card;
  const card = api.get<PersonCard>(path).catch((error: unknown) => {
    cards.delete(path);
    if (error instanceof ApiError) return null;
    throw error;
  });
  cards.set(path, { at: Date.now(), card });
  return card;
}

/** Forgets every kept answer (after a change of roles or handles, and between stories). */
export function resetPersonCards(): void {
  cards.clear();
}
