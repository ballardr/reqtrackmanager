/**
 * Module: modules/workflow_capture/EditorHost
 *
 * A host for the stories of the views and panels that edit a workflow's content: it holds the content in a real
 * `useWorkflowEditor`, as the workflow page does, and gives the editor to its child.
 *
 * Design decisions:
 * - The workflow is held in state and replaced by the fake API's answers to `refresh`, so a save re-reads what the story
 *   made it return.
 * - Used by stories and specs only; no page imports it.
 *
 * External dependencies: `useWorkflowEditor`, the module's API.
 */
import { useCallback, useMemo, useState, type ReactNode } from "react";

import type { WorkflowApi, WorkflowScope } from "./api";
import { useWorkflowEditor, type WorkflowEditor } from "./useWorkflowEditor";
import type { WorkflowContent, WorkflowDetail } from "./types";

/**
 * @param client The module's API (a story's fake).
 * @param scope The project or organisation the story is in.
 * @param workflow The workflow whose content is edited.
 * @param editable Whether the viewer may change the content.
 * @param children Draws the views from the editor and its content.
 */
export function EditorHost({
  client, scope, workflow, editable = true, children,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflow: WorkflowDetail;
  editable?: boolean;
  children: (editor: WorkflowEditor, content: WorkflowContent) => ReactNode;
}) {
  const [loaded, setLoaded] = useState(workflow);
  const refresh = useCallback(async () => {
    const fresh = await client.get(scope, workflow.id, "draft");
    setLoaded(fresh);
    return fresh;
  }, [client, scope, workflow.id]);
  const editor = useWorkflowEditor(client, scope, loaded, editable, refresh);
  const content = useMemo(() => editor.model, [editor.model]);
  if (!content) return null;
  return <>{children(editor, content)}</>;
}
