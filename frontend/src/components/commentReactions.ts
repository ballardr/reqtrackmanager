/**
 * Module: components/commentReactions
 *
 * The one place a comment's heart count changes in the browser after the server accepted a reaction, so every page that
 * keeps its comments in its own state applies it the same way.
 */
import type { ArtefactComment } from "./ArtefactCommentsSection";

/**
 * The comment as it reads after the viewer adds or removes their heart.
 *
 * @param comment The comment before the change.
 * @param reacted Whether the viewer had reacted before the change (true removes the heart, false adds it).
 * @returns A copy with `reacted_by_me` flipped and `reaction_count` adjusted by one.
 */
export function toggledReaction<T extends ArtefactComment>(comment: T, reacted: boolean): T {
  return { ...comment, reacted_by_me: !reacted, reaction_count: Math.max(0, (comment.reaction_count ?? 0) + (reacted ? -1 : 1)) };
}
