/**
 * Module: modules/traceability/RuleCountsDialog
 *
 * What one rule finds: how many records it judges, how many meet it, meet it only through carried-over links, are
 * excepted or do not meet it, per link requirement and, for a widened scope, per project. Counts only, never records.
 *
 * Responsibilities: read the evaluation for the chosen project scope, name each other project's figures and say when
 * the counts include only projects the viewer can open.
 *
 * Dependencies: `ruleApi`, `useProjectScope`, `ProjectScopeSelect`.
 */
import { useRef, useState } from "react";

import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { Modal } from "../../components/Modal";
import { ProjectScopeSelect } from "../../components/ProjectScopeSelect";
import { Spinner } from "../../components/Spinner";
import { StatBar } from "../../components/StatBar";
import { toErrorMessage } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useProjectScope } from "../../hooks/useProjectScope";
import { CountingNotice } from "./CountingNotice";
import { TRACEABILITY_STATE_LABEL, type RuleCounts, type RuleEvaluation } from "./ruleTypes";
import { ruleApi } from "./traceabilityApi";

function Counts({ counts }: { counts: RuleCounts }) {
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
 * @param projectId The project the rule is evaluated in.
 * @param ruleId The rule.
 * @param ruleName Its name, for the dialog title.
 * @param onClose Closes the dialog.
 */
export function RuleCountsDialog({
  projectId, ruleId, ruleName, onClose,
}: { projectId: string; ruleId: string; ruleName: string; onClose: () => void }) {
  const scope = useProjectScope(projectId);
  const [found, setFound] = useState<RuleEvaluation | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [reading, setReading] = useState(true);
  const latestRequest = useRef(0);

  useLoadOnChange(async () => {
    // A widened scope takes seconds, so an answer for an earlier one can arrive after a later one: only the latest counts.
    const request = (latestRequest.current += 1);
    setReading(true);
    try {
      const evaluated = await ruleApi.evaluation(projectId, ruleId, scope.scope);
      if (request !== latestRequest.current) return;
      setFound(evaluated);
      setFailure(null);
    } catch (err) {
      if (request !== latestRequest.current) return;
      setFailure(toErrorMessage(err, "The rule could not be evaluated."));
    }
    setReading(false);
  }, [projectId, ruleId, scope.scope]);

  return (
    <Modal title={`Results: ${ruleName}`} onClose={onClose} size="lg">
      <div className="stack">
        <ProjectScopeSelect scope={scope} />
        {failure && <p role="alert">{failure}</p>}
        {reading && !failure && <Spinner label="Evaluating the rule…" />}
        {found && (
          <>
            <CountingNotice projectId={projectId} counting={found.cross_project_counting} />
            {found.problems.map((problem) => <p key={problem} role="alert" style={{ margin: 0 }}>{problem}</p>)}
            <Counts counts={found} />
            {found.leaves.length > 0 && (
              <section className="stack" aria-label="Link requirements" style={{ gap: "var(--space-2)" }}>
                <h3 style={{ margin: 0 }}>Link requirements</h3>
                {found.leaves.map((leaf) => (
                  <div key={leaf.path} className="row" style={{ justifyContent: "space-between", flexWrap: "nowrap", minWidth: 0 }}>
                    <CellText lines={2}>{leaf.label}</CellText>
                    <span className="row" style={{ flex: "none", gap: "var(--space-2)" }}>
                      <Badge tone="accent">{`${TRACEABILITY_STATE_LABEL.met} ${leaf.met}`}</Badge>
                      <Badge tone="warning">{`${TRACEABILITY_STATE_LABEL.inherited} ${leaf.inherited}`}</Badge>
                      <Badge tone="danger">{`${TRACEABILITY_STATE_LABEL.unmet} ${leaf.unmet}`}</Badge>
                    </span>
                  </div>
                ))}
              </section>
            )}
            {found.projects.length > 1 && found.projects.map((project) => (
              <section key={project.project_id} className="stack" aria-label={project.from_project_name ?? "This project"} style={{ gap: "var(--space-2)" }}>
                <h3 style={{ margin: 0 }}>{project.from_project_name ?? "This project"}</h3>
                <Counts counts={project} />
              </section>
            ))}
          </>
        )}
      </div>
    </Modal>
  );
}
