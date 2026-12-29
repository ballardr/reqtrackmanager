/**
 * Module: modules/traceability/RecordTraceabilityCard
 *
 * The Traceability card a record's page shows: how the record stands against every rule that applies to it, with a
 * result per link requirement, the exception covering an excepted rule and where a Required rule is enforced.
 *
 * Responsibilities:
 * - Show nothing where no rule applies, or where rules are off or the type is not judged (the read answers 404).
 * - Keep an excepted rule visibly apart from one that is met.
 * - Under a requirement that is not met, list the linked records in the way (the ones the person may open) with a link to
 *   each, so the way from a problem to its cause is one click.
 * - Read again when the record's links or exceptions change.
 *
 * Dependencies: `statusApi`, `api/recordChanges`.
 */
import { Check, CircleDashed, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useRecordRelationsVersion } from "../../api/recordChanges";
import { Badge } from "../../components/Badge";
import { BlockingRecords } from "../../components/BlockingRecords";
import { CellText } from "../../components/CellText";
import { DetailCard } from "../../components/DetailCard";
import { RecordCode } from "../../components/RecordCode";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { withCountingHelp } from "./countingHelp";
import { CountingNotice } from "./CountingNotice";
import { exceptionPath } from "./paths";
import {
  ENFORCEMENT_POINT_LABEL,
  NOT_ENFORCED_LABEL,
  RECORD_STATUS_HELP,
  RECORD_STATUS_LABEL,
  RECORD_STATUS_TONE,
  RULE_LEVEL_LABEL,
  RULE_LEVEL_TONE,
  TRACEABILITY_STATE_LABEL,
  TRACEABILITY_STATE_TONE,
  type LeafStatus,
  type RecordStatus,
  type RuleStatus,
  type TraceabilityState,
} from "./ruleTypes";
import { statusApi } from "./traceabilityApi";

function StateMark({ state }: { state: TraceabilityState }) {
  const Icon = state === "met" ? Check : state === "unmet" ? X : CircleDashed;
  return <Icon size={16} role="img" aria-label={TRACEABILITY_STATE_LABEL[state]} style={{ flex: "none" }} />;
}

function Leaf({ leaf }: { leaf: LeafStatus }) {
  const wanted = leaf.maximum === null ? `at least ${leaf.minimum}` : `${leaf.minimum} to ${leaf.maximum}`;
  return (
    <li data-stress-row="" className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", alignItems: "flex-start", minWidth: 0 }}>
      <StateMark state={leaf.state} />
      <span style={{ minWidth: 0 }}>
        <CellText lines={3}>{leaf.label}</CellText>
        <span className="text-muted" style={{ fontSize: "0.8rem" }}>
          {` ${leaf.count} linked, ${wanted} required`}
          {leaf.count > leaf.confirmed ? `, ${leaf.count - leaf.confirmed} carried over` : ""}
        </span>
        <BlockingRecords blockers={leaf.blocking} hidden={leaf.hidden_blocking} />
      </span>
    </li>
  );
}

function Rule({ rule, projectId }: { rule: RuleStatus; projectId: string }) {
  const exception = rule.excepted_by;
  return (
    <section className="stack" aria-label={rule.name} style={{ gap: "var(--space-2)" }}>
      <div className="row" style={{ gap: "var(--space-2)", alignItems: "center" }}>
        <h3 style={{ margin: 0, fontSize: "1rem", minWidth: 0 }}><CellText lines={2}>{rule.name}</CellText></h3>
        <Badge tone={TRACEABILITY_STATE_TONE[rule.state]}>{TRACEABILITY_STATE_LABEL[rule.state]}</Badge>
        <Badge tone={RULE_LEVEL_TONE[rule.level]}>{RULE_LEVEL_LABEL[rule.level]}</Badge>
      </div>
      <ul className="stack" style={{ listStyle: "none", margin: 0, padding: 0, gap: "var(--space-1)" }}>
        {rule.leaves.map((leaf) => <Leaf key={leaf.path} leaf={leaf} />)}
      </ul>
      {rule.state === "excepted" && (
        <p style={{ margin: 0 }}>
          Excepted
          {exception && (
            <>
              {" by "}
              <Link to={exceptionPath(projectId, exception.id)}><RecordCode code={exception.unique_code} /></Link>
              {exception.expires_on ? `, until ${exception.expires_on}` : ""}
              {exception.rule_changed ? ". The rule has changed since the approval." : ""}
            </>
          )}
        </p>
      )}
      {rule.level === "required" && (
        <p className="text-muted" style={{ margin: 0, fontSize: "0.8rem" }}>
          {rule.enforced_at.length > 0
            ? `Enforced at: ${rule.enforced_at.map((point) => ENFORCEMENT_POINT_LABEL[point].toLowerCase()).join(", ")}.`
            : rule.not_enforced_reason ? `Not enforced at approvals or baselines: ${NOT_ENFORCED_LABEL[rule.not_enforced_reason].toLowerCase()}.` : ""}
          {rule.refuses_links ? " A link that would break it is refused when it is made." : ""}
          {rule.refuses_moves && rule.state === "unmet"
            ? ` ${rule.refuse_move_states ? `A change to ${rule.refuse_move_states.join(" or ")}` : "Every forward change of status"} is refused until it is met.`
            : ""}
        </p>
      )}
    </section>
  );
}

/**
 * @param projectId The record's project.
 * @param artefactType The record's type.
 * @param artefactId The record.
 */
export function RecordTraceabilityCard({ projectId, artefactType, artefactId }: { projectId: string; artefactType: string; artefactId: string }) {
  const version = useRecordRelationsVersion();
  const [status, setStatus] = useState<RecordStatus | null>(null);

  useLoadOnChange(async () => {
    try {
      setStatus(await statusApi.record(projectId, artefactType, artefactId));
    } catch {
      // Rules off, a type no rule judges, or an archived record: there is no status to show.
      setStatus(null);
    }
  }, [projectId, artefactType, artefactId, version]);

  if (!status || status.record_id !== artefactId) return null;
  if (status.rules.length === 0 && status.unevaluated_rules.length === 0) return null;

  return (
    <DetailCard
      heading="Traceability" help={withCountingHelp(RECORD_STATUS_HELP, status.cross_project_counting)}
      action={<Badge tone={RECORD_STATUS_TONE[status.status]}>{RECORD_STATUS_LABEL[status.status]}</Badge>}
    >
      <CountingNotice leftOut={status.links_left_out} />
      {status.rules.map((rule) => <Rule key={rule.rule_id} rule={rule} projectId={projectId} />)}
      {status.unevaluated_rules.length > 0 && (
        <p className="text-muted" style={{ margin: 0 }}>{`Not evaluated: ${status.unevaluated_rules.join(", ")}.`}</p>
      )}
    </DetailCard>
  );
}
