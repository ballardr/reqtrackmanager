/**
 * Module: components/AuditEventDetailModal
 *
 * One event of the organisation audit log in full: who, when and what, with the values before and after a
 * configuration change shown as labelled lists, so what a control required at that time can be read.
 *
 * Responsibilities: draw an `OrgAuditEntry`; render any JSON value of its `detail` (an object as labelled lines, a
 * list as items, an unset value as "None").
 *
 * Design decisions: `detail` has no fixed shape (each writer records its own values), so it is drawn generically with
 * keys written as words; text wraps anywhere, so a long identifier never widens the dialog.
 *
 * Dependencies: `Modal`, the activity wording of `api/types`, the `.audit-value` rules in `styles/theme.css`.
 */
import { Fragment, type ReactNode } from "react";

import { activityActionLabel, activityEntityLabel, sentenceCase, type OrgAuditEntry } from "../api/types";
import { useOrgLabelCapitalized } from "../context/BrandingContext";
import { useStrings } from "../context/TerminologyContext";
import { useTerminology } from "../hooks/useTerminology";
import { Modal } from "./Modal";

/** `max_items` as "Max items". */
const keyLabel = (key: string) => sentenceCase(key.replace(/_/g, " "));

function isEmpty(value: unknown): boolean {
  return value === null || value === undefined || value === ""
    || (Array.isArray(value) && value.length === 0)
    || (typeof value === "object" && value !== null && Object.keys(value).length === 0);
}

/**
 * Any JSON value as readable markup.
 *
 * @param value The recorded value.
 */
export function AuditValue({ value }: { value: unknown }): ReactNode {
  const strings = useStrings();
  const text = strings.orgAuditLog;
  if (isEmpty(value)) return <span className="text-muted">{text.none}</span>;
  if (typeof value === "boolean") return value ? text.yes : text.no;
  if (Array.isArray(value)) {
    return (
      <ul className="audit-value__list">
        {value.map((item, index) => (
          <li key={index}><AuditValue value={item} /></li>
        ))}
      </ul>
    );
  }
  if (typeof value === "object") return <AuditValues values={value as Record<string, unknown>} />;
  return <span className="audit-value__text">{String(value)}</span>;
}

/** The entries of an object, one labelled line each. */
function AuditValues({ values }: { values: Record<string, unknown> }) {
  return (
    <dl className="audit-value">
      {Object.entries(values).map(([key, value]) => (
        <Fragment key={key}>
          <dt className="text-muted">{keyLabel(key)}</dt>
          <dd data-stress-row><AuditValue value={value} /></dd>
        </Fragment>
      ))}
    </dl>
  );
}

/**
 * @param entry The event.
 * @param onClose Closes the dialog.
 */
export function AuditEventDetailModal({ entry, onClose }: { entry: OrgAuditEntry; onClose: () => void }) {
  const strings = useStrings();
  const text = strings.orgAuditLog;
  const orgLabelCap = useOrgLabelCapitalized();
  const terminology = useTerminology();
  const { before, after, ...rest } = entry.detail;
  const changed = "before" in entry.detail || "after" in entry.detail;
  const summary: Record<string, unknown> = {
    [text.columnTime]: new Date(entry.timestamp).toLocaleString(),
    [text.columnType]: activityEntityLabel(entry.entity_type, orgLabelCap, terminology),
    [text.columnAction]: sentenceCase(activityActionLabel(entry.action)),
    [text.columnSubject]: entry.subject,
    [text.columnPerson]: entry.actor_display_name ?? strings.history.unnamedActor,
    [text.columnProject]: entry.project_name,
    [text.recordIdentifier]: entry.entity_id,
  };
  return (
    <Modal title={text.detailTitle} onClose={onClose} size="lg">
      <div className="stack">
        <AuditValues values={summary} />
        {changed && (
          <>
            <section aria-label={text.before}>
              <h3>{text.before}</h3>
              <AuditValue value={before} />
            </section>
            <section aria-label={text.after}>
              <h3>{text.after}</h3>
              <AuditValue value={after} />
            </section>
          </>
        )}
        {Object.keys(rest).length > 0 && (
          <section aria-label={text.otherDetails}>
            <h3>{text.otherDetails}</h3>
            <AuditValues values={rest} />
          </section>
        )}
      </div>
    </Modal>
  );
}
