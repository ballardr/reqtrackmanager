/**
 * Module: modules/traceability/ProfileSetsList
 *
 * "What this profile sets": one row per kind of policy the profile can hold, with how many rows it holds and the control
 * that adds to it, so a person starting on the profile finds where each kind is built.
 *
 * Responsibilities: draw the rows for the parts that are switched on and report which section to open and what to add there.
 * It reads nothing of its own: the counts are those the profile already carries.
 *
 * Design decisions: a kind built in a dialog asks its section to open that dialog; a kind that is a table of settings only
 * opens its section.
 *
 * Dependencies: `ItemRowList`, `MenuButton`.
 */
import { HeadedSection } from "../../components/HeadedSection";
import { ItemRowList } from "../../components/ItemRowList";
import { MenuButton } from "../../components/MenuButton";
import { ADD_REQUIREMENT_TITLE, type ProfileContribution, type RequirementKind } from "./types";

/** A section of the profile page that a row opens. */
export type ProfilePartTab =
  | "rules" | "groups" | "lifecycle" | "approval" | "review" | "link_review" | "baseline" | "configuration" | "matrices";

interface Part {
  tab: ProfilePartTab;
  name: string;
  /** The contributions of the profile that count towards this row, named as the API names them (`<module>:<kind>`). */
  keys: string[];
  action: string;
  /** What the section is asked to open, where the kind is built in a dialog. */
  add?: string;
}

const PARTS: Part[] = [
  { tab: "rules", name: "Traceability rules", keys: ["traceability:traceability_rules"], action: "Add a rule for a record type", add: "rule" },
  { tab: "groups", name: "Required groups", keys: ["traceability:required_groups"], action: "Add a required group", add: "group" },
  { tab: "lifecycle", name: "Lifecycle policy", keys: ["traceability:lifecycle", "traceability:stage_workflow"], action: "Set lifecycle policy" },
  { tab: "approval", name: "Approval policy", keys: ["traceability:approval"], action: "Set approval policy" },
  { tab: "review", name: "Review policy", keys: ["traceability:review"], action: "Set review policy" },
  { tab: "link_review", name: "Link review policy", keys: ["traceability:link_review"], action: "Set link review policy" },
  { tab: "baseline", name: "Baseline policy", keys: ["traceability:baseline"], action: "Set baseline policy" },
  { tab: "configuration", name: "Configuration requirements", keys: ["traceability:configuration_requirements"], action: "Add requirement" },
  { tab: "matrices", name: "Traceability matrices", keys: ["traceability:traceability_matrices"], action: "Add a matrix", add: "matrix" },
];

/**
 * @param contributions The rows the profile holds, by kind.
 * @param offered The sections whose part is switched on.
 * @param onOpen Opens a section, asking it to add something where `add` is given.
 * @returns The list.
 */
export function ProfileSetsList({
  contributions, offered, onOpen,
}: { contributions: ProfileContribution[]; offered: ReadonlySet<string>; onOpen: (tab: ProfilePartTab, add?: string) => void }) {
  const count = (keys: string[]) => contributions.filter((c) => keys.includes(c.key)).reduce((total, c) => total + c.count, 0);
  return (
    <HeadedSection title="What this profile sets" help="Each kind of policy this profile can hold, how many rows of it the profile has, and where to add more.">
      <ItemRowList
        label="What this profile sets" emptyName="Policy"
        items={PARTS.filter((part) => offered.has(part.tab)).map((part) => ({
          id: part.tab,
          name: part.name,
          detail: count(part.keys) === 0 ? "None set" : `${count(part.keys)} set`,
          actions: part.tab === "configuration" ? (
            <MenuButton
              size="sm" label={part.action}
              items={(Object.keys(ADD_REQUIREMENT_TITLE) as RequirementKind[]).map((kind) => ({
                label: ADD_REQUIREMENT_TITLE[kind], onSelect: () => onOpen(part.tab, kind),
              }))}
            />
          ) : (
            <button type="button" className="btn btn-sm" onClick={() => onOpen(part.tab, part.add)}>{part.action}</button>
          ),
        }))}
      />
    </HeadedSection>
  );
}
