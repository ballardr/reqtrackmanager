/**
 * Module: modules/workflow_capture/bpmnExport
 *
 * Downloading a diagram as a picture (SVG or PNG), and a BPMN diagram as a BPMN file as well.
 *
 * Responsibilities:
 * - `useDiagramDownload`: fetch and save one file of a diagram, saying why when it fails.
 * - `exportItems`: the rows that offer the files in a menu.
 *
 * Design decisions:
 * - A file is of the saved diagram and comes from the server, which records the download; a PNG is the server's SVG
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

export const EXPORT_FORMAT_LABEL: Record<ExportFormat, string> = {
  bpmn: "BPMN file", svg: "SVG picture", png: "PNG picture",
};

/** A file name made of a workflow's code and a diagram's name, without the characters a file system refuses. */
export function diagramFileName(code: string, name: string, extension: string): string {
  const stem = `${code} ${name}`.replace(/[\\/:*?"<>|\p{Cc}]+/gu, " ").replace(/\s+/g, " ").trim();
  return `${Array.from(stem).slice(0, 120).join("")}.${extension}`;
}

/**
 * The menu rows that offer a diagram's files; `unavailable` says why none can be made at present, and `formats` limits
 * them to those a kind of diagram has.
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

export function useDiagramDownload(client: WorkflowApi, scope: WorkflowScope, workflowId: string, view?: RevisionView) {
  const { showToast } = useToast();
  const [downloading, setDownloading] = useState(false);

  const download = useCallback(async (diagram: { id: string; name: string }, code: string, format: ExportFormat) => {
    setDownloading(true);
    try {
      const served = await client.diagramFile(scope, workflowId, diagram.id, format === "bpmn" ? "bpmn" : "svg", view);
      const file = format === "png" ? await svgToPngBlob(await served.text()) : served;
      downloadBlob(file, diagramFileName(code, diagram.name, format));
      showToast("Diagram exported.");
    } catch (err) {
      showToast(toErrorMessage(err, "Could not export the diagram."), "error");
    } finally {
      setDownloading(false);
    }
  }, [client, scope, workflowId, view, showToast]);

  return { download, downloading };
}
