/**
 * Module: modules/traceability/usePolicyChoices
 *
 * The person's choices about a policy file being imported: for each profile of the file whether it is imported and where it
 * goes (the profile of the same name, an existing profile or a new name), and whether the file's own policy is imported.
 * The policy import dialog and the setup import dialog share it, with `PolicyDestinationFields` drawing it.
 *
 * Responsibilities: hold the choices, derive the request's `PolicyImportChoices` and say whether a choice is still incomplete
 * (a new profile with no name), so the dialog does not ask for a preview of it.
 *
 * Dependencies: `policyFile` (`importChoices`).
 */
import { useState } from "react";

import { importChoices } from "./policyFile";
import type { PolicyImportChoices } from "./types";

/** The destination that keeps the file's own profile name. */
export const SAME_NAME = "";
/** The destination that creates a profile under a name the person types. */
export const NEW_PROFILE = "__new__";

/** The choices and what they send. */
export interface PolicyChoices {
  names: string[];
  destination: Record<string, string>;
  newName: Record<string, string>;
  included: Record<string, boolean>;
  ownPolicies: boolean;
  setDestination: (name: string, value: string) => void;
  setNewName: (name: string, value: string) => void;
  setIncluded: (name: string, value: boolean) => void;
  setOwnPolicies: (value: boolean) => void;
  /** Forgets every choice, for a newly chosen file. */
  reset: () => void;
  /** The request's choices. */
  choices: PolicyImportChoices;
  /** Whether an imported profile goes to a new profile that has no name yet. */
  incomplete: boolean;
}

/**
 * @param names The profile names in the file.
 * @returns The choices, with setters, the request they make and whether they are complete.
 */
export function usePolicyChoices(names: string[]): PolicyChoices {
  const [destination, setDestinations] = useState<Record<string, string>>({});
  const [newName, setNewNames] = useState<Record<string, string>>({});
  const [included, setIncludeds] = useState<Record<string, boolean>>({});
  const [ownPolicies, setOwnPolicies] = useState(true);
  const targets = Object.fromEntries(names.map((n) => [n, destination[n] === NEW_PROFILE ? (newName[n] ?? "").trim() : destination[n] ?? ""]));
  return {
    names, destination, newName, included, ownPolicies, setOwnPolicies,
    setDestination: (name, value) => setDestinations((c) => ({ ...c, [name]: value })),
    setNewName: (name, value) => setNewNames((c) => ({ ...c, [name]: value })),
    setIncluded: (name, value) => setIncludeds((c) => ({ ...c, [name]: value })),
    reset: () => { setDestinations({}); setNewNames({}); setIncludeds({}); setOwnPolicies(true); },
    choices: importChoices(names, targets, included, ownPolicies),
    incomplete: names.some((n) => destination[n] === NEW_PROFILE && included[n] !== false && !(newName[n] ?? "").trim()),
  };
}
