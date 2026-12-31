/**
 * Module: components/RecordSectionCard
 *
 * The card of a settings menu section that holds a list and shows an opened record in the list's place
 * (docs/ux-style-guide.md, "Pattern: navigation controls").
 *
 * Responsibilities: name the section in a heading while the list is shown, and leave the heading out while a record is
 * open, whose own header (`RecordHeader`) names it and links back to the list by the same words.
 *
 * Dependencies: `CollapsibleSection`.
 */
import type { ReactNode } from "react";

import { CollapsibleSection } from "./CollapsibleSection";

/**
 * @param sectionKey The section's key.
 * @param title The section's name, the same as its menu entry.
 * @param recordOpen Whether a record is shown in the list's place.
 * @param children The list, or the opened record.
 */
export function RecordSectionCard({
  sectionKey, title, recordOpen, children,
}: { sectionKey: string; title: string; recordOpen: boolean; children: ReactNode }) {
  if (recordOpen) return <div className="card">{children}</div>;
  return <CollapsibleSection sectionKey={sectionKey} title={title} collapsible={false} headingActions>{children}</CollapsibleSection>;
}
