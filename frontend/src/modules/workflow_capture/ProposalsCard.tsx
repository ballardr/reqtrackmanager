/**
 * Module: modules/workflow_capture/ProposalsCard
 *
 * The proposals drawn up from a workflow, on its page: each as a link with its state and, once adopted, when.
 *
 * Responsibilities:
 * - List the proposals the viewer may open, with their status, perspective and adoption time.
 * - Offer the comparison of the workflow with its proposals.
 *
 * Design decisions: the list is whatever the server returned (it omits what the viewer cannot open), so the card never
 * names a hidden proposal; the card is absent when there are none.
 *
 * External dependencies: `DetailCard`, `WorkflowRefLink`.
 */
import { Link } from "react-router-dom";

import { Badge } from "../../components/Badge";
import { BadgeList } from "../../components/BadgeList";
import { DetailCard } from "../../components/DetailCard";
import { ItemRow } from "../../components/ItemRow";
import type { WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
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
 * @param proposals The proposals to list.
 * @param scope The project or organisation the page is in.
 * @param comparePath The address of the comparison page, when one can be offered.
 */
export function ProposalsCard({
  proposals, scope, comparePath,
}: { proposals: Proposal[]; scope: WorkflowScope; comparePath?: string }) {
  if (proposals.length === 0) return null;
  return (
    <DetailCard
      heading="Proposals" help={WORKFLOW_HELP.proposals} rank="body"
      action={comparePath ? <Link className="btn btn-sm" to={comparePath}>Compare</Link> : undefined}
    >
      <ProposalList proposals={proposals} scope={scope} />
    </DetailCard>
  );
}
