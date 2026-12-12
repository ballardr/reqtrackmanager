/**
 * Module: modules/workflow_capture/useStagedContent
 *
 * A copy of the page's workflow content that a dialog changes without touching the page, until the dialog stores it.
 *
 * Responsibilities:
 * - Start from the content given when the dialog mounts, apply each change to the copy once and at once (so a change may
 *   note the id of a record it makes), and say whether the copy differs from the page's content.
 * - Store a change in the page's editor: `commit` applies it to the copy and stores the result as one undo step, `save`
 *   stores the copy as it is.
 *
 * Design decisions: the copy is held in a ref beside its state, so two changes made one after the other in one event
 * (a typed name and the place made for it) both see the first; the page's content is compared by signature, so a copy
 * changed and changed back is clean.
 *
 * External dependencies: `contentSignature`, the page's editor.
 */
import { useRef, useState } from "react";

import { contentSignature } from "./contentModel";
import type { WorkflowContent } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";

/** What `useStagedContent` returns. */
export interface StagedContent {
  /** The copy, as the fields show it. */
  staged: WorkflowContent;
  /** Whether the copy differs from the page's content. */
  dirty: boolean;
  /** Applies a change to the copy only; returns the copy afterwards. */
  edit: (change: (content: WorkflowContent) => WorkflowContent) => WorkflowContent;
  /** Applies a change to the copy and stores the result in the page at once; returns the copy afterwards. */
  commit: (change: (content: WorkflowContent) => WorkflowContent) => WorkflowContent;
  /** Stores the copy, after `tidy` has been applied to it, in the page as one undo step. */
  save: (tidy: (content: WorkflowContent) => WorkflowContent) => void;
}

/**
 * @param content The page's content now.
 * @param editor The page's editor, which a store changes.
 * @returns The staged copy and the functions that change and store it.
 */
export function useStagedContent(content: WorkflowContent, editor: Pick<WorkflowEditor, "edit">): StagedContent {
  const [staged, setStaged] = useState(content);
  const latest = useRef(content);
  const edit = (change: (content: WorkflowContent) => WorkflowContent): WorkflowContent => {
    const next = change(latest.current);
    latest.current = next;
    setStaged(next);
    return next;
  };
  const commit = (change: (content: WorkflowContent) => WorkflowContent): WorkflowContent => {
    const next = edit(change);
    editor.edit(() => next);
    return next;
  };
  const save = (tidy: (content: WorkflowContent) => WorkflowContent) => {
    const next = tidy(latest.current);
    editor.edit(() => next);
  };
  return { staged, dirty: contentSignature(staged) !== contentSignature(content), edit, commit, save };
}
