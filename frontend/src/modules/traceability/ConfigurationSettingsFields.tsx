/**
 * Module: modules/traceability/ConfigurationSettingsFields
 *
 * The field group that edits configuration requirements: the modules (or parts of modules) a project must have on, the
 * configuration checks it must pass and, for a profile, the values of project settings it must hold, each with a level and
 * (for a module or a setting) what is done beyond reporting a mismatch. A profile's tab and a project's section both edit
 * through it, so a change reaches both.
 *
 * Responsibilities:
 * - Hold no state besides the open dialog: the caller owns the rows and receives each change.
 * - Offer each kind of requirement from the Add requirement menu, edit one in the same dialog and remove one from the list; a
 *   module or check the offered options no longer contain still shows under its key and can be removed.
 *
 * Design decisions: a requirement is identified by its kind, key and part, which a policy holds at most once, so saving one
 * for a choice that exists replaces it. The add control opens on request; no empty pickers sit under the list. A project
 * offers no settings, since a value a project could set and lift itself would lock nothing.
 *
 * Dependencies: `ConfigurationRequirementModal`, `MenuButton`, `ItemRowList`, `ActionMenu`.
 */
import { useState } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { HeadedSection } from "../../components/HeadedSection";
import { ItemRowList } from "../../components/ItemRowList";
import { MenuButton } from "../../components/MenuButton";
import { ConfigurationRequirementModal } from "./ConfigurationRequirementModal";
import { GOVERNANCE_HELP } from "./help";
import { configurationKey, requirementName, requirementValueText } from "./policyText";
import {
  ADD_REQUIREMENT_TITLE, CONFIGURATION_LEVEL_LABEL, enforcementLabel, type RequirementKind, type ConfigurationCheck, type ConfigurationModule, type ConfigurationRequirement,
  type ConfigurationSetting,
} from "./types";

const KIND_LABEL = { module: "Module", check: "Check", setting: "Setting" } as const;

/**
 * @param rows The requirements being edited.
 * @param onChange Called with the new rows after any change.
 * @param modules The modules a row may name.
 * @param checks The checks a row may name.
 * @param settings The settings a row may name.
 * @param extraActions Rows of the group's actions menu beside Add requirement (Apply now); none draws no menu.
 * @param ownedByProfile Whether the rows belong to a profile, which may require settings and lock; a project's own rows may not.
 * @param nested Whether the group sits inside another headed group, so its heading is one level lower.
 * @param addRequest The kind whose dialog is open when the group first draws, as a link to it asks.
 */
export function ConfigurationSettingsFields({
  rows, onChange, modules, checks, settings, ownedByProfile = false, extraActions = [], nested = false, addRequest,
}: {
  rows: ConfigurationRequirement[];
  onChange: (rows: ConfigurationRequirement[]) => void;
  modules: ConfigurationModule[];
  checks: ConfigurationCheck[];
  settings: ConfigurationSetting[];
  ownedByProfile?: boolean;
  extraActions?: ActionMenuItem[];
  nested?: boolean;
  addRequest?: RequirementKind;
}) {
  const kinds: RequirementKind[] = ownedByProfile && settings.length > 0 ? ["module", "setting", "check"] : ["module", "check"];
  const [editing, setEditing] = useState<{ kind: RequirementKind; row: ConfigurationRequirement | null } | null>(
    addRequest && kinds.includes(addRequest) ? { kind: addRequest, row: null } : null,
  );

  function save(next: ConfigurationRequirement, previous: ConfigurationRequirement | null) {
    const others = rows.filter((r) => configurationKey(r) !== configurationKey(next) && (previous === null || configurationKey(r) !== configurationKey(previous)));
    onChange([...others, next]);
    setEditing(null);
  }

  return (
    <HeadedSection
      title="Configuration requirements" help={GOVERNANCE_HELP.configurationRequirements} level={nested ? 4 : 3}
      actions={(
        <>
          <MenuButton
            label="Add requirement"
            items={kinds.map((kind) => ({ label: ADD_REQUIREMENT_TITLE[kind], onSelect: () => setEditing({ kind, row: null }) }))}
          />
          {extraActions.length > 0 && <ActionMenu triggerLabel="More configuration actions" items={extraActions} />}
        </>
      )}
    >
      {rows.length === 0 && (
        <p className="text-muted">
          No requirement is set. A requirement states what {ownedByProfile ? "a project this profile reaches" : "this project"} must have:
          {" "}a module switched on{kinds.includes("setting") ? ", a setting held at a value" : ""} or a check that passes.
        </p>
      )}
      <ItemRowList
        label="Configuration requirements" emptyName="Requirement"
        items={rows.map((row) => {
          const name = requirementName(row, modules, checks, settings);
          const value = requirementValueText(row, settings);
          return {
            id: configurationKey(row),
            name: `${KIND_LABEL[row.kind]} · ${name}`,
            detail: [
              CONFIGURATION_LEVEL_LABEL[row.level], row.enforcement === "check" ? null : enforcementLabel(row.kind, row.enforcement), value || null,
            ].filter(Boolean).join(" · "),
            actions: (
              <ActionMenu
                triggerLabel={`Actions for ${name}`}
                items={[
                  { label: "Edit requirement", onSelect: () => setEditing({ kind: row.kind, row }) },
                  { label: "Remove", danger: true, onSelect: () => onChange(rows.filter((r) => configurationKey(r) !== configurationKey(row))) },
                ]}
              />
            ),
          };
        })}
      />
      {editing !== null && (
        <ConfigurationRequirementModal
          kind={editing.kind} initial={editing.row} modules={modules} checks={checks} settings={settings}
          ownedByProfile={ownedByProfile} onClose={() => setEditing(null)} onSave={(next) => save(next, editing.row)}
        />
      )}
    </HeadedSection>
  );
}
