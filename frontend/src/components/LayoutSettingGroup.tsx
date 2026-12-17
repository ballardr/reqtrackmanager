/**
 * Module: components/LayoutSettingGroup
 *
 * One group of a layout's settings (Page, Margins, Header, Footer, Look ...), drawn the same way in the Blocks
 * view's layout panel and the text view's page setup dialog. Arrangement only: the fields are the callers', and the
 * group table lives in `utils/reportLayoutSettingGroups`.
 *
 * Each group is a closed-by-default `CollapsibleSection` (state remembered per person under
 * `layoutSettings:<group>`; Page and Margins start open on a layout not yet published beyond its first version).
 * Its bar shows only a danger "N problems" pill, which holds the group open when the server reported a problem inside it.
 */
import type { ReactNode } from "react";

import { useStrings } from "../context/TerminologyContext";
import { LAYOUT_SETTING_GROUPS, type LayoutSettingGroupKey } from "../utils/reportLayoutSettingGroups";
import { SettingGroup } from "./SettingGroup";

/**
 * @param group Which group this is.
 * @param newLayout Whether the layout is new, which opens the groups that `opensOnNewLayout`.
 * @param problems How many server problems are about its settings (holds it open).
 * @param children The group's fields.
 */
export function LayoutSettingGroup({
  group, newLayout = false, problems = 0, children,
}: {
  group: LayoutSettingGroupKey;
  newLayout?: boolean;
  problems?: number;
  children: ReactNode;
}) {
  const text = useStrings().pageSetup;
  const opensOnNewLayout = LAYOUT_SETTING_GROUPS.find((g) => g.key === group)?.opensOnNewLayout ?? false;
  return (
    <SettingGroup
      sectionKey={`layoutSettings:${group}`} title={text.groups[group]}
      defaultOpen={newLayout && opensOnNewLayout} problems={problems}
    >
      {children}
    </SettingGroup>
  );
}
