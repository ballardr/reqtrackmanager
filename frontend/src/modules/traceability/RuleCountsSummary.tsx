/**
 * Module: modules/traceability/RuleCountsSummary
 *
 * The figures one rule finds: how many records it judges and how many meet it, meet it only through carried-over
 * links, are excepted or do not meet it, with the same figures per link requirement.
 *
 * Responsibilities: draw the counts the same way for a saved rule (`RuleCountsDialog`) and for a rule not yet saved
 * (`RuleFormModal`'s preview).
 *
 * Dependencies: `StatBar`, `HeadedSection`, `Badge`, `CellText`.
 */
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { HeadedSection } from "../../components/HeadedSection";
import { StatBar } from "../../components/StatBar";
import { TRACEABILITY_STATE_LABEL, type RuleCounts } from "./ruleTypes";

/**
 * The five headline counts of one evaluation.
 *
 * @param counts The evaluation's counts.
 */
export function RuleCountsBar({ counts }: { counts: RuleCounts }) {
  return (
    <StatBar
      items={[
        { key: "judged", label: "Records judged", value: `${counts.in_scope} of ${counts.source_total}` },
        { key: "met", label: TRACEABILITY_STATE_LABEL.met, value: counts.satisfied },
        { key: "inherited", label: TRACEABILITY_STATE_LABEL.inherited, value: counts.inherited },
        { key: "excepted", label: TRACEABILITY_STATE_LABEL.excepted, value: counts.excepted },
        { key: "unmet", label: TRACEABILITY_STATE_LABEL.unmet, value: counts.unsatisfied, gap: true },
      ]}
    />
  );
}

/**
 * The headline counts, the rule's problems and the per-requirement figures.
 *
 * @param counts The evaluation's counts.
 */
export function RuleCountsSummary({ counts }: { counts: RuleCounts }) {
  return (
    <>
      {counts.problems.map((problem) => <p key={problem} role="alert" style={{ margin: 0 }}>{problem}</p>)}
      <RuleCountsBar counts={counts} />
      {counts.leaves.length > 0 && (
        <HeadedSection title="Link requirements">
          {counts.leaves.map((leaf) => (
            <div key={leaf.path} className="row" style={{ justifyContent: "space-between", flexWrap: "nowrap", minWidth: 0 }}>
              <CellText lines={2}>{leaf.label}</CellText>
              <span className="row" style={{ flex: "none", gap: "var(--space-2)" }}>
                <Badge tone="accent">{`${TRACEABILITY_STATE_LABEL.met} ${leaf.met}`}</Badge>
                <Badge tone="warning">{`${TRACEABILITY_STATE_LABEL.inherited} ${leaf.inherited}`}</Badge>
                <Badge tone="danger">{`${TRACEABILITY_STATE_LABEL.unmet} ${leaf.unmet}`}</Badge>
              </span>
            </div>
          ))}
        </HeadedSection>
      )}
    </>
  );
}
