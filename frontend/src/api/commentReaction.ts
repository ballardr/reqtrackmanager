/**
 * Module: api/commentReaction
 *
 * The one place the request for a comment's heart is chosen. `ArtefactCommentsSection` reports whether the viewer
 * had already reacted; a record API sends the request that reverses it, so a record API never decides the direction
 * itself.
 *
 * Dependencies: `api/client`.
 */
import { api } from "./client";

/**
 * Adds or removes the viewer's heart on a comment.
 *
 * @param url The comment's `.../comments/{id}/reaction` address.
 * @param reacted Whether the viewer had reacted before the click: true removes the heart (`DELETE`), false adds it (`PUT`).
 * @returns Resolves when the server has applied the change.
 * @throws ApiError When the server refuses the change (no access, comment gone).
 */
export function setCommentReaction(url: string, reacted: boolean): Promise<void> {
  return reacted ? api.delete<void>(url) : api.put<void>(url);
}
