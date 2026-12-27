/**
 * Module: modules/traceability/RuleSummaryDialog
 *
 * One traceability rule, read-only, for a person who opens it from the rules diagram and may not edit it there: the rule in
 * one sentence, its description, level, source and state.
 *
 * Responsibilities: state the rule; offer the way to its editor where the caller gives one.
 *
 * Dependencies: `Modal`, `ruleText`, `RulesTable`'s wording of state and enforcement (`ruleFacts`).
 */
import { Link } from "react-router-dom";

import { Badge } from "../../components/Badge";
import { Modal } from "../../components/Modal";
import { enforcementText, stateText } from "./ruleFacts";
import { ruleSentence } from "./ruleText";
import { RULE_LEVEL_LABEL, RULE_LEVEL_TONE, sourceText, type EditorOptions, type EffectiveRule } from "./ruleTypes";

/**
 * @param rule The rule.
 * @param options What its parts are named from.
 * @param editPath Where the rule is edited; omit for a person who may not edit it.
 * @param onClose Closes the dialog.
 */
export function RuleSummaryDialog({ rule, options, editPath, onClose }: {
  rule: EffectiveRule;
  options: EditorOptions;
  editPath?: string;
  onClose: () => void;
}) {
  const facts: [string, string][] = [
    ["Source", sourceText(rule.source, rule.source_name)], ["State", stateText(rule)], ["Enforced at", enforcementText(rule)],
  ];
  return (
    <Modal title={rule.name} onClose={onClose}>
      <div className="stack" style={{ overflowWrap: "anywhere" }}>
        <p style={{ margin: 0 }}><Badge tone={RULE_LEVEL_TONE[rule.level]}>{RULE_LEVEL_LABEL[rule.level]}</Badge></p>
        <p style={{ margin: 0 }}>{ruleSentence(rule, options)}</p>
        {rule.description && <p style={{ margin: 0 }}>{rule.description}</p>}
        <dl style={{ display: "grid", gridTemplateColumns: "7rem minmax(0, 1fr)", gap: "var(--space-2) var(--space-4)", margin: 0 }}>
          {facts.filter(([, value]) => value).map(([label, value]) => (
            <div key={label} style={{ display: "contents" }}>
              <dt className="text-muted">{label}</dt>
              <dd style={{ margin: 0 }}>{value}</dd>
            </div>
          ))}
        </dl>
        {rule.problems.length > 0 && <p style={{ margin: 0 }}>{rule.problems.join(" ")}</p>}
        {editPath && <div className="row"><Link className="btn" to={editPath}>Open in project settings</Link></div>}
      </div>
    </Modal>
  );
}
