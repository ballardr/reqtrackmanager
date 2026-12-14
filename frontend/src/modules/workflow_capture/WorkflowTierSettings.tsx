/**
 * Module: modules/workflow_capture/WorkflowTierSettings
 *
 * The two shapes of one layered workflow setting on the Workflow Settings pages: the project's view of it (a value that
 * follows the parent project or the organisation until the project sets its own) and the organisation's view of it
 * (the default and the lock that stops projects choosing).
 *
 * Responsibilities:
 * - Draw each setting as a `HeadedSection` whose heading stays while the value loads, with a failed load shown as a
 *   message and a Retry.
 * - Project: the value in effect in one select, a pill naming where it comes from, a way back to the inherited value,
 *   and the reason when the organisation's lock makes the select unavailable.
 * - Organisation: the default's control and the lock beneath it.
 * - Store each change as it is made and confirm it with a toast, or report the failure.
 *
 * Design decisions:
 * - The select has one fixed width for every setting, never the width of the page (docs/ux-style-guide.md, "Pattern:
 *   field width"), and holds no "Inherit" option: the pill and its reset button are the way back, as in Baseline policy.
 * - A project the organisation has locked sees the value as text with the reason, not a select it cannot use.
 * - The module's two settings (review guard, content rule) differ only in their value type, so one generic component
 *   serves both and a third setting needs no new layout.
 *
 * External dependencies: `HeadedSection`, `OverridePill`, `LabeledSelect`, `CheckboxField`.
 */
import { useState, type ReactNode } from "react";

import { CheckboxField } from "../../components/FormFields";
import { HeadedSection } from "../../components/HeadedSection";
import { LabeledSelect } from "../../components/LabeledSelect";
import { LoadFailed } from "../../components/LoadFailed";
import { OverridePill } from "../../components/OverridePill";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { APPROVAL_SOURCE_PILL, type ApprovalSource } from "./types";

/** The width of the settings' selects: the same for every setting of the page, wide enough for the longest option. */
export const FIELD_WIDTH = "14rem";

/** A project setting as the server resolves it, reduced to what the group draws. A `source` of `project` is the project's own choice. */
export interface ProjectTierState<T extends string> {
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
 * One project setting.
 *
 * @param text The group's words.
 * @param options The values the select offers, in order.
 * @param load Reads the setting.
 * @param save Stores the project's own choice (`null` returns to the inherited value) and resolves the new state.
 * @param lockedNote What the unavailable select says when the organisation's lock applies.
 * @param scopeId The project the setting is read for; a new id loads again.
 */
export function ProjectTierSetting<T extends string>({
  text, options, load, save, lockedNote, scopeId,
}: {
  text: GroupText;
  options: { value: T; label: string }[];
  load: () => Promise<ProjectTierState<T>>;
  save: (value: T | null) => Promise<ProjectTierState<T>>;
  lockedNote: string;
  scopeId: string;
}) {
  const { showToast } = useToast();
  const [state, setState] = useState<ProjectTierState<T> | null>(null);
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

  async function change(value: T | null) {
    try {
      setState(await save(value));
      showToast(text.saved);
    } catch (err) {
      showToast(toErrorMessage(err, text.saveFailed), "error");
    }
  }

  return (
    <HeadedSection
      title={text.title}
      titleExtra={state && (
        <OverridePill
          custom={state.source === "project"} onReset={() => void change(null)} resetLabel="Use inherited value"
          defaultLabel={APPROVAL_SOURCE_PILL[state.source]}
        />
      )}
    >
      {failure && !state && <LoadFailed message={failure} onRetry={() => { setFailure(null); void reload(); }} />}
      {!failure && !state && <Spinner />}
      {state && (state.locked ? (
        <>
          <RecordFieldGroup label={text.label} help={text.help}>
            <p>{options.find((option) => option.value === state.value)?.label ?? state.value}</p>
          </RecordFieldGroup>
          <p className="text-muted">{lockedNote}</p>
        </>
      ) : (
        <LabeledSelect
          fixedWidth={FIELD_WIDTH} help={text.help} label={text.label} value={state.value} placeholder={null}
          options={options} onChange={(value) => void change(value as T)}
        />
      ))}
    </HeadedSection>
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
    <HeadedSection title={text.title}>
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
    </HeadedSection>
  );
}
