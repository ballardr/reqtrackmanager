/**
 * Module: modules/workflow_capture/StepRedirect
 *
 * A step has no page of its own: its address (from a link or a search result) opens its workflow's page with the step
 * marked, for a project or the organisation.
 */
import { useEffect, useState } from "react";
import { Navigate, useParams } from "react-router-dom";

import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { workflowApi, type WorkflowApi } from "./api";

/** @param client The API to use; defaults to the live one (a story injects its own). */
export function StepRedirect({ client = workflowApi }: { client?: WorkflowApi }) {
  const { projectId, organizationId, stepId = "" } = useParams<{ projectId: string; organizationId: string; stepId: string }>();
  const [target, setTarget] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    const scope = projectId ? { kind: "project" as const, projectId } : { kind: "org" as const, organizationId: organizationId ?? "" };
    client.step(scope, stepId)
      .then((step) => {
        if (!live) return;
        const page = projectId
          ? `/projects/${projectId}/modules/workflow_capture/${step.workflow_id}`
          : `/orgs/${organizationId}/modules/workflow_capture/workflows/${step.workflow_id}`;
        setTarget(`${page}?step=${step.id}`);
      })
      .catch((err) => { if (live) setError(toErrorMessage(err, "This step could not be found, or you do not have access to it.")); });
    return () => { live = false; };
  }, [client, projectId, organizationId, stepId]);

  if (error) return <p className="text-muted">{error}</p>;
  return target ? <Navigate to={target} replace /> : <Spinner />;
}
