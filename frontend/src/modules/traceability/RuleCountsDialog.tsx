/**
 * Module: modules/traceability/RuleCountsDialog
 *
 * What one rule finds: how many records it judges, how many meet it, meet it only through carried-over links, are
 * excepted or do not meet it, per link requirement and, for a widened scope, per project. The dialog holds counts; a
 * link leads to the record status list that names the records.
 *
 * Responsibilities: read the evaluation for the chosen project scope, name each other project's figures and say when
 * a link was left out for the viewer's access, link to the records the counts describe.
 *
 * Dependencies: `ruleApi`, `useProjectScope`, `ProjectScopeSelect`, `traceabilityPagePath`.
 */
import { useRef, useState } from "react";
import { Link } from "react-router-dom";

import { FieldCaption } from "../../components/FieldHelp";
import { HeadedSection } from "../../components/HeadedSection";
import { Modal } from "../../components/Modal";
import { ProjectScopeSelect } from "../../components/ProjectScopeSelect";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useProjectScope } from "../../hooks/useProjectScope";
import { withCountingHelp } from "./countingHelp";
import { CountingNotice } from "./CountingNotice";
import { RuleCountsBar, RuleCountsSummary } from "./RuleCountsSummary";
import type { RuleEvaluation } from "./ruleTypes";
import { traceabilityPagePath } from "./paths";
import { ruleApi } from "./traceabilityApi";

const RECORDS_HELP = "The records the rule applies to, by how they stand against it.";

/**
 * @param projectId The project the rule is evaluated in.
 * @param ruleId The rule.
 * @param ruleName Its name, for the dialog title.
 * @param sourceType The record type the rule judges, for the link to its record status list.
 * @param onClose Closes the dialog.
 */
export function RuleCountsDialog({
  projectId, ruleId, ruleName, sourceType, onClose,
}: { projectId: string; ruleId: string; ruleName: string; sourceType: string; onClose: () => void }) {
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
            <CountingNotice leftOut={found.links_left_out} />
            <FieldCaption label="Records" help={withCountingHelp(RECORDS_HELP, found.cross_project_counting)} muted />
            <RuleCountsSummary counts={found} />
            <Link to={`${traceabilityPagePath(projectId)}?view=coverage&type=${encodeURIComponent(sourceType)}`} onClick={onClose}>
              Show the records and their status
            </Link>
            {found.projects.length > 1 && found.projects.map((project) => (
              <HeadedSection key={project.project_id} title={project.from_project_name ?? "This project"}>
                <RuleCountsBar counts={project} />
              </HeadedSection>
            ))}
          </>
        )}
      </div>
    </Modal>
  );
}
