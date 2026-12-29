/**
 * Module: modules/traceability/RulesDiagram
 *
 * Traceability rules as one read-only diagram: the record types the rules connect, an arrow for each requirement, OR and AND
 * junctions for alternatives and combined requirements, a solid line for a Blocking rule and a dashed one for the others.
 *
 * Responsibilities:
 * - Draw the rules in effect; one that is switched off, hidden or not in effect asks for nothing, so it is left out and
 *   counted beside the key.
 * - Open a rule from its arrow or junction (a click, or Enter on the focused line).
 *
 * Design decisions: context is on the left, so every arrow points left (`rulesGraph`); the key says so. The diagram is drawn from the rules in the browser and nothing is stored, so it cannot differ from the
 * list. The rules table beside it is the text alternative, so the canvas offers no list of its own.
 *
 * Dependencies: `GraphCanvas`, `rulesGraph`, `useFillViewportHeight`.
 */
import { useMemo, useState, type KeyboardEvent } from "react";

import { FieldCaption } from "../../components/FieldHelp";
import { GraphCanvas } from "../../components/GraphCanvas";
import { useFillViewportHeight } from "../../hooks/useFillViewportHeight";
import { asksNow } from "./ruleFacts";
import { rulesGraph } from "./rulesGraph";
import type { EditorOptions, EffectiveRule, Rule } from "./ruleTypes";

const MIN_HEIGHT = 360;
const MIN_SHARE = 0.6;

/**
 * Keeps the key that opens a rule from acting again: the dialog takes the focus while the key is down, and its close button
 * would be pressed by the same Enter.
 */
function keepKey(event: KeyboardEvent) {
  if (event.key === "Enter" || event.key === " ") event.preventDefault();
}

const KEY_HELP = [
  "An arrow points from the records a rule applies to, to the records they need.",
  "Read from the left: the context a project starts from is on the left, and what is built from it is to the right.",
].join("\n");

/** One kind of line of the key, with its meaning. */
function KeyLine({ dashed = false, label }: { dashed?: boolean; label: string }) {
  return (
    <span className="row" style={{ gap: "var(--space-2)", alignItems: "center" }}>
      <svg width="32" height="8" aria-hidden="true" style={{ flex: "none" }}>
        <line x1="6" y1="4" x2="32" y2="4" stroke="currentColor" strokeWidth="2" strokeDasharray={dashed ? "6 4" : undefined} />
        <path d="M8 0L0 4L8 8Z" fill="currentColor" />
      </svg>
      {label}
    </span>
  );
}

/**
 * @param rules The rules to draw.
 * @param options What their parts are named from.
 * @param ariaLabel The diagram's accessible name.
 * @param onOpen Called with the rule whose arrow or junction is chosen.
 * @param emptyText Shown when no rule is in effect.
 */
export function RulesDiagram({ rules, options, ariaLabel, onOpen, emptyText }: {
  rules: Array<Rule & Partial<EffectiveRule>>;
  options: EditorOptions;
  ariaLabel: string;
  onOpen: (rule: Rule) => void;
  emptyText: string;
}) {
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  const height = useFillViewportHeight(box, MIN_HEIGHT, 16, MIN_SHARE);
  const shown = useMemo(() => rules.filter(asksNow), [rules]);
  const graph = useMemo(() => rulesGraph(shown, options), [shown, options]);
  const left = rules.length - shown.length;

  return (
    <div className="stack">
      <div className="row text-muted" style={{ gap: "var(--space-4)", flexWrap: "wrap" }}>
        <FieldCaption label="Key" help={KEY_HELP} />
        <KeyLine label="Blocking" />
        <KeyLine dashed label="Warning or Note" />
        {left > 0 && <span>{left === 1 ? "1 rule that is not in effect is not shown." : `${left} rules that are not in effect are not shown.`}</span>}
      </div>
      {shown.length === 0 ? <p className="text-muted">{emptyText}</p> : (
        <div ref={setBox} onKeyDown={keepKey}>
          <GraphCanvas
            nodes={graph.nodes} edges={graph.edges} ariaLabel={ariaLabel} readOnly showViewToggle={false} lineHops fitMaxZoom={1} height={height}
            selected={null}
            onSelect={(selection) => {
              const rule = selection && shown.find((r) => r.id === graph.ruleOf.get(selection.id));
              if (rule) onOpen(rule);
            }}
          />
        </div>
      )}
    </div>
  );
}
