/**
 * Module: modules/traceability/setupFile
 *
 * Reading, naming, saving and describing a module setup file in the browser.
 *
 * Responsibilities:
 * - Read a chosen file as JSON and check its format, module and version before anything is sent (`readSetupFile`); the
 *   server validates it again, so this only gives an early, readable message.
 * - Name and save an exported file (`setupFileName`, `saveSetupFile`).
 * - Describe a row of a plan as lines (`setupRowLines`) and the person's choices as the request needs them
 *   (`setupChoices`).
 *
 * Design decisions: each section's data is opaque to the browser except the policy section's profile names, which the
 * shared destination fields need; a new section needs no change here.
 *
 * Dependencies: `policyFile` (download, value text), `utils/localDate`.
 */
import { localToday } from "../../utils/localDate";
import { saveJsonFile, showValue } from "./policyFile";
import type { SetupFile, SetupImportChoices, SetupRowPlan } from "./types";

export const SETUP_FILE_FORMAT = "reqtrack-module-setup";
export const SETUP_FILE_VERSION = 1;
export const SETUP_FILE_MODULE = "traceability";

/** The section whose data is a governance policy file, with its own per-profile choices. */
export const POLICY_SECTION_KEY = "traceability:policy";

/** The largest file the dialog reads, in bytes; the server limits the contents again. */
export const SETUP_FILE_MAX_BYTES = 8_000_000;

/**
 * @param file The chosen file.
 * @returns The parsed setup file.
 * @throws Error with a formal message when the file is too large, is not JSON, is not a setup file, is for another module
 *   or is of an unsupported version.
 */
export async function readSetupFile(file: File): Promise<SetupFile> {
  if (file.size > SETUP_FILE_MAX_BYTES) throw new Error("The file is too large to be a setup file.");
  let parsed: unknown;
  try {
    parsed = JSON.parse(await file.text());
  } catch {
    throw new Error("The file is not valid JSON.");
  }
  const candidate = parsed as Partial<SetupFile> | null;
  if (!candidate || typeof candidate !== "object" || candidate.format !== SETUP_FILE_FORMAT) {
    throw new Error("The file is not a module setup file.");
  }
  if (candidate.module !== SETUP_FILE_MODULE) throw new Error("The setup file is for another module.");
  if (candidate.version !== SETUP_FILE_VERSION) {
    throw new Error(`Setup file version ${String(candidate.version)} is not supported; this version reads version ${SETUP_FILE_VERSION}.`);
  }
  if (!candidate.sections || typeof candidate.sections !== "object" || Array.isArray(candidate.sections)) {
    throw new Error("The file lists no sections.");
  }
  return candidate as SetupFile;
}

/**
 * @param file The exported file.
 * @param organisation Whether it is the organisation's (the project's code names the file otherwise).
 * @param today The local day, `YYYY-MM-DD`.
 * @returns The file name without the extension, `setup-organisation-<day>` or `setup-project-<code>-<day>`.
 */
export function setupFileName(file: SetupFile, organisation: boolean, today: string = localToday()): string {
  return organisation ? `setup-organisation-${today}` : `setup-project-${file.source.project_code ?? "project"}-${today}`;
}

/**
 * Saves an exported setup file to the person's computer.
 *
 * @param file The file the server returned.
 * @param organisation Whether it is the organisation's.
 */
export function saveSetupFile(file: SetupFile, organisation: boolean): void {
  saveJsonFile(file, setupFileName(file, organisation), "setup");
}

/**
 * @param row A row of a section of a plan.
 * @returns One line per value to show: the values that differ for a change (`key: before → after`), the values asked for by a
 *   new, refused or skipped row, and the values lost by a removed one. An unchanged or kept row has none.
 */
export function setupRowLines(row: SetupRowPlan): string[] {
  const before = row.before ?? {};
  const after = row.after ?? {};
  const keys = (...maps: Array<Record<string, unknown>>) => [...new Set(maps.flatMap((m) => Object.keys(m)))].filter((key) => key !== "kind");
  if (row.state === "change") {
    return keys(before, after)
      .filter((key) => JSON.stringify(before[key]) !== JSON.stringify(after[key]))
      .map((key) => `${key}: ${showValue(before[key])} → ${showValue(after[key])}`);
  }
  if (row.state === "remove") return keys(before).map((key) => `${key}: ${showValue(before[key])}`);
  if (row.state === "create" || row.state === "refused" || row.state === "skipped") {
    return keys(after).map((key) => `${key}: ${showValue(after[key])}`);
  }
  return [];
}

/**
 * @param sectionKeys The keys of the sections in the file.
 * @param included Whether each section is imported (a section with no entry is).
 * @param replace Whether the import also removes what the file lacks.
 * @param options Each section's own choices by key; those of a section left out are not sent.
 * @returns The request's choices: an entry for every section of the file, so a section the person cleared is left out.
 */
export function setupChoices(
  sectionKeys: string[], included: Record<string, boolean>, replace: boolean, options: Record<string, unknown>,
): SetupImportChoices {
  const include = Object.fromEntries(sectionKeys.map((key) => [key, included[key] !== false]));
  const sent = Object.fromEntries(Object.entries(options).filter(([key]) => include[key]));
  return { include, replace, options: sent };
}
