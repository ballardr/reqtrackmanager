/**
 * Module: modules/decisions/comparisons/ConcludeComparisonDialog
 *
 * Concludes a comparison: which options it recommends, why where they are not the highest ranked, and the result in words.
 *
 * Responsibilities: read the result and what the conclusion would rest on when the dialog opens, state the warnings, and hand
 * the values to the page.
 *
 * Design decisions:
 * - A warning never stops a conclusion; only a missing reason does, because the next reader has no other way to learn why a
 *   lower-ranked option was preferred.
 * - The reason appears only while the choice needs one, and its requirement is worked out as options are ticked.
 *
 * External dependencies: `Modal`, `MultiSelectDropdown`, `Notice`, `recommendation`.
 */
import { useState } from "react";

import { FieldCaption } from "../../../components/FieldHelp";
import { FormActions } from "../../../components/FormActions";
import { TextAreaField } from "../../../components/FormFields";
import { LoadFailed } from "../../../components/LoadFailed";
import { Modal } from "../../../components/Modal";
import { MultiSelectDropdown } from "../../../components/MultiSelectDropdown";
import { Notice } from "../../../components/Notice";
import { Spinner } from "../../../components/Spinner";
import { toErrorMessage } from "../../../context/ToastContext";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { useRecordCode } from "../../../hooks/useRecordCode";
import { getConclusionCheck, getRanking } from "./api";
import { COMPARISONS_HELP } from "./help";
import { needsReason } from "./recommendation";
import { OPTION_STATE_LABEL } from "./types";
import type { Comparison, ConcludeValues, ConclusionWarning, RankedOption } from "./types";

/** More options than this get a filter box in the list. */
const FILTER_FROM = 10;

/** The warnings of a conclusion, for the person who concludes or approves. Nothing is drawn when there are none. */
export function ConclusionWarnings({ warnings }: { warnings: ConclusionWarning[] }) {
  if (warnings.length === 0) return null;
  return (
    <Notice tone="warning" title="This conclusion rests on incomplete information" label="Conclusion warnings">
      <ul>{warnings.map((w) => <li key={w.kind}>{w.text}</li>)}</ul>
    </Notice>
  );
}

/**
 * @param projectId The comparison's project.
 * @param comparison The comparison in progress.
 * @param error The message of the last refused attempt.
 * @param onConclude Receives the values; the page makes the request.
 * @param onCancel Closes the dialog.
 */
export function ConcludeComparisonDialog({ projectId, comparison, error, onConclude, onCancel }: {
  projectId: string;
  comparison: Comparison;
  error?: string | null;
  onConclude: (values: ConcludeValues) => void;
  onCancel: () => void;
}) {
  const recordCode = useRecordCode();
  const [loaded, setLoaded] = useState<{ options: RankedOption[]; warnings: ConclusionWarning[]; withheld: boolean } | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string[]>(comparison.recommended_options.map((o) => o.id));
  const [reason, setReason] = useState(comparison.recommendation_reason ?? "");
  const [summary, setSummary] = useState(comparison.summary ?? "");
  const [recommendation, setRecommendation] = useState(comparison.recommendation ?? "");

  const load = async () => {
    try {
      const [ranking, check] = await Promise.all([getRanking(projectId, comparison.id), getConclusionCheck(projectId, comparison.id)]);
      setLoaded({ options: ranking.options, warnings: check.warnings, withheld: check.scores_withheld });
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "Could not load the result of this comparison."));
    }
  };
  useLoadOnChange(load, [projectId, comparison.id, comparison.row_version]);

  const options = loaded?.options ?? [];
  const reasonNeeded = needsReason(options, chosen);
  const toggle = (id: string) => setChosen((now) => (now.includes(id) ? now.filter((other) => other !== id) : [...now, id]));

  return (
    <Modal title={`Conclude ${recordCode.code(comparison.unique_code)}`} onClose={onCancel} size="lg">
      <div className="stack">
        {failure && <LoadFailed message={failure} onRetry={() => { setFailure(null); void load(); }} />}
        {!failure && !loaded && <Spinner />}
        {loaded?.withheld && (
          <Notice tone="warning">The evaluators' scores are sealed. A moderator opens them before the comparison can be concluded.</Notice>
        )}
        {loaded && !loaded.withheld && (
          <>
            <ConclusionWarnings warnings={loaded.warnings} />
            {options.length > 0 && (
              <div className="stack" style={{ gap: "var(--space-1)" }}>
                <FieldCaption label="Recommended options" help={COMPARISONS_HELP.recommendedOptions} htmlFor="recommended-options" />
                <MultiSelectDropdown
                  id="recommended-options" triggerLabel="Recommended options" emptyLabel="No option recommended"
                  filterable={options.length > FILTER_FROM} summaryMaxLength={60}
                  options={options.map((o) => ({
                    value: o.option_id, label: o.label, checked: chosen.includes(o.option_id), optionLabel: `Recommend ${o.label}`,
                    hint: o.rank === null ? OPTION_STATE_LABEL[o.state] : `Rank ${o.rank}`, onToggle: () => toggle(o.option_id),
                  }))}
                />
              </div>
            )}
            {reasonNeeded && (
              <TextAreaField
                markdown="math" required label="Reason for the recommendation" help={COMPARISONS_HELP.recommendationReason}
                value={reason} onChange={setReason}
              />
            )}
            <TextAreaField markdown="math" label="Summary" help={COMPARISONS_HELP.summary} value={summary} onChange={setSummary} />
            <TextAreaField
              markdown="math" label="Recommendation" help={COMPARISONS_HELP.recommendation} value={recommendation} onChange={setRecommendation}
            />
          </>
        )}
        <FormActions
          error={error} onCancel={onCancel} saveLabel="Conclude" saveDisabled={!loaded || loaded.withheld || (reasonNeeded && !reason.trim())}
          onSave={() => onConclude({
            recommended_option_ids: chosen, recommendation_reason: reasonNeeded ? reason : null,
            summary: summary || null, recommendation: recommendation || null,
          })}
        />
      </div>
    </Modal>
  );
}
