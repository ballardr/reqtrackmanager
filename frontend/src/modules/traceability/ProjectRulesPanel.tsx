/**
 * Module: modules/traceability/ProjectRulesPanel
 *
 * The "Traceability rules" section of Project Administration's Governance group: every rule in effect for the project, from its
 * governance profiles, its own or its nearest ancestor's, with what each finds.
 *
 * Responsibilities:
 * - Create (empty or from a built-in template), edit and delete the project's own rules; hide a rule of an optional profile
 *   and show hidden ones again.
 * - Open a rule's results (`RuleCountsDialog`).
 * - Show a person who cannot manage rules a read-only table.
 * - Where the organisation does not allow the project its own rules, say so, offer no new rule and let the project's own,
 *   marked as not in effect, only be deleted.
 *
 * Design decisions: the rule editor's choices need the management right, so a reader's rules are worded from the matrix
 * choices every member may read; with matrices off the reader's table leaves the wording out.
 *
 * Dependencies: `ruleApi`, `matrixApi`, `RulesTable`, `RuleFormModal`, `TemplateChooserModal`.
 */
import { Plus } from "lucide-react";
import { useCallback, useState } from "react";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { ListMenuItems } from "../../components/ListActions";
import { LoadFailed } from "../../components/LoadFailed";
import { POLICY_KIND, usePolicyKindExport } from "./policyExport";
import { ProjectDefinitionNotice } from "../../components/ProjectDefinitionNotice";
import { RestoreOrgDefaultsButton } from "../../components/RestoreOrgDefaultsButton";
import { Spinner } from "../../components/Spinner";
import { SplitButtonTrigger } from "../../components/SplitButtonTrigger";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useAddRequest } from "../../hooks/useAddRequest";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMutation } from "../../hooks/useMutation";
import { useProjectDefinition } from "../../hooks/useProjectDefinition";
import { RuleCountsDialog } from "./RuleCountsDialog";
import { RuleFormModal } from "./RuleFormModal";
import { RuleSummaryDialog } from "./RuleSummaryDialog";
import { RulesTable } from "./RulesTable";
import { TemplateChooserModal } from "./TemplateChooserModal";
import { ruleTemplates } from "./templates";
import type { EditorOptions, EffectiveRule, ProjectRules, Rule, RuleOptions, RuleValues } from "./ruleTypes";
import { matrixApi, ruleApi } from "./traceabilityApi";

type Dialog =
  | { kind: "create"; draft?: RuleValues }
  | { kind: "template" }
  | { kind: "edit"; rule: Rule }
  | { kind: "delete"; rule: Rule }
  | { kind: "hide"; rule: Rule }
  | { kind: "results"; rule: Rule }
  | { kind: "summary"; rule: Rule };

/** @param projectId The project whose rules are shown. */
export function ProjectRulesPanel({ projectId }: { projectId: string }) {
  const exportItems = usePolicyKindExport("project", projectId, [POLICY_KIND.rules], "rules");
  const run = useMutation();
  const { showToast } = useToast();
  const [data, setData] = useState<ProjectRules | null>(null);
  const [options, setOptions] = useState<RuleOptions | null>(null);
  const [readerOptions, setReaderOptions] = useState<EditorOptions | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const addRequest = useAddRequest();
  const [dialog, setDialog] = useState<Dialog | null>(addRequest === "rule" ? { kind: "create" } : null);
  const definition = useProjectDefinition(projectId, "traceability_rule");

  const load = useCallback(async () => {
    try {
      const loaded = await ruleApi.list(projectId);
      setData(loaded);
      setFailure(null);
      if (loaded.can_manage) setOptions(await ruleApi.options(projectId));
      else setReaderOptions(await matrixApi.options(projectId).catch(() => null));
    } catch (err) {
      setFailure(toErrorMessage(err, "The traceability rules could not be loaded."));
    }
  }, [projectId]);
  useLoadOnChange(load, [projectId]);

  async function save(values: RuleValues) {
    if (dialog?.kind === "edit") await ruleApi.update(projectId, dialog.rule.id, values);
    else await ruleApi.create(projectId, values);
    showToast(dialog?.kind === "edit" ? "Rule saved." : "Rule created.");
    await load();
    await definition.reload();
  }

  async function remove(rule: Rule, hide: boolean) {
    setDialog(null);
    const ok = await run(
      () => (hide ? ruleApi.hide(projectId, rule.id) : ruleApi.remove(projectId, rule.id)),
      hide
        ? { success: "Rule hidden in this project.", failure: "Could not hide the rule." }
        : { success: "Rule deleted.", failure: "Could not delete the rule." },
    );
    if (ok) {
      await load();
      await definition.reload();
    }
  }

  if (failure && !data) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!data) return <Spinner />;

  const rowMenu = (row: Rule): ActionMenuItem[] => {
    const rule = row as EffectiveRule;
    const kept = rule.in_effect === false;
    return [
      ...(rule.hidden || kept ? [] : [{ label: "Show results", onSelect: () => setDialog({ kind: "results", rule }) }]),
      ...(rule.can_edit ? [{ label: "Edit rule", onSelect: () => setDialog({ kind: "edit", rule }) }] : []),
      ...(rule.can_edit || (kept && data.can_manage) ? [{ label: "Delete rule", danger: true, onSelect: () => setDialog({ kind: "delete", rule }) }] : []),
      ...(rule.can_hide && !rule.hidden ? [{ label: "Hide in this project", onSelect: () => setDialog({ kind: "hide", rule }) }] : []),
    ];
  };

  return (
    <div className="stack">
      <ProjectDefinitionNotice definition={definition} />
      <RulesTable
        actions={data.can_manage && (
          <>
            <RestoreOrgDefaultsButton
              noun="rules"
              hidden={data.rules.filter((rule) => rule.hidden).map((rule) => ({ id: rule.id, name: rule.name }))}
              onRestore={async (ids) => {
                await ruleApi.restore(projectId, ids);
                showToast("Rules shown again.");
                await load();
              }}
            />
            {definition.allowed && (
              <SplitButtonTrigger
                icon={<Plus size={16} aria-hidden="true" />} label="New rule" disabled={!options}
                onDefaultAction={() => setDialog({ kind: "create" })} menuTitle="Add a rule" moreOptionsLabel="More ways to add a rule"
                alternatives={[{ label: "New rule from template", onSelect: () => setDialog({ kind: "template" }) }]}
              />
            )}
            <ListMenuItems items={exportItems} />
          </>
        )}
        project ariaLabel="Traceability rules" rules={data.rules} options={options ?? readerOptions} rowMenu={rowMenu}
        onOpen={(rule) => setDialog({ kind: options && (rule as EffectiveRule).can_edit ? "edit" : "summary", rule })}
        emptyText="No traceability rule applies to this project. With no rule, no record is required to link to anything."
      />
      {options && ((dialog?.kind === "create" && definition.allowed) || dialog?.kind === "edit") && (
        <RuleFormModal
          options={options} initial={dialog.kind === "edit" ? dialog.rule : undefined}
          draft={dialog.kind === "create" ? dialog.draft : undefined}
          onPreview={(values) => ruleApi.preview(projectId, values)} onSave={save} onClose={() => setDialog(null)}
        />
      )}
      {options && dialog?.kind === "template" && (
        <TemplateChooserModal
          title="New rule from template" templates={ruleTemplates(options)}
          onChoose={(draft) => setDialog({ kind: "create", draft })} onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={`Delete "${dialog.rule.name}"?`}
          message="The rule is removed and no record is judged by it. Exceptions raised against it stop covering. Links are not changed."
          confirmLabel="Delete" onConfirm={() => void remove(dialog.rule, false)} onCancel={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "hide" && (
        <ConfirmDialog
          title={`Hide "${dialog.rule.name}" in this project?`}
          message="Records of this project are no longer judged by the rule. Other projects are unaffected, and it can be shown again."
          confirmLabel="Hide" onConfirm={() => void remove(dialog.rule, true)} onCancel={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "summary" && (options ?? readerOptions) && (
        <RuleSummaryDialog rule={dialog.rule as EffectiveRule} options={(options ?? readerOptions)!} onClose={() => setDialog(null)} />
      )}
      {dialog?.kind === "results" && (
        <RuleCountsDialog projectId={projectId} ruleId={dialog.rule.id} ruleName={dialog.rule.name} sourceType={dialog.rule.source_type} onClose={() => setDialog(null)} />
      )}
    </div>
  );
}
