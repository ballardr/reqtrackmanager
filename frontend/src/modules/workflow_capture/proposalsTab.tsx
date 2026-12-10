/**
 * Module: modules/workflow_capture/proposalsTab
 *
 * Builds the workflow page's Proposals tab for `DetailLayout`'s `extraTabs`: beside Links, labelled with the count of
 * proposals, and absent while there are none so a workflow without proposals has the same quiet aside as any record.
 * Compare and Derive proposal are also rows of the page's actions menu, so neither depends on the tab being present.
 */
import { GitCompare, Plus } from "lucide-react";

import type { ActionMenuItem } from "../../components/ActionMenu";
import type { DetailAsideTab } from "../../components/DetailLayout";
import type { WorkflowScope } from "./api";
import { ProposalsPanel } from "./ProposalsPanel";
import type { Proposal } from "./types";

const PROPOSALS_TAB_KEY = "proposals";

/**
 * @param proposals The proposals drawn up from the workflow.
 * @param scope The project or organisation the page is in.
 * @param compare The comparison page's menu row (the page words it for the workflow's perspective); omitted where it cannot be offered.
 * @param onDerive Opens Derive proposal; omitted for someone who may not author.
 * @returns The tab for `DetailLayout`'s `extraTabs` (its label carries the count), or null when there are no proposals.
 */
export function proposalsTab({
  proposals, scope, compare, onDerive,
}: { proposals: Proposal[]; scope: WorkflowScope; compare?: { label: string; onSelect: () => void }; onDerive?: () => void }): DetailAsideTab | null {
  if (proposals.length === 0) return null;
  const actions: ActionMenuItem[] = [
    ...(compare ? [{ label: compare.label, icon: <GitCompare aria-hidden="true" />, onSelect: compare.onSelect }] : []),
    ...(onDerive ? [{ label: "Derive proposal", icon: <Plus aria-hidden="true" />, onSelect: onDerive }] : []),
  ];
  return {
    key: PROPOSALS_TAB_KEY,
    label: `Proposals (${proposals.length})`,
    content: <ProposalsPanel proposals={proposals} scope={scope} actions={actions} />,
  };
}
