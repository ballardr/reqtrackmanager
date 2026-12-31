/**
 * Module: modules/traceability/ProfileOverviewTab
 *
 * The Overview tab of a governance profile: its details (name, description, mode), the projects it reaches, for an
 * Enforced profile the projects exempt from it, and its effect on every project it reaches (which it binds, which opted
 * in or out).
 *
 * Responsibilities:
 * - Save the details and the reach as two settings groups, each with one Save (`SettingsForm`).
 * - List, add and remove exemptions (Enforced profiles only; Default and Opt-in profiles have no exemption).
 * - Show the effect on projects, saying where an applying profile has no effect because the module or a part is
 *   switched off.
 *
 * Design decisions: the tab edits a draft of its two groups and reports the profile the server returns through
 * `onChange`, so the page header follows. Each table's column keys are distinct, because the sort of every table is kept in
 * the one `sort` address parameter. Removing an exemption asks first, since it binds the project again at once. Where the
 * profile requires groups, a change of mode, reach or exemption that would alter project access shows which projects first
 * (`useAccessConfirm`).
 *
 * Dependencies: `profileApi`, `ProfileTargetsField`, `ProfileExemptionModal`, `DirectoryTable`, `ProfileExemptionList`, `ProfileImpactList`.
 */
import { useState } from "react";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { TextAreaField, TextField } from "../../components/FormFields";
import { HeadedSection } from "../../components/HeadedSection";
import { LabeledSelect } from "../../components/LabeledSelect";
import { SettingsForm } from "../../components/SettingsForm";
import { cycleSort } from "../../components/sortState";
import { useToast } from "../../context/ToastContext";
import { useMutation } from "../../hooks/useMutation";
import { useUrlSort } from "../../hooks/useUrlFilter";
import { profileApi } from "./api";
import { GOVERNANCE_HELP } from "./help";
import { EXEMPTION_SORT_KEYS, ProfileExemptionList } from "./ProfileExemptionList";
import { ProfileExemptionModal } from "./ProfileExemptionModal";
import { IMPACT_SORT_KEYS, ProfileImpactList } from "./ProfileImpactList";
import { ProfileTargetsField } from "./ProfileTargetsField";
import { PROFILE_MODE_OPTIONS, requiresGroups } from "./profileOptions";
import { useAccessConfirm } from "./useAccessConfirm";
import { type ProfileDetail, type ProfileExemption, type ProfileMode, type ProfileTarget, type ProfileTargetKind, type ProfileChange } from "./types";

const SORT_KEYS = [...EXEMPTION_SORT_KEYS, ...IMPACT_SORT_KEYS] as const;

/** @param targets Chosen projects. @returns The same set in a stable order, for comparing a draft with the saved reach. */
function normalisedTargets(targets: ProfileTarget[]): string {
  return JSON.stringify([...targets].sort((a, b) => a.project_id.localeCompare(b.project_id)).map((t) => [t.project_id, t.include_children]));
}

/**
 * @param orgId The organisation.
 * @param profile The profile with its effect on projects.
 * @param onChange Called with the profile the server returns after any change.
 */
export function ProfileOverviewTab({
  orgId, profile, onChange,
}: { orgId: string; profile: ProfileDetail; onChange: (profile: ProfileDetail) => void }) {
  const run = useMutation();
  const { showToast } = useToast();
  const { ask, dialog: accessDialog } = useAccessConfirm();
  /** Whether to go ahead with a change that may alter who has access to a project. */
  const allowed = (change: ProfileChange) =>
    requiresGroups(profile) ? ask(() => profileApi.previewAccess(orgId, profile.id, change)) : Promise.resolve(true);
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [name, setName] = useState(profile.name);
  const [description, setDescription] = useState(profile.description);
  const [mode, setMode] = useState<ProfileMode>(profile.mode);
  const [targetKind, setTargetKind] = useState<ProfileTargetKind>(profile.target_kind);
  const [targets, setTargets] = useState<ProfileTarget[]>(profile.targets.map(({ project_id, include_children }) => ({ project_id, include_children })));
  const [exempting, setExempting] = useState(false);
  const [removing, setRemoving] = useState<ProfileExemption | null>(null);

  const detailsDirty = name.trim() !== profile.name || description.trim() !== profile.description || mode !== profile.mode;
  const savedTargets = profile.targets.map(({ project_id, include_children }) => ({ project_id, include_children }));
  const reachDirty = targetKind !== profile.target_kind
    || (targetKind === "selected_projects" && normalisedTargets(targets) !== normalisedTargets(savedTargets));
  const names = Object.fromEntries(profile.targets.map((t) => [t.project_id, t.project_name]));

  const onSort = (key: string) => setSort((current) => cycleSort(current, key as (typeof SORT_KEYS)[number]));

  return (
    <div className="stack">
      <HeadedSection title="Details">
        <SettingsForm
          dirty={detailsDirty && name.trim() !== ""} successMessage="Profile saved."
          confirm={{
            when: mode === "enforced" && profile.mode !== "enforced", title: "Enforce profile",
            message: `Enforce ${profile.name}? It binds every project it reaches at once, keeps Traceability & Governance and all its parts switched on there, and only a named exemption lifts it.`,
            confirmLabel: "Enforce profile",
          }}
          onSave={async () => {
            if (mode !== profile.mode && !(await allowed({ mode }))) return false;
            onChange(await profileApi.update(orgId, profile.id, { name: name.trim(), description: description.trim(), mode }));
          }}
        >
          <FormGrid minColumn="18rem">
            <TextField helpNotNeeded required label="Name" value={name} onChange={setName} inputProps={{ maxLength: 200 }} />
            <LabeledSelect
              required label="Mode" help={GOVERNANCE_HELP.profileMode} value={mode} placeholder={null}
              options={PROFILE_MODE_OPTIONS} onChange={(value) => setMode(value as ProfileMode)}
            />
            <FormGridFull>
              <TextAreaField
                helpNotNeeded plainText="Configuration text shown in lists" label="Description" value={description} onChange={setDescription}
                inputProps={{ maxLength: 500 }}
              />
            </FormGridFull>
          </FormGrid>
        </SettingsForm>
      </HeadedSection>

      <HeadedSection title="Reach">
        <SettingsForm
          dirty={reachDirty} successMessage="Reach saved."
          onSave={async () => {
            const next = targetKind === "selected_projects" ? targets : [];
            if (!(await allowed({ targets: { target_kind: targetKind, targets: next } }))) return false;
            onChange(await profileApi.setTargets(orgId, profile.id, targetKind, next));
          }}
        >
          <ProfileTargetsField orgId={orgId} within={profile.owner_project_id ?? undefined} targetKind={targetKind} targets={targets} names={names} onChange={(kind, next) => { setTargetKind(kind); setTargets(next); }} />
        </SettingsForm>
      </HeadedSection>

      {profile.mode === "enforced" && (
        <HeadedSection title="Exemptions" actions={<button type="button" className="btn" onClick={() => setExempting(true)}>Add exemption</button>}>
          <ProfileExemptionList exemptions={profile.exemptions} sort={sort} onSort={onSort} onRemove={setRemoving} />
        </HeadedSection>
      )}

      <HeadedSection title="Effect on projects">
        <ProfileImpactList projects={profile.projects} sort={sort} onSort={onSort} />
      </HeadedSection>

      {exempting && (
        <ProfileExemptionModal
          orgId={orgId} within={profile.owner_project_id ?? undefined} profileId={profile.id} taken={new Set(profile.exemptions.map((e) => e.project_id))}
          requiresGroups={requiresGroups(profile)}
          onAdded={(updated) => { setExempting(false); onChange(updated); }} onClose={() => setExempting(false)}
        />
      )}
      {removing && (
        <ConfirmDialog
          title="Remove exemption"
          message={`Remove the exemption of ${removing.project_name}? The profile binds the project again at once.`}
          confirmLabel="Remove exemption"
          onCancel={() => setRemoving(null)}
          onConfirm={() => {
            const target = removing;
            setRemoving(null);
            void run(
              async () => {
                if (!(await allowed({ remove_exemption_project_id: target.project_id }))) return;
                onChange(await profileApi.removeExemption(orgId, profile.id, target.project_id));
                showToast("Exemption removed.");
              },
              { failure: "Could not remove the exemption." },
            );
          }}
        />
      )}
      {accessDialog}
    </div>
  );
}
