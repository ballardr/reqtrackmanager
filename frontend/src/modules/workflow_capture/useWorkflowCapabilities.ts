/**
 * Module: modules/workflow_capture/useWorkflowCapabilities
 *
 * What the viewer may do with workflows in a project or in the organisation, for the controls of a list that appear only
 * for someone who may author (New workflow, Import BPMN file).
 *
 * External dependencies: the module's API.
 */
import { useEffect, useState } from "react";

import type { WorkflowApi, WorkflowScope } from "./api";
import type { Capabilities } from "./types";

/** What the viewer may do in the scope; nothing until it is read, or when it cannot be. */
export function useWorkflowCapabilities(client: WorkflowApi, scope: WorkflowScope): Capabilities | null {
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const id = scope.kind === "project" ? scope.projectId : scope.organizationId;
  useEffect(() => {
    let live = true;
    const asked: WorkflowScope = scope.kind === "project" ? { kind: "project", projectId: id } : { kind: "org", organizationId: id };
    client.capabilities(asked).then((found) => { if (live) setCapabilities(found); }).catch(() => undefined);
    return () => { live = false; };
  }, [client, scope.kind, id]);
  return capabilities;
}
