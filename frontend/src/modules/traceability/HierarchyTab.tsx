/**
 * Module: modules/traceability/HierarchyTab
 *
 * The Hierarchy tab of the Traceability page: the tree the project's rules describe, derived on each read and never
 * stored. Each kind of record is shown with the kinds required to link to it, the rule that requires it and a warning
 * where a higher-ranked requirement type is made to link to a lower one. The same rules can
 * be shown as one diagram, which also holds the alternatives and conditions the tree cannot show.
 *
 * Design decisions: the diagram names record types and conditions from the editors' choices, which a person who cannot manage
 * rules reads with the matrices part; where they cannot be read the tree is the only view.
 *
 * Dependencies: `ruleApi`, `matrixApi.options`, `hierarchyTree`, `TreeView`, `RulesDiagram`.
 */
import { GitBranch, Workflow } from "lucide-react";
import { useCallback, useState } from "react";

import { Badge } from "../../components/Badge";
import { HeadedSection } from "../../components/HeadedSection";
import { LoadFailed } from "../../components/LoadFailed";
import { Spinner } from "../../components/Spinner";
import { TreeView } from "../../components/TreeView";
import { ViewSwitch } from "../../components/ViewSwitch";
import { toErrorMessage } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useUiPreference } from "../../hooks/useUiPreference";
import { hierarchyTree, kindText, type HierarchyTreeNode } from "./hierarchyTree";
import { governanceRowPath } from "./paths";
import { RulesDiagram } from "./RulesDiagram";
import { RuleSummaryDialog } from "./RuleSummaryDialog";
import {
  LINK_PROJECT_LABEL, RULE_LEVEL_LABEL, RULE_LEVEL_TONE, type EditorOptions, type EffectiveRule, type Hierarchy, type ProjectRules,
} from "./ruleTypes";
import { matrixApi, ruleApi } from "./traceabilityApi";

function HierarchyRow({ entry }: { entry: HierarchyTreeNode }) {
  return (
    <span data-stress-row="" className="stack" style={{ gap: "var(--space-1)", minWidth: 0, paddingBottom: "var(--space-2)" }}>
      <span className="row" style={{ gap: "var(--space-2)", alignItems: "center" }}>
        <strong>{kindText(entry.node)}</strong>
        {entry.node.rank !== null && <span className="text-muted">{`Rank ${entry.node.rank}`}</span>}
        {entry.repeated && <span className="text-muted">Shown above</span>}
      </span>
      {entry.edges.map((edge) => (
        <span key={`${edge.rule_id}:${edge.minimum}`} className="row" style={{ gap: "var(--space-2)", alignItems: "center" }}>
          <Badge tone={RULE_LEVEL_TONE[edge.level]}>{RULE_LEVEL_LABEL[edge.level]}</Badge>
          <span className="text-muted">
            {`Required by ${edge.rule_name}: at least ${edge.minimum}`}
            {edge.optional ? ", as one of several alternatives" : ""}
            {edge.projects.length > 0 ? ` (${edge.projects.map((p) => LINK_PROJECT_LABEL[p].toLowerCase()).join(", ")})` : ""}
          </span>
          {edge.rank_conflict && <Badge tone="warning">Rank conflict</Badge>}
        </span>
      ))}
    </span>
  );
}

/** @param projectId The project. */
export function HierarchyTab({ projectId }: { projectId: string }) {
  const [hierarchy, setHierarchy] = useState<Hierarchy | null>(null);
  const [drawing, setDrawing] = useState<{ rules: ProjectRules; options: EditorOptions } | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [opened, setOpened] = useState<EffectiveRule | null>(null);
  const [view, setView] = useUiPreference<string>("view_mode:traceability_hierarchy", "tree");

  const load = useCallback(async () => {
    try {
      const [found, rules] = await Promise.all([ruleApi.hierarchy(projectId), ruleApi.list(projectId)]);
      setHierarchy(found);
      setFailure(null);
      const options = await (rules.can_manage ? ruleApi.options(projectId) : matrixApi.options(projectId)).catch(() => null);
      setDrawing(options && { rules, options });
    } catch (err) {
      setFailure(toErrorMessage(err, "The rule hierarchy could not be loaded."));
    }
  }, [projectId]);
  useLoadOnChange(load, [projectId]);

  if (failure && !hierarchy) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!hierarchy) return <Spinner />;

  return (
    <div className="card stack">
      <HeadedSection
        title="Rule hierarchy"
        actions={drawing && (
          <ViewSwitch
            label="Hierarchy view" active={view === "diagram" ? "diagram" : "tree"} onChange={setView}
            options={[{ key: "tree", label: "Tree", icon: GitBranch }, { key: "diagram", label: "Diagram", icon: Workflow }]}
          />
        )}
      >
      {drawing && view === "diagram" ? (
        <RulesDiagram
          rules={drawing.rules.rules} options={drawing.options} ariaLabel="Rules in effect" onOpen={(rule) => setOpened(rule as EffectiveRule)}
          emptyText="No traceability rule is in effect in this project."
        />
      ) : (
        <TreeView
          nodes={hierarchyTree(hierarchy)} nodeLabel={(entry) => kindText(entry.node)} renderNode={(entry) => <HierarchyRow entry={entry} />}
          emptyText="No rule requires one kind of record to link to another, so there is no hierarchy to show."
        />
      )}
      </HeadedSection>
      {opened && drawing && (
        <RuleSummaryDialog
          rule={opened} options={drawing.options} onClose={() => setOpened(null)}
          editPath={drawing.rules.can_manage && opened.can_edit ? governanceRowPath(projectId, "traceability-rules") : undefined}
        />
      )}
    </div>
  );
}
