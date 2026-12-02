/**
 * Module: components/ModuleRecordCards
 *
 * One card an installed module adds to every record detail page (`TierAModuleDefinition.recordDetailCards`).
 * `DetailLayout` draws one per card of each module enabled for the record's project and orders them with the page's own
 * cards by the `rank` prop, so no page names a module. The card itself decides what it shows, including nothing.
 */
import type { RecordDetailCardDef } from "../modules/types";
import type { DetailRank } from "./detailCardOrder";

/** The record a detail page is about. */
export interface DetailRecord {
  projectId: string;
  artefactType: string;
  artefactId: string;
}

/**
 * @param card The module's card.
 * @param record The page's record.
 * @param rank Where the card sits in the page's card order.
 */
export function ModuleRecordCard({ card, record }: { card: RecordDetailCardDef; record: DetailRecord; rank: DetailRank }) {
  return <>{card.render(record)}</>;
}
