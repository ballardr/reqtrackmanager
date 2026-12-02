/**
 * Module: components/HandleSettingsPanel
 *
 * The organisation administrator's handle settings: whether handles are shown, the rule new handles are generated
 * from (a preset or a custom template) with a live preview of what the rule gives for an example name and a few
 * members, and the regeneration of chosen people's handles (`HandleRegenerateModal`).
 *
 * Responsibilities:
 * - Read and save the settings (`HandlesApi`); a rule the server refuses is shown beside the field and not saved.
 * - Preview an unsaved rule after a short pause in typing, without changing anything.
 *
 * `api` is injectable for stories.
 */
import { useEffect, useState } from "react";

import { handlesApi, type HandlesApi } from "../api/handles";
import type { HandlePreviewRow, HandleSettings } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useTableSort } from "../hooks/useTableSort";
import type { SortValue } from "../utils/sortRows";
import { CellText } from "./CellText";
import { DirectoryTable, type DirectoryColumn } from "./DirectoryTable";
import { TextField, ToggleField } from "./FormFields";
import { HandleRegenerateModal } from "./HandleRegenerateModal";
import { LabeledSelect } from "./LabeledSelect";
import { Spinner } from "./Spinner";

const CUSTOM = "custom";

/** Sortable value of each column of the preview. */
const PREVIEW_SORT_VALUES: Record<string, (row: HandlePreviewRow) => SortValue> = {
  person: (r) => r.display_name,
  current: (r) => r.current ?? "",
  proposed: (r) => r.proposed,
};

/**
 * @param organizationId The organisation to administer.
 * @param api The calls (the live ones by default).
 */
export function HandleSettingsPanel({ organizationId, api = handlesApi }: { organizationId: string; api?: HandlesApi }) {
  const strings = useStrings();
  const text = strings.handles;
  const { showToast } = useToast();
  const [settings, setSettings] = useState<HandleSettings | null>(null);
  const [failed, setFailed] = useState(false);
  const [enabled, setEnabled] = useState(true);
  const [selfService, setSelfService] = useState(true);
  const [rule, setRule] = useState("");
  const [custom, setCustom] = useState(false);
  const [preview, setPreview] = useState<HandlePreviewRow[]>([]);
  const [ruleError, setRuleError] = useState<string | null>(null);
  const [regenerating, setRegenerating] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const table = useTableSort(preview, PREVIEW_SORT_VALUES);

  useLoadOnChange(async () => {
    try {
      const found = await api.settings(organizationId);
      setSettings(found);
      setEnabled(found.enabled);
      setSelfService(found.self_service);
      setRule(found.rule);
      setCustom(!found.presets.includes(found.rule));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [api, organizationId, reloadKey]);

  useEffect(() => {
    if (!settings || rule.trim() === "") return;
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const rows = await api.previewRule(organizationId, rule.trim());
        if (!cancelled) {
          setPreview(rows);
          setRuleError(null);
        }
      } catch (err) {
        if (!cancelled) {
          setPreview([]);
          setRuleError(toErrorMessage(err, text.invalidRule));
        }
      }
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [api, organizationId, rule, settings, text.invalidRule]);

  async function save() {
    try {
      const saved = await api.saveSettings(organizationId, enabled, selfService, rule.trim());
      setSettings(saved);
      showToast(text.saved);
    } catch (err) {
      showToast(toErrorMessage(err, text.saveFailed), "error");
    }
  }

  if (failed && !settings) return <p className="text-muted" role="alert">{text.loadFailed}</p>;
  if (!settings) return <Spinner />;

  const dirty = enabled !== settings.enabled || selfService !== settings.self_service || rule.trim() !== settings.rule;
  const ruleOptions = [
    ...settings.presets.map((value) => ({ value, label: `${text.rulePreset[value] ?? value} (${value})` })),
    { value: CUSTOM, label: text.customRule },
  ];
  const columns: DirectoryColumn<HandlePreviewRow>[] = [
    {
      key: "person", label: text.previewPerson, sortable: true,
      render: (r) => <CellText lines={2}>{r.user_id === null ? `${r.display_name} (${text.previewExample})` : r.display_name}</CellText>,
    },
    { key: "current", label: text.previewCurrent, sortable: true, render: (r) => <CellText lines={2}>{r.current ? `@${r.current}` : ""}</CellText> },
    { key: "proposed", label: text.previewNew, sortable: true, render: (r) => <CellText lines={2}>{`@${r.proposed}`}</CellText> },
  ];

  return (
    <div className="stack" data-testid="handle-settings-panel">
      <ToggleField label={text.enabledLabel} help={strings.help.handlesEnabled} checked={enabled} onChange={setEnabled} />
      <ToggleField label={text.selfServiceLabel} help={strings.help.handlesSelfService} checked={selfService} onChange={setSelfService} />
      <LabeledSelect
        label={text.ruleLabel} help={strings.help.handleRule} placeholder={null} options={ruleOptions}
        value={custom ? CUSTOM : rule}
        onChange={(next) => {
          if (next === CUSTOM) setCustom(true);
          else { setCustom(false); setRule(next); }
        }}
      />
      {custom && (
        <TextField
          label={text.customRuleLabel} helpNotNeeded value={rule} onChange={setRule}
          hint={ruleError ?? undefined} inputProps={{ spellCheck: false, maxLength: 100 }}
        />
      )}
      {!custom && ruleError && <p role="alert" style={{ color: "var(--color-danger)" }}>{ruleError}</p>}
      <h4 style={{ margin: 0 }}>{text.previewHeading}</h4>
      <DirectoryTable
        ariaLabel={text.previewTable} columns={columns} rows={table.rows} rowKey={(r) => r.user_id ?? "example"} emptyState=""
        sort={table.sort} onSort={table.onSort}
      />
      <div className="row" style={{ gap: "var(--space-3)" }}>
        <button type="button" className="btn btn-primary" disabled={!dirty || ruleError !== null || rule.trim() === ""} onClick={() => void save()}>
          {text.save}
        </button>
        <button type="button" className="btn" onClick={() => setRegenerating(true)}>{text.regenerate}</button>
      </div>
      {regenerating && (
        <HandleRegenerateModal organizationId={organizationId} api={api} onClose={() => setRegenerating(false)} onDone={() => setReloadKey((n) => n + 1)} />
      )}
    </div>
  );
}
