/**
 * Module: utils/anyChanged
 *
 * Whether the fields of a settings group differ from the stored values, for the `dirty` of a `SettingsForm`. Values are
 * compared as JSON, so a list or an object counts as changed only when its content does, and an edit typed back to the
 * stored value leaves nothing to save.
 */

/**
 * @param pairs Each field's value on screen and its stored value.
 * @returns True when any pair differs.
 */
export function anyChanged(pairs: ReadonlyArray<readonly [unknown, unknown]>): boolean {
  return pairs.some(([shown, stored]) => JSON.stringify(shown) !== JSON.stringify(stored));
}
