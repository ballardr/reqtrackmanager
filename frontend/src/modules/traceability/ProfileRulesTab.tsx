/**
 * Module: modules/traceability/ProfileRulesTab
 *
 * The Rules tab of a governance profile: the traceability rules every project the profile applies to is judged by.
 *
 * Responsibilities: create (empty or from a built-in template), edit and delete the profile's rules. A profile's rule may
 * name only the organisation's link types, which is what the options offer.
 *
 * Dependencies: `profileRuleApi`, `RulesTable`, `RuleFormModal`, `TemplateChooserModal`.
 */
import { Plus } from "lucide-react";
import { useCallback, useState } from "react";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { LoadFailed } from "../../components/LoadFailed";
import { Spinner } from "../../components/Spinner";
import { SplitButtonTrigger } from "../../components/SplitButtonTrigger";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useAddRequest } from "../../hooks/useAddRequest";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMutation } from "../../hooks/useMutation";
import { RuleFormModal } from "./RuleFormModal";
import { RulesTable } from "./RulesTable";
import { TemplateChooserModal } from "./TemplateChooserModal";
import { ruleTemplates } from "./templates";
import type { Rule, RuleOptions, RuleValues } from "./ruleTypes";
import { profileRuleApi } from "./traceabilityApi";
import { ListMenuItems } from "../../components/ListActions";
import { POLICY_KIND, useProfileKindExport } from "./policyExport";

type Dialog =
  | { kind: "create"; draft?: RuleValues }
  | { kind: "template" }
  | { kind: "edit"; rule: Rule }
  | { kind: "delete"; rule: Rule };

/**
 * @param orgId The organisation.
 * @param profileId The profile.
 */
export function ProfileRulesTab({ orgId, profileId }: { orgId: string; profileId: string }) {
  const exportItems = useProfileKindExport(orgId, profileId, [POLICY_KIND.rules], "rules");
  const run = useMutation();
  const { showToast } = useToast();
  const [rules, setRules] = useState<Rule[] | null>(null);
  const [options, setOptions] = useState<RuleOptions | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const addRequest = useAddRequest();
  const [dialog, setDialog] = useState<Dialog | null>(addRequest === "rule" ? { kind: "create" } : null);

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
      <RulesTable
        actions={(
          <>
            <SplitButtonTrigger
              icon={<Plus size={16} aria-hidden="true" />} label="New rule" onDefaultAction={() => setDialog({ kind: "create" })}
              menuTitle="Add a rule" moreOptionsLabel="More ways to add a rule"
              alternatives={[{ label: "New rule from template", onSelect: () => setDialog({ kind: "template" }) }]}
            />
            <ListMenuItems items={exportItems} />
          </>
        )}
        ariaLabel="Profile rules" rules={rules} options={options} emptyText="This profile holds no traceability rule."
        onOpen={(rule) => setDialog({ kind: "edit", rule })}
        rowMenu={(rule) => [
          { label: "Edit rule", onSelect: () => setDialog({ kind: "edit", rule }) },
          { label: "Delete rule", danger: true, onSelect: () => setDialog({ kind: "delete", rule }) },
        ]}
      />
      {(dialog?.kind === "create" || dialog?.kind === "edit") && (
        <RuleFormModal
          options={options} initial={dialog.kind === "edit" ? dialog.rule : undefined}
          draft={dialog.kind === "create" ? dialog.draft : undefined} onSave={save} onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "template" && (
        <TemplateChooserModal
          title="New rule from template" templates={ruleTemplates(options)}
          onChoose={(draft) => setDialog({ kind: "create", draft })} onClose={() => setDialog(null)}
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
