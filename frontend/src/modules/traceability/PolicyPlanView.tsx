/**
 * Module: modules/traceability/PolicyPlanView
 *
 * What a governance policy file import does, as the server's preview or result: each profile of the file with its state,
 * the fields, targets and exemptions it changes and every policy row with its state and, for a changed row, the values
 * before and after; then the project's own policy rows and the notes about what could not be resolved.
 *
 * Responsibilities: draw the whole of the server's plan, never a summary, so nobody applies a change they were not shown. It
 * writes nothing and holds no choice.
 *
 * Design decisions: nested lists with wrapping text, as `ProjectChangeList`, because a row holds text a person typed (a rule
 * name, a project name) that must never change the shape of the dialog; an unchanged row is listed in one line so a large
 * file stays readable.
 *
 * Dependencies: `Badge`, `policyFile` (row lines), `types` (state labels).
 */
import { Badge } from "../../components/Badge";
import { rowChangeLines } from "./policyFile";
import {
  POLICY_PLAN_STATE_LABEL,
  POLICY_PLAN_STATE_TONE,
  type PolicyPlanState,
  type PolicyProfilePlan,
  type PolicyRowPlan,
} from "./types";

const WRAP = { overflowWrap: "anywhere", minWidth: 0 } as const;
const FIELD_LABEL: Record<string, string> = { description: "Description", mode: "Mode", target_kind: "Reach" };

/** @param state A plan state. @returns Its pill. */
function StateBadge({ state }: { state: PolicyPlanState }) {
  return <Badge tone={POLICY_PLAN_STATE_TONE[state]}>{POLICY_PLAN_STATE_LABEL[state]}</Badge>;
}

/** @param row A policy row of the plan. @returns Its line with the values that differ or were asked for. */
function RowLine({ row }: { row: PolicyRowPlan }) {
  const lines = rowChangeLines(row);
  return (
    <li data-stress-row style={WRAP}>
      <StateBadge state={row.state} /> <strong>{row.policy_name}</strong>: <span style={WRAP}>{row.row_key || "policy"}</span>
      {row.reason && <span className="text-muted" style={WRAP}> — {row.reason}</span>}
      {lines.length > 0 && (
        <ul style={{ margin: 0, paddingLeft: "1.25rem" }}>
          {lines.map((line, index) => <li key={index} style={WRAP}>{line}</li>)}
        </ul>
      )}
    </li>
  );
}

/**
 * @param profile One profile of the plan.
 * @param name The heading, the profile's name in the file and where it goes.
 */
function ProfileSection({ profile }: { profile: PolicyProfilePlan }) {
  // A profile a Replace import removes has no name in the file.
  const renamed = profile.file_name !== "" && profile.target_name !== profile.file_name;
  return (
    <li data-stress-row style={WRAP}>
      <StateBadge state={profile.state} />{" "}
      <strong style={WRAP}>{profile.file_name || profile.target_name}</strong>
      {renamed && <span style={WRAP}> into {profile.target_name}</span>}
      {profile.reason && <p className="text-muted" style={{ margin: 0, ...WRAP }}>{profile.reason}</p>}
      <ul style={{ margin: 0, paddingLeft: "1.25rem" }} aria-label={`Changes to ${profile.target_name}`}>
        {profile.fields.map((field) => (
          <li key={field.field} style={WRAP}>
            <StateBadge state={field.state} /> {FIELD_LABEL[field.field] ?? field.field}:{" "}
            {field.before === null ? field.after ?? "none" : `${field.before} → ${field.after ?? "none"}`}
            {field.reason && <span className="text-muted"> — {field.reason}</span>}
          </li>
        ))}
        {profile.reach.map((reach) => (
          <li key={`${reach.kind}-${reach.project_code}`} style={WRAP}>
            <StateBadge state={reach.state} /> {reach.kind === "target" ? "Reaches" : "Exempts"} {reach.project_name ?? reach.project_code}
            {reach.include_children ? " and its nested projects" : ""}
            {reach.reason && <span className="text-muted" style={WRAP}> — {reach.reason}</span>}
          </li>
        ))}
        {profile.rows.map((row) => <RowLine key={`${row.policy_key}:${row.row_key}`} row={row} />)}
        {profile.warnings.map((warning) => <li key={warning} className="text-muted" style={WRAP}>{warning}</li>)}
      </ul>
    </li>
  );
}

/**
 * @param profiles The plan's profiles.
 * @param ownPolicies The project's own policy of the plan, when the file carries it.
 * @param warnings File-level notes.
 */
export function PolicyPlanView({
  profiles, ownPolicies, warnings,
}: {
  profiles: PolicyProfilePlan[];
  ownPolicies: { state: PolicyPlanState; reason: string | null; rows: PolicyRowPlan[]; warnings: string[] } | null;
  warnings: string[];
}) {
  return (
    <div className="stack" aria-label="What the import does">
      <ul className="stack" style={{ margin: 0, paddingLeft: "1.25rem" }} aria-label="Profiles in the file">
        {profiles.map((profile) => <ProfileSection key={`${profile.file_name}:${profile.target_name}`} profile={profile} />)}
      </ul>
      {ownPolicies && (
        <div>
          <strong>The project&apos;s own policy</strong> <StateBadge state={ownPolicies.state} />
          {ownPolicies.reason && <p className="text-muted" style={{ margin: 0, ...WRAP }}>{ownPolicies.reason}</p>}
          <ul style={{ margin: 0, paddingLeft: "1.25rem" }} aria-label="Changes to the project's own policy">
            {ownPolicies.rows.map((row) => <RowLine key={`${row.policy_key}:${row.row_key}`} row={row} />)}
            {ownPolicies.warnings.map((warning) => <li key={warning} className="text-muted" style={WRAP}>{warning}</li>)}
          </ul>
        </div>
      )}
      {warnings.map((warning) => <p key={warning} className="text-muted" style={{ margin: 0, ...WRAP }}>{warning}</p>)}
    </div>
  );
}
