/**
 * Module: modules/workflow_capture/ProposalsPanel
 *
 * The proposals drawn up from a workflow, as a tab of the page's aside card beside Links: each as a link with its state
 * and, once adopted, when.
 *
 * Responsibilities:
 * - List the proposals the viewer may open, with their status, perspective and adoption time.
 * - Offer the comparison with them and Derive proposal, through one actions menu.
 *
 * Design decisions: the list is whatever the server returned (it omits what the viewer cannot open), so the tab never
 * names a hidden proposal; Compare and Derive proposal are also rows of the page's actions menu, so neither depends on
 * the tab being present.
 *
 * External dependencies: `ActionMenu`, `WorkflowRefLink`; `proposalsTab` builds the aside tab.
 */
import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { BadgeList } from "../../components/BadgeList";
import { ItemRow } from "../../components/ItemRow";
import type { WorkflowScope } from "./api";
import { PERSPECTIVE_LABEL, WORKFLOW_STATUS_LABEL, WORKFLOW_STATUS_TONE, type Proposal } from "./types";
import { WorkflowRefLink } from "./WorkflowRefLink";

/**
 * @param proposals The proposals to list.
 * @param scope The project or organisation the page is in.
 */
export function ProposalList({ proposals, scope }: { proposals: Proposal[]; scope: WorkflowScope }) {
  return (
    <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label="Proposals">
      {proposals.map((proposal) => (
        <ItemRow as="li" key={proposal.id} data-stress-row>
          <div className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
            <WorkflowRefLink record={proposal} scope={scope} />
            <BadgeList>
              {proposal.status && <Badge tone={WORKFLOW_STATUS_TONE[proposal.status]}>{WORKFLOW_STATUS_LABEL[proposal.status]}</Badge>}
              {proposal.perspective && <Badge tone="muted">{PERSPECTIVE_LABEL[proposal.perspective]}</Badge>}
              {proposal.adopted_at && <Badge tone="accent">{`Adopted ${new Date(proposal.adopted_at).toLocaleDateString()}`}</Badge>}
            </BadgeList>
          </div>
        </ItemRow>
      ))}
    </ul>
  );
}

/**
 * The tab's content: the actions menu (when it has a row) above the list.
 *
 * @param proposals The proposals to list.
 * @param scope The project or organisation the page is in.
 * @param actions Rows of the tab's actions menu; the menu is absent when empty.
 */
export function ProposalsPanel({
  proposals, scope, actions,
}: { proposals: Proposal[]; scope: WorkflowScope; actions: ActionMenuItem[] }) {
  return (
    <div className="stack" style={{ gap: "var(--space-2)" }}>
      {actions.length > 0 && (
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <ActionMenu triggerLabel="Proposal actions" size="sm" items={actions} />
        </div>
      )}
      <ProposalList proposals={proposals} scope={scope} />
    </div>
  );
}
