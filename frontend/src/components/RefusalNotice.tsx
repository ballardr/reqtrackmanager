/**
 * Module: components/RefusalNotice
 *
 * The notice that stays on the page when a governance action is refused (an approval, a status move, a baseline or a
 * link): the headline, the way forward, each reason and, under a reason, the records that stand in the way, each a link to
 * the record. The server names only records the person may open and counts the rest, so the notice shows that count and
 * never a record it could not open.
 *
 * Responsibilities: draw one `Refusal` (`api/refusal.ts`) and report its dismissal. `RefusalNoticeHost` owns when it
 * appears and goes.
 *
 * Design decisions:
 * - The headline is the alert; the lists are ordinary content, so a long refusal is announced as one sentence.
 * - A long list of reasons (a baseline over a whole project) shows the first ten and a control for the rest.
 * - A record is shown by its title with its code as a muted suffix, as the Links panel does, and as plain text when it is
 *   the page the person is on.
 *
 * Dependencies: `api/refusal`, `BlockingRecords`.
 */
import { useEffect, useRef, useState } from "react";
import { TriangleAlert, X } from "lucide-react";

import type { Refusal, RefusalFailure } from "../api/refusal";
import { useStrings } from "../context/TerminologyContext";
import { BlockingRecords, RecordCells } from "./BlockingRecords";

/** How many reasons show before the rest sit behind "Show all". */
const REASONS_SHOWN = 10;

function Failure({ failure }: { failure: RefusalFailure }) {
  const message = <span className="record-row__text">{failure.message}</span>;
  return (
    <li className="refusal-notice__failure">
      <div className="record-row" data-stress-row>
        {failure.record ? (
          <RecordCells record={failure.record}>{message}</RecordCells>
        ) : failure.code ? (
          <>
            <span className="record-row__title">{failure.code}</span>
            <span />
            {message}
          </>
        ) : message}
      </div>
      <BlockingRecords blockers={failure.blockers} hidden={failure.hidden_blockers} />
    </li>
  );
}

/**
 * @param refusal The refusal to draw.
 * @param onDismiss Called when the person dismisses the notice.
 */
export function RefusalNotice({ refusal, onDismiss }: { refusal: Refusal; onDismiss: () => void }) {
  const strings = useStrings();
  const [all, setAll] = useState(false);
  const region = useRef<HTMLElement>(null);
  const shown = all ? refusal.failures : refusal.failures.slice(0, REASONS_SHOWN);
  const nextStep = strings.refusal.nextStep[refusal.kind];

  // A new refusal takes the person's attention: the page may be scrolled away from the notice.
  useEffect(() => {
    region.current?.focus();
    region.current?.scrollIntoView?.({ block: "nearest" });
  }, [refusal]);

  return (
    <section ref={region} tabIndex={-1} className="refusal-notice" aria-label={strings.refusal.regionLabel}>
      <div className="refusal-notice__top">
        <TriangleAlert size={18} aria-hidden="true" className="refusal-notice__icon" />
        <p role="alert" className="refusal-notice__headline">{refusal.headline}</p>
        <button type="button" className="btn btn-sm" onClick={onDismiss} aria-label={strings.refusal.dismissLabel}>
          <X aria-hidden="true" />
          {strings.refusal.dismiss}
        </button>
      </div>
      {nextStep && <p className="refusal-notice__next">{nextStep}</p>}
      <ul className="refusal-notice__failures">
        {shown.map((failure, index) => <Failure key={`${failure.check_key}/${failure.artefact_id}/${index}`} failure={failure} />)}
      </ul>
      {refusal.failures.length > REASONS_SHOWN && (
        <button type="button" className="btn btn-sm" onClick={() => setAll(!all)}>
          {all ? strings.refusal.showFewer : strings.refusal.showAll(refusal.failures.length)}
        </button>
      )}
    </section>
  );
}
