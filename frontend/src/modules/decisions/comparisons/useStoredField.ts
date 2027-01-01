/**
 * Module: modules/decisions/comparisons/useStoredField
 *
 * One field of a dialog over a stored part: it shows the stored value, and the person's own once they have changed it.
 *
 * Responsibilities: hold the changed value and say whether there is one.
 *
 * Design decisions:
 * - A dialog can be opened while the page still reads the result of the last save. A field that copied the value it was opened
 *   with would store that older value again, so a field nobody changed follows what is stored.
 *
 * External dependencies: React.
 */
import { useState } from "react";

/**
 * @param stored The stored value.
 * @param first A value to start from in place of the stored one, such as one typed elsewhere and not saved.
 * @returns The value shown, its setter and whether it is the person's own.
 */
export function useStoredField<T>(stored: T, first?: T): [T, (value: T) => void, boolean] {
  const [own, setOwn] = useState<{ value: T } | null>(first === undefined ? null : { value: first });
  return [own ? own.value : stored, (value) => setOwn({ value }), own !== null];
}
