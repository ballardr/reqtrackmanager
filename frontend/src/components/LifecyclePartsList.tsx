/**
 * Module: components/LifecyclePartsList
 *
 * The parts a record moves with (`api/lifecycleParts`), listed for the two dialogs that ask once: the approval dialog
 * (what moves, from which state to which) and the Withdraw dialog (a checklist of the parts to withdraw, with the parts
 * another record uses shown as kept).
 *
 * Responsibilities:
 * - Show each part as its code, title and move, with the other records that use it and, for an approval, the reason
 *   the caller may not move it.
 * - In the withdrawal list, a tick box for each offered part and a plain "kept in force" line for each part not offered.
 *
 * Design decisions: the list holds no rule; `offered`, `blocked` and `used_by` come from the server. A title is shown with
 * `CellText` and the code and move are fixed-size, so long text never changes the shape of a row.
 *
 * Dependencies: `api/lifecycleParts`, `CellText`, `CheckboxField`, `useRecordCode`.
 */
import type { LifecyclePart } from "../api/lifecycleParts";
import { useRecordCode } from "../hooks/useRecordCode";
import { t } from "../i18n/strings";
import { CellText } from "./CellText";
import { partKey } from "./lifecyclePartKey";
import { FieldCaption } from "./FieldHelp";
import { CheckboxField } from "./FormFields";

const strings = t();

/**
 * The parts an approval moves, one row each.
 *
 * @param parts The parts, in the order they move.
 */
export function ApprovalPartsList({ parts }: { parts: LifecyclePart[] }) {
  const recordCode = useRecordCode();
  return (
    <ul className="stack" style={{ margin: 0, padding: 0, listStyle: "none", gap: "var(--space-2)" }} aria-label={strings.lifecycleParts.partsLabel}>
      {parts.map((part) => (
        <li key={partKey(part)} className="stack" style={{ gap: 0 }}>
          <div className="row" style={{ flexWrap: "nowrap", alignItems: "baseline" }} data-stress-row>
            <strong style={{ flex: "none" }}>{recordCode.code(part.code)}</strong>
            <CellText lines={2}>{part.title}</CellText>
            <span className="text-muted" style={{ flex: "none" }}>
              {strings.lifecycleParts.partMove(part.state_label, part.target_label ?? part.state_label)}
            </span>
          </div>
          {part.used_by.length > 0 && (
            <span className="text-muted" style={{ fontSize: "0.8rem" }}>{strings.lifecycleParts.usedBy(part.used_by.join(", "))}</span>
          )}
          {part.blocked && <span role="alert" style={{ color: "var(--color-danger)", fontSize: "0.85rem" }}>{part.blocked}</span>}
        </li>
      ))}
    </ul>
  );
}

/**
 * The parts a withdrawal can take: a tick box for each offered part, and the parts it keeps listed beneath.
 *
 * @param parts The parts in force, in the order they would be withdrawn.
 * @param selected The keys (`partKey`) of the ticked parts.
 * @param onChange Called with the new selection.
 */
export function WithdrawalPartsList({
  parts, selected, onChange,
}: {
  parts: LifecyclePart[];
  selected: ReadonlySet<string>;
  onChange: (next: Set<string>) => void;
}) {
  const recordCode = useRecordCode();
  const offered = parts.filter((part) => part.offered);
  const kept = parts.filter((part) => !part.offered);
  function toggle(part: LifecyclePart, on: boolean) {
    const next = new Set(selected);
    if (on) next.add(partKey(part));
    else next.delete(partKey(part));
    onChange(next);
  }
  return (
    <div className="stack" style={{ gap: "var(--space-2)" }}>
      {offered.length > 0 && (
        <div className="stack" style={{ gap: "var(--space-1)" }} role="group" aria-label={strings.lifecycleParts.withdrawParts}>
          <FieldCaption label={strings.lifecycleParts.withdrawParts} help={strings.help.withdrawParts} />
          {offered.map((part) => (
            <CheckboxField
              key={partKey(part)} helpNotNeeded label={`${recordCode.code(part.code)} ${part.title}`}
              checked={selected.has(partKey(part))} onChange={(on) => toggle(part, on)}
              disabled={part.blocked !== null} title={part.blocked ?? undefined}
            />
          ))}
        </div>
      )}
      {kept.length > 0 && (
        <ul className="stack text-muted" style={{ margin: 0, padding: 0, listStyle: "none", gap: "var(--space-1)", fontSize: "0.85rem" }} aria-label={strings.lifecycleParts.keptHeading}>
          {kept.map((part) => (
            <li key={partKey(part)}>{strings.lifecycleParts.keptUsedBy(recordCode.code(part.code), part.used_by.join(", "))}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
