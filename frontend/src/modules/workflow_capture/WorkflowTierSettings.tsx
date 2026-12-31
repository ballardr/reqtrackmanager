/**
 * Module: modules/workflow_capture/WorkflowTierSettings
 *
 * The two shapes of one layered workflow setting on the Workflow settings pages: the project's view of it (a value that
 * follows the parent project or the organisation until the project sets its own) and the organisation's view of it
 * (the default and the lock that stops projects choosing).
 *
 * Responsibilities:
 * - Draw each setting as a `WorkflowSettingsCard` (a heading that closes), loading the value when the card is opened, with
 *   a failed load shown as a message and a Retry.
 * - Project: the value in effect in one select, a pill naming where it comes from, a way back to the inherited value,
 *   and the reason when the organisation's lock makes the select unavailable.
 * - Organisation: the default's control and the lock beneath it.
 * - Store each change as it is made and confirm it with a toast, or report the failure.
 *
 * Design decisions:
 * - The select has one fixed width for every setting, never the width of the page (docs/ux-style-guide.md, "Pattern:
 *   field width"), and holds no "Inherit" option: the pill and its reset button are the way back, as in Baseline policy.
 * - A project the organisation has locked sees the value as text with the reason, not a select it cannot use. A setting a
 *   governance profile locks (`lockKey`, `useConfigurationLocks`) is drawn the same way, with the profile as the reason.
 * - The module's settings differ only in their value and its control, so the frame (heading, pill, load, store) is one
 *   component: `ProjectTierSetting` draws a select, `ProjectTierControlSetting` the control its caller gives.
 *
 * - The pill naming where the value comes from, and its way back, are the first line of the card's body, not on the
 *   heading's bar: a closed card shows only its title.
 *
 * External dependencies: `WorkflowSettingsCard`, `OverridePill`, `LabeledSelect`, `CheckboxField`, `SettingLockNote`.
 */
import { useState, type ReactNode } from "react";

import { CheckboxField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { LoadFailed } from "../../components/LoadFailed";
import { OverridePill } from "../../components/OverridePill";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { SettingLockNote } from "../../components/SettingLockNote";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useConfigurationLocks } from "../../hooks/useConfigurationLocks";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { APPROVAL_SOURCE_PILL, type ApprovalSource } from "./types";
import { WorkflowSettingsCard } from "./WorkflowSettingsCard";

/** The width of the settings' selects: the same for every setting of the page, wide enough for the longest option. */
export const FIELD_WIDTH = "14rem";

/** A project setting as the server resolves it, reduced to what the group draws. A `source` of `project` is the project's own choice. */
export interface ProjectTierState<T> {
  /** The value in effect. */
  value: T;
  /** The tier the value in effect comes from. */
  source: ApprovalSource;
  /** Whether the organisation stops the project choosing. */
  locked: boolean;
}

/** What each group needs to word itself. */
interface GroupText {
  /** The group's heading. */
  title: string;
  /** The select's or checkbox's visible label. */
  label: string;
  /** The `(?)` text of the control: what it is and what each option means. */
  help: string;
  /** The toast after a successful change. */
  saved: string;
  /** The sentence when the value could not be loaded. */
  loadFailed: string;
  /** The toast when a change was refused. */
  saveFailed: string;
}

/**
 * The frame of one project setting: a card whose body opens with the pill naming where the value comes from and the way
 * back to the inherited value, then the load and its failure, and the stored state the control reads.
 *
 * @param text The group's words.
 * @param load Reads the setting.
 * @param save Stores the project's own choice (`null` returns to the inherited value) and resolves the new state.
 * @param scopeId The project the setting is read for; a new id loads again.
 * @param children Draws the value from the state, with the call that stores a changed one.
 */
function ProjectTierFrame<V>({
  text, load, save, scopeId, lockKey, children,
}: {
  text: GroupText;
  load: () => Promise<ProjectTierState<V>>;
  save: (value: V | null) => Promise<ProjectTierState<V>>;
  scopeId: string;
  lockKey?: string;
  children: (state: ProjectTierState<V>, change: (value: V | null) => void, orgLocked: boolean) => ReactNode;
}) {
  return (
    <WorkflowSettingsCard scope="project" title={text.title}>
      <ProjectTierBody<V> text={text} load={load} save={save} scopeId={scopeId} lockKey={lockKey}>{children}</ProjectTierBody>
    </WorkflowSettingsCard>
  );
}

/** The body of a project setting's card: it loads when the card is opened, so a closed card makes no request. */
function ProjectTierBody<V>({
  text, load, save, scopeId, lockKey, children,
}: {
  text: GroupText;
  load: () => Promise<ProjectTierState<V>>;
  save: (value: V | null) => Promise<ProjectTierState<V>>;
  scopeId: string;
  lockKey?: string;
  children: (state: ProjectTierState<V>, change: (value: V | null) => void, orgLocked: boolean) => ReactNode;
}) {
  const { showToast } = useToast();
  const locks = useConfigurationLocks(lockKey ? scopeId : null);
  const profileLock = lockKey ? locks.lockOf(lockKey) : undefined;
  const [state, setState] = useState<ProjectTierState<V> | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  const reload = async () => {
    try {
      setState(await load());
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, text.loadFailed));
    }
  };
  useLoadOnChange(reload, [scopeId]);

  async function change(value: V | null) {
    try {
      setState(await save(value));
      showToast(text.saved);
    } catch (err) {
      showToast(toErrorMessage(err, text.saveFailed), "error");
    }
  }

  return (
    <>
      {failure && !state && <LoadFailed message={failure} onRetry={() => { setFailure(null); void reload(); }} />}
      {!failure && !state && <Spinner />}
      {state && (
        <>
          <div className="row">
            <OverridePill
              custom={state.source === "project"} onReset={() => void change(null)} resetLabel="Use inherited value"
              defaultLabel={APPROVAL_SOURCE_PILL[state.source]}
            />
          </div>
          {children({ ...state, locked: state.locked || profileLock !== undefined }, (value) => void change(value), state.locked)}
          <SettingLockNote lock={profileLock} />
        </>
      )}
    </>
  );
}

/**
 * One project setting with a single choice from a list.
 *
 * @param text The group's words.
 * @param options The values the select offers, in order.
 * @param load Reads the setting.
 * @param save Stores the project's own choice (`null` returns to the inherited value) and resolves the new state.
 * @param lockedNote What the unavailable select says when the organisation's lock applies.
 * @param scopeId The project the setting is read for; a new id loads again.
 * @param lockKey The registry key of the setting, when a governance profile may lock it (`<module>:<setting>`).
 */
export function ProjectTierSetting<T extends string>({
  text, options, load, save, lockedNote, scopeId, lockKey,
}: {
  text: GroupText;
  options: { value: T; label: string }[];
  load: () => Promise<ProjectTierState<T>>;
  save: (value: T | null) => Promise<ProjectTierState<T>>;
  lockedNote: string;
  scopeId: string;
  lockKey?: string;
}) {
  return (
    <ProjectTierFrame<T> text={text} load={load} save={save} scopeId={scopeId} lockKey={lockKey}>
      {(state, change, orgLocked) => (state.locked ? (
        <>
          <RecordFieldGroup label={text.label} help={text.help}>
            <p>{options.find((option) => option.value === state.value)?.label ?? state.value}</p>
          </RecordFieldGroup>
          {orgLocked && <p className="text-muted">{lockedNote}</p>}
        </>
      ) : (
        <LabeledSelect
          fixedWidth={FIELD_WIDTH} help={text.help} label={text.label} value={state.value} placeholder={null}
          options={options} onChange={(value) => change(value as T)}
        />
      ))}
    </ProjectTierFrame>
  );
}

/**
 * One project setting whose value is drawn by its own control (a list of checkboxes).
 *
 * @param text The group's words.
 * @param load Reads the setting.
 * @param save Stores the project's own choice (`null` returns to the inherited value) and resolves the new state.
 * @param scopeId The project the setting is read for; a new id loads again.
 * @param control Draws the value, and stores a changed one through its second argument; `locked` is the organisation's lock.
 * @param lockedNote What the setting says when the organisation's lock applies.
 * @param lockKey The registry key of the setting, when a governance profile may lock it (`<module>:<setting>`).
 */
export function ProjectTierControlSetting<V>({
  text, load, save, scopeId, control, lockedNote, lockKey,
}: {
  text: Pick<GroupText, "title" | "saved" | "loadFailed" | "saveFailed">;
  load: () => Promise<ProjectTierState<V>>;
  save: (value: V | null) => Promise<ProjectTierState<V>>;
  scopeId: string;
  control: (value: V, change: (next: V) => void, locked: boolean) => ReactNode;
  lockedNote: string;
  lockKey?: string;
}) {
  return (
    <ProjectTierFrame<V> text={{ ...text, label: "", help: "" }} load={load} save={save} scopeId={scopeId} lockKey={lockKey}>
      {(state, change, orgLocked) => (
        <>
          {control(state.value, change, state.locked)}
          {orgLocked && <p className="text-muted">{lockedNote}</p>}
        </>
      )}
    </ProjectTierFrame>
  );
}

/**
 * One organisation setting: the default's control, then the lock.
 *
 * @param text The group's words (`label` and `help` belong to the default's control, drawn by `control`).
 * @param load Reads the setting.
 * @param save Stores the whole setting and resolves the stored one.
 * @param control Draws the default's control from the setting, with the call that stores a changed one.
 * @param lock The lock checkbox's words.
 * @param scopeId The organisation the setting is read for; a new id loads again.
 */
export function OrgTierSetting<S extends { locked: boolean }>({
  text, load, save, control, lock, scopeId,
}: {
  text: Pick<GroupText, "title" | "saved" | "loadFailed" | "saveFailed">;
  load: () => Promise<S>;
  save: (next: S) => Promise<S>;
  control: (settings: S, change: (next: S) => void) => ReactNode;
  lock: { label: string; help: string };
  scopeId: string;
}) {
  return (
    <WorkflowSettingsCard scope="organization" title={text.title}>
      <OrgTierBody<S> text={text} load={load} save={save} control={control} lock={lock} scopeId={scopeId} />
    </WorkflowSettingsCard>
  );
}

/** The body of an organisation setting's card: it loads when the card is opened. */
function OrgTierBody<S extends { locked: boolean }>({
  text, load, save, control, lock, scopeId,
}: {
  text: Pick<GroupText, "title" | "saved" | "loadFailed" | "saveFailed">;
  load: () => Promise<S>;
  save: (next: S) => Promise<S>;
  control: (settings: S, change: (next: S) => void) => ReactNode;
  lock: { label: string; help: string };
  scopeId: string;
}) {
  const { showToast } = useToast();
  const [settings, setSettings] = useState<S | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  const reload = async () => {
    try {
      setSettings(await load());
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, text.loadFailed));
    }
  };
  useLoadOnChange(reload, [scopeId]);

  async function change(next: S) {
    try {
      setSettings(await save(next));
      showToast(text.saved);
    } catch (err) {
      showToast(toErrorMessage(err, text.saveFailed), "error");
    }
  }

  return (
    <>
      {failure && !settings && <LoadFailed message={failure} onRetry={() => { setFailure(null); void reload(); }} />}
      {!failure && !settings && <Spinner />}
      {settings && (
        <>
          {control(settings, (next) => void change(next))}
          <CheckboxField
            help={lock.help} label={lock.label} checked={settings.locked}
            onChange={(checked) => void change({ ...settings, locked: checked })}
          />
        </>
      )}
    </>
  );
}
