/**
 * Module: modules/traceability/HierarchyTab
 *
 * The Hierarchy tab of the Traceability page: the tree the project's rules describe, derived on each read and never
 * stored. Each kind of record is shown with the kinds required to link to it, the rule that requires it and a warning
 * where a higher-ranked requirement type is made to link to a lower one.
 *
 * Dependencies: `ruleApi.hierarchy`, `hierarchyTree`, `TreeView`.
 */
import { useCallback, useState } from "react";

import { Badge } from "../../components/Badge";
import { LoadFailed } from "../../components/LoadFailed";
import { Spinner } from "../../components/Spinner";
import { TreeView } from "../../components/TreeView";
import { toErrorMessage } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { hierarchyTree, kindText, type HierarchyTreeNode } from "./hierarchyTree";
import { LINK_PROJECT_LABEL, RULE_LEVEL_LABEL, RULE_LEVEL_TONE, type Hierarchy } from "./ruleTypes";
import { ruleApi } from "./traceabilityApi";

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
  const [failure, setFailure] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setHierarchy(await ruleApi.hierarchy(projectId));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "The rule hierarchy could not be loaded."));
    }
  }, [projectId]);
  useLoadOnChange(load, [projectId]);

  if (failure && !hierarchy) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!hierarchy) return <Spinner />;

  return (
    <section className="card stack" aria-label="Rule hierarchy">
      <TreeView
        nodes={hierarchyTree(hierarchy)} nodeLabel={(entry) => kindText(entry.node)} renderNode={(entry) => <HierarchyRow entry={entry} />}
        emptyText="No rule requires one kind of record to link to another, so there is no hierarchy to show."
      />
    </section>
  );
}
