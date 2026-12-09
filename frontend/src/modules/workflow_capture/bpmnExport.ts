/**
 * Module: modules/workflow_capture/bpmnExport
 *
 * Downloads of a workflow's BPMN and Blueprint views, and the menu rows that offer them.
 *
 * Responsibilities:
 * - `useViewDownload`: fetch and save one file of a view, saying why when it fails.
 * - `exportItems`: the rows that offer the files in a menu.
 *
 * Design decisions:
 * - A file is of the stored workflow and comes from the server, which records the download; a PNG is the server's SVG
 *   drawn in the browser.
 *
 * External dependencies: the module's API, `utils/download`, `utils/svgToPng`.
 */
import { useCallback, useState } from "react";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { downloadBlob } from "../../utils/download";
import { svgToPngBlob } from "../../utils/svgToPng";
import type { WorkflowApi, WorkflowScope } from "./api";
import type { RevisionView } from "./types";

export type ExportFormat = "bpmn" | "svg" | "png";
export type DrawnView = "bpmn" | "blueprint";

export const EXPORT_FORMAT_LABEL: Record<ExportFormat, string> = {
  bpmn: "BPMN file", svg: "SVG picture", png: "PNG picture",
};

/** The formats a view has: the Blueprint view is a picture only. */
export const formatsOf = (view: DrawnView): readonly ExportFormat[] => (view === "bpmn" ? ["bpmn", "svg", "png"] : ["svg", "png"]);

/** A file name made of a workflow's code and title, without the characters a file system refuses. */
export function viewFileName(code: string, title: string, extension: string): string {
  const stem = `${code} ${title}`.replace(/[\\/:*?"<>|\p{Cc}]+/gu, " ").replace(/\s+/g, " ").trim();
  return `${Array.from(stem).slice(0, 120).join("")}.${extension}`;
}

/**
 * The menu rows that offer a view's files.
 *
 * @param onSelect Called with the chosen format.
 * @param unavailable Why no file can be made at present, when that is so.
 * @param group A heading for the rows.
 * @param formats The formats offered.
 */
export function exportItems(
  onSelect: (format: ExportFormat) => void, unavailable?: string, group?: string,
  formats: readonly ExportFormat[] = Object.keys(EXPORT_FORMAT_LABEL) as ExportFormat[],
): ActionMenuItem[] {
  return formats.map((format) => ({
    key: `export-${format}`,
    label: group ? EXPORT_FORMAT_LABEL[format] : `Export ${EXPORT_FORMAT_LABEL[format]}`,
    group,
    disabled: unavailable !== undefined,
    title: unavailable,
    hint: unavailable,
    onSelect: () => onSelect(format),
  }));
}

/**
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflowId The workflow whose files are made.
 * @param revision The content shown while a revision is pending.
 */
export function useViewDownload(client: WorkflowApi, scope: WorkflowScope, workflowId: string, revision?: RevisionView) {
  const { showToast } = useToast();
  const [downloading, setDownloading] = useState(false);

  const download = useCallback(async (view: DrawnView, code: string, title: string, format: ExportFormat) => {
    setDownloading(true);
    try {
      const served = await client.viewFile(scope, workflowId, view, format === "bpmn" ? "bpmn" : "svg", revision);
      const file = format === "png" ? await svgToPngBlob(await served.text()) : served;
      downloadBlob(file, viewFileName(code, title, format));
      showToast("File exported.");
    } catch (err) {
      showToast(toErrorMessage(err, "Could not export the file."), "error");
    } finally {
      setDownloading(false);
    }
  }, [client, scope, workflowId, revision, showToast]);

  return { download, downloading };
}
