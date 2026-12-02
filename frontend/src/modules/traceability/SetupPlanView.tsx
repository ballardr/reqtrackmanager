/**
 * Module: modules/traceability/SetupPlanView
 *
 * What a module setup file import does, as the server's preview or result: each section of the file with its state and,
 * under it, every setting or row with its state and, for a change, the values before and after; the governance policy
 * section is drawn as the policy plan (`PolicyPlanView`); then the notes about what could not be resolved.
 *
 * Responsibilities: draw the whole of the server's plan, never a summary, so nobody applies a change they were not shown. It
 * writes nothing and holds no choice.
 *
 * Design decisions: nested lists with wrapping text, as `ProjectChangeList` and `PolicyPlanView`, because a row holds text a
 * person typed (a profile or project name) that must never change the shape of the dialog; an unchanged or kept row is
 * listed on one line so a large file stays readable. A section's reason (why it was skipped or refused) is always shown.
 *
 * Dependencies: `Badge`, `PolicyPlanView`, `setupFile` (row lines), `types` (state labels).
 */
import { Badge } from "../../components/Badge";
import { PolicyPlanView } from "./PolicyPlanView";
import { POLICY_SECTION_KEY, setupRowLines } from "./setupFile";
import {
  SETUP_ROW_STATE_LABEL,
  SETUP_ROW_STATE_TONE,
  SETUP_SECTION_STATE_LABEL,
  SETUP_SECTION_STATE_TONE,
  type PolicyPlan,
  type SetupPlan,
  type SetupRowPlan,
  type SetupSectionPlan,
} from "./types";

const WRAP = { overflowWrap: "anywhere", minWidth: 0 } as const;
const NESTED = { margin: 0, paddingLeft: "1.25rem" } as const;

/** @param row A row of a section. @returns Its line with the values that differ or were asked for. */
function RowLine({ row }: { row: SetupRowPlan }) {
  const lines = setupRowLines(row);
  return (
    <li data-stress-row style={WRAP}>
      <Badge tone={SETUP_ROW_STATE_TONE[row.state]}>{SETUP_ROW_STATE_LABEL[row.state]}</Badge> <strong style={WRAP}>{row.label}</strong>
      {row.reason && <span className="text-muted" style={WRAP}> — {row.reason}</span>}
      {lines.length > 0 && (
        <ul style={NESTED}>
          {lines.map((line, index) => <li key={index} style={WRAP}>{line}</li>)}
        </ul>
      )}
    </li>
  );
}

/** @param section One section of the plan. @returns Its heading, state, reason, rows and notes. */
function SectionItem({ section }: { section: SetupSectionPlan }) {
  const policy = section.key === POLICY_SECTION_KEY && section.detail ? (section.detail as unknown as PolicyPlan) : null;
  return (
    <li data-stress-row style={WRAP}>
      <Badge tone={SETUP_SECTION_STATE_TONE[section.state]}>{SETUP_SECTION_STATE_LABEL[section.state]}</Badge>{" "}
      <strong style={WRAP}>{section.name}</strong>
      {section.reason && <p className="text-muted" style={{ margin: 0, ...WRAP }}>{section.reason}</p>}
      {policy ? (
        <PolicyPlanView profiles={policy.profiles} ownPolicies={policy.own_policies} warnings={policy.warnings} />
      ) : (
        <>
          {section.rows.length > 0 && (
            <ul style={NESTED} aria-label={`Changes to ${section.name}`}>
              {section.rows.map((row) => <RowLine key={row.key} row={row} />)}
            </ul>
          )}
          {section.warnings.map((warning) => <p key={warning} className="text-muted" style={{ margin: 0, ...WRAP }}>{warning}</p>)}
        </>
      )}
    </li>
  );
}

/**
 * @param plan The server's plan.
 */
export function SetupPlanView({ plan }: { plan: SetupPlan }) {
  return (
    <div className="stack" aria-label="What the import does">
      <ul className="stack" style={{ margin: 0, paddingLeft: "1.25rem" }} aria-label="Sections in the file">
        {plan.sections.map((section) => <SectionItem key={section.key} section={section} />)}
      </ul>
      {plan.warnings.map((warning) => <p key={warning} className="text-muted" style={{ margin: 0, ...WRAP }}>{warning}</p>)}
    </div>
  );
}
