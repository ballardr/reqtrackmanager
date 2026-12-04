/**
 * Module: components/StageReviewResponses
 *
 * The stage reviews a stakeholder may respond to, on the Project status page.
 *
 * Responsibilities: list each stage whose server answer says the caller may respond to its open review
 * (`can_respond_review`), with its review deadline and the Approve and Reject responses; show nothing when there is none.
 *
 * Design decisions: the server alone decides who may respond (`can_respond_review`, enforced again by the response
 * route), so the page offers the response without project administration, which a stakeholder cannot open. The labels
 * are the administration page's own (`strings.admin.respondApprove`, `respondReject`).
 */
import { api } from "../api/client";
import type { ProjectStage } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useMutation } from "../hooks/useMutation";
import { CellText } from "./CellText";

/**
 * @param projectId The project.
 * @param stages The project's stages, in order.
 * @param onResponded Called after a response is recorded, so the host reloads.
 */
export function StageReviewResponses({
  projectId, stages, onResponded,
}: {
  projectId: string;
  stages: ProjectStage[];
  onResponded: () => void;
}) {
  const strings = useStrings();
  const run = useMutation();
  const open = stages.filter((stage) => stage.can_respond_review && stage.review_deadline);
  if (open.length === 0) return null;

  async function respond(stageId: string, response: "approved" | "rejected") {
    const url = `/api/v1/projects/${projectId}/stages/${stageId}/review-response`;
    if (await run(() => api.post(url, { response }), "respond", "{stage} review")) onResponded();
  }

  return (
    <section className="card stack" aria-label={strings.stagePhases.reviewsHeading}>
      <h2 style={{ margin: 0, fontSize: "1.1rem" }}>{strings.stagePhases.reviewsHeading}</h2>
      {open.map((stage) => (
        <div key={stage.id} className="row" data-stress-row role="group" aria-label={strings.stagePhases.reviewRowAria(stage.name)}
          style={{ justifyContent: "space-between" }}>
          <div style={{ minWidth: 0, flex: 1 }}>
            <CellText lines={2}>{stage.name}</CellText>
            <span className="text-muted">{strings.stagePhases.reviewRespondBy(new Date(stage.review_deadline!).toLocaleString())}</span>
          </div>
          <div className="row" style={{ flex: "none" }}>
            <button className="btn" onClick={() => void respond(stage.id, "approved")}>{strings.admin.respondApprove}</button>
            <button className="btn btn-danger" onClick={() => void respond(stage.id, "rejected")}>{strings.admin.respondReject}</button>
          </div>
        </div>
      ))}
    </section>
  );
}
