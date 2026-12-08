/**
 * Module: modules/workflow_capture/bpmnImport
 *
 * Preparing a BPMN file chosen by a person for import.
 *
 * Responsibilities: `readBpmnFile` (size and character encoding) and `drawnForImport` (a layout for a document that has
 * none).
 *
 * Design decisions:
 * - The file is decoded with the encoding it declares, since other tools do not all write UTF-8.
 * - The server decides whether a document is accepted. Anything that cannot be laid out here is sent as it is, so the
 *   person is told why by the one place that validates it.
 *
 * Dependencies: `bpmnArrange`, `bpmnXml`.
 */
import { arrange } from "./bpmnArrange";
import { MAX_NODES } from "./bpmnModel";
import { lacksShapes, readDrawing, writeDrawing } from "./bpmnXml";

/** The largest document the server stores, in bytes of UTF-8. */
export const MAX_DOCUMENT_BYTES = 1_000_000;

const TOO_LARGE = "The file is too large. A diagram holds at most 1 MB.";
const UNREADABLE = "The file could not be read. Its character encoding is not supported or does not match its content.";

function encodingOf(bytes: Uint8Array): string {
  if (bytes[0] === 0xff && bytes[1] === 0xfe) return "utf-16le";
  if (bytes[0] === 0xfe && bytes[1] === 0xff) return "utf-16be";
  const start = String.fromCharCode(...bytes.subarray(0, 200));
  return /<\?xml[^>]*\sencoding\s*=\s*["']([\w.-]+)["']/.exec(start)?.[1] ?? "utf-8";
}

/**
 * @param file The chosen file.
 * @returns Its text.
 * @throws Error with a message for the person when it is too large or cannot be decoded.
 */
export async function readBpmnFile(file: File): Promise<string> {
  // UTF-16 takes two bytes for what UTF-8 takes one.
  if (file.size > 2 * MAX_DOCUMENT_BYTES) throw new Error(TOO_LARGE);
  const bytes = new Uint8Array(await file.arrayBuffer());
  let text: string;
  try {
    text = new TextDecoder(encodingOf(bytes), { fatal: true }).decode(bytes);
  } catch {
    throw new Error(UNREADABLE);
  }
  if (new TextEncoder().encode(text).length > MAX_DOCUMENT_BYTES) throw new Error(TOO_LARGE);
  return text;
}

/** @returns The document, given places for its elements when it records none. */
export async function drawnForImport(xml: string): Promise<string> {
  // A document the server refuses is not rewritten, which would hide what it is refused for.
  if (xml.includes("<!DOCTYPE") || xml.includes("<!ENTITY")) return xml;
  try {
    if (!(await lacksShapes(xml))) return xml;
    const model = await readDrawing(xml);
    return model.nodes.length > MAX_NODES ? xml : await writeDrawing(xml, arrange(model));
  } catch {
    return xml;
  }
}
