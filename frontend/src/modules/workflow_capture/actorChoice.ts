/**
 * Module: modules/workflow_capture/actorChoice
 *
 * The values of the field that chooses a lane's actor (`ActorSelect`), and what they mean to a save.
 */
import type { ActorType, LaneActor } from "./types";

export const ACTOR_UNAVAILABLE_TEXT = "An actor that is not available to you";

/** The choice that stands for an actor the viewer cannot open: it leaves the actor as it is. */
export const KEEP_ACTOR = "unavailable";

/** The choice an actor field starts on. */
export const actorChoiceOf = (actor: LaneActor | null | undefined): string => (
  !actor ? "" : actor.locked ? KEEP_ACTOR : `${actor.type}:${actor.id}`
);

/** What to send for a choice: `undefined` leaves the actor as it is. */
export function actorChange(initial: string, chosen: string): { type: ActorType; id: string } | null | undefined {
  if (chosen === initial || chosen === KEEP_ACTOR) return undefined;
  if (!chosen) return null;
  const [type, id] = chosen.split(":");
  return { type: type as ActorType, id };
}
