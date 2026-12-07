/**
 * Module: components/periodFilterChips
 *
 * The labels of `PeriodFilter`'s presets and the active-filter chip a chosen period shows in `FilteredList`'s toolbar,
 * kept beside the filter so a list names the period the same way in its field and in its chip.
 */
import { t } from "../i18n/strings";
import type { PeriodKey } from "../utils/historyPeriod";
import type { ActiveFilter } from "./FilteredList";

const strings = t();

/** The text of each period preset. */
export const PERIOD_LABEL: Record<PeriodKey, string> = {
  today: strings.history.periodToday,
  week: strings.history.periodWeek,
  month: strings.history.periodMonth,
  custom: strings.history.periodCustom,
};

/**
 * @param period The chosen preset, or `""` for any time.
 * @param clear Returns the period (and a custom range) to any time.
 * @returns The chip for the period, none when any time is chosen.
 */
export function periodFilterChips(period: PeriodKey | "", clear: () => void): ActiveFilter[] {
  return period ? [{ key: "period", label: `${strings.history.period}: ${PERIOD_LABEL[period]}`, onRemove: clear }] : [];
}
