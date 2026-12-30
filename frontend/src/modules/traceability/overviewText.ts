/**
 * Module: modules/traceability/overviewText
 *
 * The words of the governance starting page: how a source, a lock and the people who can change a setting read. One place,
 * so the page, the profile panel and their stories say the same thing.
 */
import type { BadgeTone } from "../../api/types";
import type { OverviewChangers, OverviewSource } from "./types";

/**
 * @param source Where part of a setting comes from.
 * @returns The source in words: a profile by name, "This project", "Parent project: name", "Organisation default" or
 *   "Built-in default".
 */
export function overviewSourceLabel(source: OverviewSource): string {
  switch (source.kind) {
    case "profile": return source.name ?? "Profile";
    case "project": return "This project";
    case "ancestor": return source.name ? `Parent project: ${source.name}` : "Parent project";
    case "organisation": return "Organisation default";
    case "default": return "Built-in default";
  }
}

/**
 * @param source Where part of a setting comes from.
 * @returns The pill tone: accent for an Enforced profile, info for another profile, neutral for the rest.
 */
export function overviewSourceTone(source: OverviewSource): BadgeTone | undefined {
  if (source.kind !== "profile") return undefined;
  return source.enforced ? "accent" : "info";
}

/**
 * @param changers The people who hold a right.
 * @param held Whether the viewer holds the right.
 * @returns The people in a sentence fragment: "Ana Ruiz, Ben Hale and 3 others"; "at least 3 others" when not every
 *   candidate was examined; "No one holds this right here" when none was found; when the viewer may not see the names,
 *   that they hold the right themselves, or the right and whom to ask.
 */
export function changersText(changers: OverviewChangers, held = false): string {
  const { names, more, complete } = changers;
  if (changers.names_hidden) return held ? `You hold ${changers.right}.` : `Requires ${changers.right}. Ask a project manager.`;
  if (names.length === 0) return complete ? "No one holds this right here" : "No one found among the people examined";
  const rest = more > 0 ? `${complete ? "" : "at least "}${more} ${more === 1 ? "other" : "others"}` : complete ? "" : "possibly others";
  if (rest === "") return names.length === 1 ? names[0] : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  return `${names.join(", ")} and ${rest}`;
}

/**
 * @param names The Enforced profiles that give part of a setting.
 * @returns What the lock means for the project, in one sentence.
 */
export function lockText(names: string[]): string {
  return `Enforced by ${names.map((n) => `“${n}”`).join(", ")}: this project can add to it and cannot remove it.`;
}
