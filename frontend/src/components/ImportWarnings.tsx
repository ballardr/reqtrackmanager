/**
 * Module: components/ImportWarnings
 *
 * The list of warnings an import returned (a succeeded import with skipped or adjusted content), so every import
 * result reads the same. Drawn as a warning `Notice`; nothing when there are none.
 */
import { Notice } from "./Notice";

/**
 * @param warnings Warning messages from the import result; nothing is drawn when empty or null.
 * @param title Heading of the notice; omit inside a card that has its own heading.
 */
export function ImportWarnings({ warnings, title }: { warnings: readonly string[] | null | undefined; title?: string }) {
  if (!warnings || warnings.length === 0) return null;
  return (
    <Notice tone="warning" title={title}>
      <ul>{warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
    </Notice>
  );
}
