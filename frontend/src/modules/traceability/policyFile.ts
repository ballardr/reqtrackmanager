/**
 * Module: modules/traceability/policyFile
 *
 * Reading, writing and describing a governance policy file in the browser, and the JSON download shared with the setup file.
 *
 * Responsibilities:
 * - Read a chosen file as JSON and check its format name and version before anything is sent (`readPolicyFile`); the
 *   server validates it again, so this only gives an early, readable message.
 * - Save an exported file (`savePolicyFile`).
 * - Describe a changed policy row as lines (`rowChangeLines`) and the choices of the import dialog as the request needs
 *   them (`importChoices`).
 *
 * Design decisions: the file's profile and policy rows are opaque to the browser; only their names are read, so a new kind
 * of policy needs no change here.
 *
 * Dependencies: `utils/download`.
 */
import { downloadBlob } from "../../utils/download";
import type { PolicyFile, PolicyImportChoices, PolicyRowPlan } from "./types";

export const POLICY_FILE_FORMAT = "reqtrack-governance-policies";
export const POLICY_FILE_VERSION = 1;

/** The largest file the dialog reads, in bytes; the server limits the contents again. */
export const POLICY_FILE_MAX_BYTES = 8_000_000;

/**
 * @param file The chosen file.
 * @returns The parsed policy file.
 * @throws Error with a formal message when the file is too large, is not JSON, or is not a policy file of a supported version.
 */
export async function readPolicyFile(file: File): Promise<PolicyFile> {
  if (file.size > POLICY_FILE_MAX_BYTES) throw new Error("The file is too large to be a policy file.");
  let parsed: unknown;
  try {
    parsed = JSON.parse(await file.text());
  } catch {
    throw new Error("The file is not valid JSON.");
  }
  const candidate = parsed as Partial<PolicyFile> | null;
  if (!candidate || typeof candidate !== "object" || candidate.format !== POLICY_FILE_FORMAT) {
    throw new Error("The file is not a governance policy file.");
  }
  if (candidate.version !== POLICY_FILE_VERSION) {
    throw new Error(`Policy file version ${String(candidate.version)} is not supported; this version reads version ${POLICY_FILE_VERSION}.`);
  }
  if (!Array.isArray(candidate.profiles)) throw new Error("The file lists no profiles.");
  return candidate as PolicyFile;
}

/**
 * Saves an exported policy file to the person's computer.
 *
 * @param file The file the server returned.
 * @param name The name to save it under, without the extension.
 */
export function savePolicyFile(file: PolicyFile, name: string): void {
  saveJsonFile(file, name, "governance-policies");
}

/**
 * Saves an exported JSON file to the person's computer.
 *
 * @param file The document the server returned.
 * @param name The name to save it under, without the extension; characters a file name cannot hold become hyphens.
 * @param fallback The name used when `name` leaves nothing.
 */
export function saveJsonFile(file: unknown, name: string, fallback: string): void {
  const safe = name.replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^-+|-+$/g, "") || fallback;
  downloadBlob(new Blob([JSON.stringify(file, null, 2)], { type: "application/json" }), `${safe}.json`);
}

/** @param value One value of a policy or setup row. @returns It as short text. */
export function showValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "none";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

/**
 * @param row A policy row of a plan.
 * @returns One line per value that differs between the row now and the row as it would be (`key: before → after`); a new row
 *   lists its values, a refused or skipped one lists what the file asked for and a removed one lists the values it loses.
 */
export function rowChangeLines(row: PolicyRowPlan): string[] {
  const after = row.after ?? {};
  const before = row.before ?? {};
  const keys = [...new Set([...Object.keys(before), ...Object.keys(after)])].filter((key) => key !== "kind");
  if (row.state === "change") {
    return keys.filter((key) => JSON.stringify(before[key]) !== JSON.stringify(after[key]))
      .map((key) => `${key}: ${showValue(before[key])} → ${showValue(after[key])}`);
  }
  if (row.state === "unchanged") return [];
  if (row.state === "remove") return keys.map((key) => `${key}: ${showValue(before[key])}`);
  return keys.map((key) => `${key}: ${showValue(after[key])}`);
}

/**
 * @param names The profile names in the file.
 * @param targets Where each goes: the file name keeps its own name, a text is an existing or new profile's name.
 * @param included Whether each is imported.
 * @param includeOwnPolicies Whether the file's own policy rows are imported.
 * @returns The request's choices; a profile left as it is sends nothing.
 */
export function importChoices(
  names: string[], targets: Record<string, string>, included: Record<string, boolean>, includeOwnPolicies: boolean,
): PolicyImportChoices {
  return {
    include_own_policies: includeOwnPolicies,
    selections: names
      .filter((name) => (targets[name] ?? "") !== "" || included[name] === false)
      .map((name) => ({ file_name: name, target_name: targets[name] || null, include: included[name] !== false })),
  };
}
