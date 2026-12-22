/**
 * Module: components/ActionResultsCard
 *
 * The result of an action for each requirement it serves: Passed, Failed or not recorded, with an optional note. An
 * action has no outcome state of its own; the results are recorded separately, one per requirement, and an action that
 * serves no requirement has one result of its own.
 *
 * Responsibilities:
 * - List the requirements the action serves (`GET .../actions/{id}/requirements`) with a result select and a note each.
 * - Record, replace or clear a result (`PUT` / `DELETE .../actions/{id}/results`) and report the updated action.
 *
 * Design decisions: the select and note are inline controls in a row of fixed-width cells so long requirement names
 * never change the row's shape (`CellText`); clearing a result also clears its note, as the server does.
 *
 * External dependencies: `api`, `useStrings`, `InlineSelect`, `InlineTextInput`, `CellText`.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api/client";
import type { ActionResult, ActionResultValue, LinkedRequirement, RequirementAction } from "../api/types";
import { ACTION_RESULT_LABEL } from "../api/types";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useStrings } from "../context/TerminologyContext";
import { CellText } from "./CellText";
import { DetailCard } from "./DetailCard";
import { InlineTextInput } from "./FormFields";
import { InlineSelect } from "./LabeledSelect";
import { RecordCode } from "./RecordCode";

type Choice = ActionResultValue | "none";

/**
 * @param projectId The project the action belongs to.
 * @param action The action, whose `results` are shown.
 * @param disabled True for an archived action or a person who may not edit: the results are read-only.
 * @param onChanged Receives the updated action after a result is recorded or cleared.
 */
export function ActionResultsCard({
  projectId, action, disabled, onChanged,
}: {
  projectId: string;
  action: RequirementAction;
  disabled?: boolean;
  onChanged: (updated: RequirementAction) => void;
}) {
  const strings = useStrings();
  const { showToast } = useToast();
  const [requirements, setRequirements] = useState<LinkedRequirement[] | null>(null);

  useEffect(() => {
    let active = true;
    api.get<LinkedRequirement[]>(`/api/v1/projects/${projectId}/actions/${action.id}/requirements`)
      .then((rows) => active && setRequirements(rows))
      .catch(() => active && setRequirements([]));
    return () => {
      active = false;
    };
  }, [projectId, action.id, action.result_summary.uses]);

  if (requirements === null) return null;
  const resultOf = (requirementId: string | null): ActionResult | undefined =>
    action.results.find((r) => r.requirement_id === requirementId);
  const base = `/api/v1/projects/${projectId}/actions/${action.id}/results`;

  async function record(requirementId: string | null, result: ActionResultValue, note: string | null) {
    try {
      onChanged(await api.put<RequirementAction>(base, { requirement_id: requirementId, result, note }));
      showToast(strings.actions.resultRecorded);
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  async function clear(requirementId: string | null) {
    try {
      onChanged(await api.delete<RequirementAction>(`${base}${requirementId ? `?requirement_id=${requirementId}` : ""}`));
      showToast(strings.actions.resultCleared);
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  const rows: { id: string | null; label: React.ReactNode; name: string }[] = requirements.length === 0
    ? [{ id: null, label: <span className="text-muted">{strings.actions.noRequirementServed}</span>, name: strings.actions.title }]
    : requirements.map((r) => ({
      id: r.id,
      label: <Link to={`/projects/${projectId}/requirements/${r.id}`}><RecordCode code={r.unique_code} /> — {r.name}</Link>,
      name: `${r.unique_code} ${r.name}`,
    }));

  return (
    <DetailCard
      heading={strings.actions.results}
      help={strings.help.actionResults}
      rank="body"
    >
      <div className="stack">
        {rows.map((row) => {
          const stored = resultOf(row.id);
          const choice: Choice = stored?.result ?? "none";
          return (
            <div key={row.id ?? "none"} className="row" style={{ gap: "var(--space-3)" }} data-stress-row>
              <div style={{ flex: "1 1 0", minWidth: 0 }}><CellText lines={2}>{row.label}</CellText></div>
              <InlineSelect<Choice>
                ariaLabel={strings.actions.resultFor(row.name)} value={choice} disabled={disabled} placeholder={null} fixedWidth="9rem"
                options={[
                  { value: "none", label: strings.actions.notRecorded },
                  { value: "passed", label: ACTION_RESULT_LABEL.passed },
                  { value: "failed", label: ACTION_RESULT_LABEL.failed },
                ]}
                onChange={(next) => (next === "none" ? void clear(row.id) : void record(row.id, next, stored?.note ?? null))}
              />
              <div style={{ flex: "1 1 0", minWidth: 0 }}>
                <InlineTextInput
                  ariaLabel={strings.actions.resultNoteFor(row.name)} placeholder={strings.actions.resultNote}
                  value={stored?.note ?? ""} disabled={disabled || !stored} commitOnBlur
                  onChange={(note) => stored && void record(row.id, stored.result, note.trim() === "" ? null : note)}
                />
              </div>
            </div>
          );
        })}
      </div>
    </DetailCard>
  );
}
