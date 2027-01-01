/**
 * Module: modules/decisions/comparisons/RecommendedOptionsField
 *
 * The choice of the options a comparison recommends, each with its place in the result, for the recommend and conclude dialogs.
 *
 * External dependencies: `MultiSelectDropdown`.
 */
import { FieldCaption } from "../../../components/FieldHelp";
import { MultiSelectDropdown } from "../../../components/MultiSelectDropdown";
import { COMPARISONS_HELP } from "./help";
import { OPTION_STATE_LABEL } from "./types";
import type { RankedOption } from "./types";

/** More options than this get a filter box in the list. */
const FILTER_FROM = 10;

/**
 * @param options Every option with its place in the result.
 * @param chosen The ids of the recommended ones.
 * @param onChange Receives the new ids.
 */
export function RecommendedOptionsField({ options, chosen, onChange }: {
  options: RankedOption[]; chosen: string[]; onChange: (chosen: string[]) => void;
}) {
  return (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <FieldCaption label="Recommended options" help={COMPARISONS_HELP.recommendedOptions} htmlFor="recommended-options" />
      <MultiSelectDropdown
        id="recommended-options" triggerLabel="Recommended options" emptyLabel="No option recommended"
        filterable={options.length > FILTER_FROM} summaryMaxLength={60}
        options={options.map((o) => ({
          value: o.option_id, label: o.label, checked: chosen.includes(o.option_id), optionLabel: `Recommend ${o.label}`,
          hint: o.rank === null ? OPTION_STATE_LABEL[o.state] : `Rank ${o.rank}`,
          onToggle: () => onChange(chosen.includes(o.option_id) ? chosen.filter((id) => id !== o.option_id) : [...chosen, o.option_id]),
        }))}
      />
    </div>
  );
}
