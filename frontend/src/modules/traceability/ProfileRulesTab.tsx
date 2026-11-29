/**
 * Module: modules/traceability/ProfileRulesTab
 *
 * The Rules tab of a governance profile: the traceability rules every project the profile applies to is judged by.
 *
 * Responsibilities: create, edit and delete the profile's rules. A profile's rule may name only the organisation's link
 * types, which is what the options offer.
 *
 * Dependencies: `profileRuleApi`, `RulesTable`, `RuleFormModal`.
 */
import { Plus } from "lucide-react";
import { useCallback, useState } from "react";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { LoadFailed } from "../../components/LoadFailed";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMutation } from "../../hooks/useMutation";
import { RuleFormModal } from "./RuleFormModal";
import { RulesTable } from "./RulesTable";
import type { Rule, RuleOptions, RuleValues } from "./ruleTypes";
import { profileRuleApi } from "./traceabilityApi";

type Dialog = { kind: "create" } | { kind: "edit"; rule: Rule } | { kind: "delete"; rule: Rule };

/**
 * @param orgId The organisation.
 * @param profileId The profile.
 */
export function ProfileRulesTab({ orgId, profileId }: { orgId: string; profileId: string }) {
  const run = useMutation();
  const { showToast } = useToast();
  const [rules, setRules] = useState<Rule[] | null>(null);
  const [options, setOptions] = useState<RuleOptions | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [dialog, setDialog] = useState<Dialog | null>(null);

  const load = useCallback(async () => {
    try {
      const [loaded, offered] = await Promise.all([profileRuleApi.list(orgId, profileId), profileRuleApi.options(orgId)]);
      setRules(loaded);
      setOptions(offered);
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "The profile's rules could not be loaded."));
    }
  }, [orgId, profileId]);
  useLoadOnChange(load, [orgId, profileId]);

  async function save(values: RuleValues) {
    if (dialog?.kind === "edit") await profileRuleApi.update(orgId, profileId, dialog.rule.id, values);
    else await profileRuleApi.create(orgId, profileId, values);
    showToast(dialog?.kind === "edit" ? "Rule saved." : "Rule created.");
    await load();
  }

  async function remove(rule: Rule) {
    setDialog(null);
    if (await run(() => profileRuleApi.remove(orgId, profileId, rule.id), { success: "Rule deleted.", failure: "Could not delete the rule." })) {
      await load();
    }
  }

  if (failure && !rules) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!rules || !options) return <Spinner />;

  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button type="button" className="btn btn-primary" onClick={() => setDialog({ kind: "create" })}>
          <Plus size={16} aria-hidden="true" /> New rule
        </button>
      </div>
      <RulesTable
        ariaLabel="Profile rules" rules={rules} options={options} emptyText="This profile holds no traceability rule."
        rowMenu={(rule) => [
          { label: "Edit rule", onSelect: () => setDialog({ kind: "edit", rule }) },
          { label: "Delete rule", danger: true, onSelect: () => setDialog({ kind: "delete", rule }) },
        ]}
      />
      {(dialog?.kind === "create" || dialog?.kind === "edit") && (
        <RuleFormModal
          options={options} initial={dialog.kind === "edit" ? dialog.rule : undefined}
          onPreset={(key, values) => profileRuleApi.preset(orgId, key, values)} onSave={save} onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={`Delete "${dialog.rule.name}"?`}
          message="The rule is removed from every project the profile applies to. Links are not changed."
          confirmLabel="Delete" onConfirm={() => void remove(dialog.rule)} onCancel={() => setDialog(null)}
        />
      )}
    </div>
  );
}
