/**
 * Module: modules/traceability/CountingNotice
 *
 * What a status view says when its figures leave out a link into a parent or child project because the viewer may not open
 * the record at its other end, and the help text that explains the counting where nothing is left out.
 *
 * Design decisions:
 * - The notice says that links are left out, not how many or where: a number would tell the viewer how far records they may
 *   not open reach into this project.
 * - The rule itself is help on the figures (`withCountingHelp`), so the page carries no permanent explanation.
 *
 * Dependencies: `components/Notice`.
 */
import { Notice } from "../../components/Notice";

/** @param leftOut The response's `links_left_out`. */
export function CountingNotice({ leftOut }: { leftOut: boolean | undefined }) {
  if (!leftOut) return null;
  return (
    <Notice tone="warning">
      Some links to records in parent or child projects are not counted, because you cannot open those records. Baseline and
      approval checks count every link.
    </Notice>
  );
}
