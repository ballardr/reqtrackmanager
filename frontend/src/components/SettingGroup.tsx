/**
 * Module: components/SettingGroup
 *
 * One collapsible group of settings (a layout's Header, a custom table's Borders), the same bar wherever a form is
 * arranged in groups.
 *
 * Responsibilities: a closed-by-default `CollapsibleSection` (state remembered per person under `sectionKey`) that shows
 * a danger "N problems" pill, and stays open, when the server reported a problem inside the group.
 *
 * Design decision: arrangement only. The caller decides which settings are in the group and how many have a problem
 * (`LayoutSettingGroup` and `ReportLayoutBlockForm` both use this component). The bar shows no count of changed
 * settings: what a group holds is read by opening it.
 */
import type { ReactNode } from "react";

import { useStrings } from "../context/TerminologyContext";
import { CollapsibleSection } from "./CollapsibleSection";

/**
 * @param sectionKey What the open/closed choice is remembered under.
 * @param title The group's name on its bar.
 * @param defaultOpen Whether it starts open until the person chooses.
 * @param problems How many server problems are about its settings (holds it open).
 * @param children The group's fields.
 */
export function SettingGroup({
  sectionKey, title, defaultOpen = false, problems = 0, children,
}: {
  sectionKey: string;
  title: string;
  defaultOpen?: boolean;
  problems?: number;
  children: ReactNode;
}) {
  const text = useStrings().pageSetup;
  return (
    <CollapsibleSection
      sectionKey={sectionKey} title={title} variant="plain" defaultCollapsed={!defaultOpen}
      problem={problems > 0 ? text.groupProblem(problems) : undefined}
    >
      {children}
    </CollapsibleSection>
  );
}
