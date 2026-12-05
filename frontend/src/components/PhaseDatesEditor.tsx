/**
 * Module: components/PhaseDatesEditor
 *
 * The dialog for the expected dates of every status of one stage, or of one component's track through it: an expected
 * start and end per status, the current one marked, and the range the whole stage then covers.
 *
 * Responsibilities: hold the dates being edited, show the resulting whole range and which current status is overdue,
 * refuse an end before its start, and hand the caller only the statuses whose dates changed. The caller saves; the
 * server's refusal is shown here.
 *
 * Time shape: calendar dates in the person's own day; overdue compares with the viewer's day.
 */
import { useState } from "react";

import { useStrings } from "../context/TerminologyContext";
import { wholeRange, type StatusDates } from "../utils/deliveryPlan";
import { localToday } from "../utils/localDate";
import { Badge } from "./Badge";
import { DateRange } from "./DeliveryCells";
import { FormActions } from "./FormActions";
import { DateField } from "./FormFields";
import { FormGrid } from "./FormGrid";
import { HeadedSection } from "./HeadedSection";
import { Modal } from "./Modal";

/** The dates of one status as the server takes them. */
export interface StatusRange {
  phase_id: string;
  expected_from: string | null;
  expected_to: string | null;
}

/**
 * @param title The dialog title (the stage, or the component and the stage).
 * @param statuses The statuses of the workflow that applies, in order, with the dates each holds.
 * @param error A save error to show.
 * @param onCancel Called when the dialog is dismissed.
 * @param onSave Called with the ranges that differ from `statuses`; empty when nothing changed.
 */
export function PhaseDatesEditor({
  title, statuses, error, onCancel, onSave,
}: {
  title: string;
  statuses: StatusDates[];
  error?: string | null;
  onCancel: () => void;
  onSave: (changed: StatusRange[]) => void;
}) {
  const strings = useStrings();
  const t = strings.phaseDates;
  const [edited, setEdited] = useState(statuses);
  const today = localToday();
  const reversed = (s: StatusDates) => !!s.from && !!s.to && s.from > s.to;
  const changed: StatusRange[] = edited
    .filter((s, index) => s.from !== statuses[index].from || s.to !== statuses[index].to)
    .map((s) => ({ phase_id: s.phaseId, expected_from: s.from, expected_to: s.to }));
  const whole = wholeRange(edited);
  const set = (phaseId: string, change: Partial<Pick<StatusDates, "from" | "to">>) =>
    setEdited((all) => all.map((s) => (s.phaseId === phaseId ? { ...s, ...change } : s)));
  return (
    <Modal title={title} onClose={onCancel} dirty={changed.length > 0}>
      <div className="stack">
        <FormActions error={error} onCancel={onCancel} saveDisabled={edited.some(reversed)} onSave={() => onSave(changed)} />
        <HeadedSection title={t.heading} help={strings.help.deliveryAllDates}>
          <p style={{ margin: 0 }} aria-live="polite">
            <strong>{strings.deliveryPlan.wholeDatesColumn}: </strong>
            <DateRange from={whole.from} to={whole.to} />
          </p>
          {edited.map((s) => (
            <HeadedSection
              key={s.phaseId} level={4} title={s.name}
              titleExtra={s.current ? (
                <>
                  <Badge tone="info">{strings.phaseSchedule.currentBadge}</Badge>
                  {!s.closed && !!s.to && s.to < today && <Badge tone="danger">{strings.deliveryPlan.overdue}</Badge>}
                </>
              ) : undefined}
            >
              <FormGrid legend={false} minColumn="12rem">
                <DateField
                  label={strings.phaseSchedule.expectedFrom} ariaLabel={t.startAria(s.name)} helpNotNeeded
                  value={s.from ?? ""} onChange={(value) => set(s.phaseId, { from: value || null })}
                />
                <DateField
                  label={strings.phaseSchedule.expectedTo} ariaLabel={t.endAria(s.name)} helpNotNeeded
                  value={s.to ?? ""} onChange={(value) => set(s.phaseId, { to: value || null })}
                />
              </FormGrid>
              {reversed(s) && <div style={{ color: "var(--color-danger)" }}>{strings.phaseSchedule.reversed}</div>}
            </HeadedSection>
          ))}
        </HeadedSection>
      </div>
    </Modal>
  );
}
