/**
 * Module: modules/decisions/comparisons/ComparisonDetailPage
 *
 * An options comparison as a page (`/projects/:projectId/modules/decisions/comparisons/:comparisonId`): every move of its path
 * in the header, and below it a tab each for the result, the evaluation matrix, the weights, the evaluators and moderation of
 * independent scoring, and the details (question, conclusion, versions, attachments and comments).
 *
 * Responsibilities:
 * - Offer the next step: start, conclude (`ConcludeComparisonDialog`), approve; and from the menu return, reopen, create a
 *   Decision and save the criteria as the type's template.
 * - Say why a comparison is back in progress, and offer the type's template to one without criteria.
 * - Read what several tabs show (criteria, result, scores, evaluators) once, and again when the comparison changes.
 *
 * Design decisions:
 * - The page offers what the reader may do (`useRecordRights`): a control they may not use is absent, and a next step they may
 *   not make is a padlock with the reason. Content controls are left out while the comparison is locked.
 * - A Decision may be created by any reader, so that row does not depend on the rights on the comparison.
 * - The result, the criteria and the scores are read again whenever the comparison's version changes, because a move can change
 *   them all.
 * - The tab is part of the address (`?view=`). Without one the page opens on the result, or on the matrix while there are no
 *   options, and stays there when the first option is added.
 * - A Decision is offered only where the project uses Decisions, which is a part of the module of its own.
 * - Returning is an approver's act, so it is offered only where the project approves comparisons.
 *
 * External dependencies: `DetailLayout`, `RecordHeader`, the lifecycle hooks, `api`.
 */
import { useEffect, useId, useMemo, useState } from "react";
import { useParams } from "react-router-dom";

import { withLifecycleSkip } from "../../../api/client";
import type { FileAsset } from "../../../api/types";
import { ApprovalAdvisories } from "../../../components/ApprovalAdvisories";
import { ArtefactLinksPanel } from "../../../components/ArtefactLinksPanel";
import { Badge } from "../../../components/Badge";
import { CommentConfirmDialog } from "../../../components/CommentConfirmDialog";
import { ConfirmDialog } from "../../../components/ConfirmDialog";
import { DetailCard } from "../../../components/DetailCard";
import { DetailLayout } from "../../../components/DetailLayout";
import { FileAttachmentList } from "../../../components/FileAttachmentList";
import { lifecycleSteps } from "../../../components/lifecycleSteps";
import type { LifecyclePromote } from "../../../components/LifecycleTrack";
import { MarkdownView } from "../../../components/MarkdownView";
import { Notice } from "../../../components/Notice";
import { PrincipalBadge } from "../../../components/PrincipalBadge";
import { RecordActivity } from "../../../components/RecordActivity";
import { recordActivityKey } from "../../../components/recordActivityKey";
import { RecordCommentsCards } from "../../../components/RecordCommentsCards";
import { RecordFieldGroup } from "../../../components/RecordDetailParts";
import { RecordHeader } from "../../../components/RecordHeader";
import { RecordTags } from "../../../components/RecordTags";
import { Spinner } from "../../../components/Spinner";
import { Tabs, tabPanelProps, type TabDef } from "../../../components/Tabs";
import { useSkipSteps } from "../../../components/useSkipSteps";
import { useAuth } from "../../../context/AuthContext";
import { toErrorMessage, useToast } from "../../../context/ToastContext";
import { useApprovalStatus } from "../../../hooks/useApprovalStatus";
import { useCreatedToast } from "../../../hooks/useCreatedToast";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { useProjectLifecycle } from "../../../hooks/useProjectLifecycle";
import { useProjectPeople } from "../../../hooks/useProjectPeople";
import { useRecordRights } from "../../../hooks/useRecordRights";
import { useProjectSubComponentEnabled } from "../../../hooks/useSubComponentEnabled";
import { useUrlChoice } from "../../../hooks/useUrlFilter";
import * as comparisonsApi from "./api";
import { ComparisonConclusion } from "./ComparisonConclusion";
import { ComparisonEvaluatorsTab } from "./ComparisonEvaluatorsTab";
import { ComparisonFormModal } from "./ComparisonFormModal";
import { ComparisonMatrixTab } from "./ComparisonMatrixTab";
import { ComparisonModerationTab } from "./ComparisonModerationTab";
import { ComparisonResultTab } from "./ComparisonResultTab";
import { ComparisonVersionsCard } from "./ComparisonVersionsCard";
import { ComparisonWeightsTab } from "./ComparisonWeightsTab";
import { ConcludeComparisonDialog } from "./ConcludeComparisonDialog";
import { CreateDecisionFromComparisonDialog } from "./CreateDecisionFromComparisonDialog";
import { EnforcedCriteriaNotice } from "./EnforcedCriteria";
import { COMPARISONS_HELP } from "./help";
import { gridValues } from "./matrixModel";
import type { Evaluators } from "./partTypes";
import { getEvaluators } from "./partsApi";
import { hasContent, templateOf } from "./templateText";
import { COMPARISON_STATUS_DESCRIPTION, COMPARISON_STATUS_LABEL } from "./types";
import type { Comparison, ComparisonTypeEntry, ComparisonUpdateValues, ConcludeValues, Criteria, Ranking } from "./types";
import { useMatrixContent } from "./useMatrixContent";
import { NO_CODES, RecordCodesContext, useShownNames } from "./useShownNames";

/** The main path; a project may turn Approved off. */
const PATH = ["draft", "in_progress", "concluded", "approved"] as const;
const LOCKED_REASON = "Locked: a concluded comparison is changed by reopening it.";

/** The tabs, the most used first; the evaluators and moderation only with independent scoring. */
type View = "result" | "matrix" | "weights" | "evaluators" | "moderation" | "details";
const VIEW_LABEL: Record<View, string> = {
  result: "Result", matrix: "Matrix", weights: "Weights", evaluators: "Evaluators", moderation: "Moderation", details: "Details",
};
const VIEWS = Object.keys(VIEW_LABEL) as View[];
const INDEPENDENT_ONLY: readonly View[] = ["evaluators", "moderation"];

/** The dialog that is open, if any. */
type Dialog = "edit" | "conclude" | "approve" | "return" | "reopen" | "decision" | "save-template";

/** The options comparison in the address. */
export function ComparisonDetailPage() {
  const { projectId = "", comparisonId = "" } = useParams<{ projectId: string; comparisonId: string }>();
  const { user } = useAuth();
  const { showToast } = useToast();
  const { project, orgUsers } = useProjectPeople(projectId);
  const [stored, setComparison] = useState<Comparison | null>(null);
  const names = useShownNames(stored?.record_codes ?? NO_CODES);
  const comparison = useMemo(() => stored && { ...stored, recommended_options: names.showAll(stored.recommended_options) }, [stored, names]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [storedParts, setParts] = useState<{ criteria: Criteria; ranking: Ranking } | null>(null);
  const parts = useMemo(() => storedParts && {
    criteria: { ...storedParts.criteria, items: names.showAll(storedParts.criteria.items) },
    ranking: { ...storedParts.ranking, options: names.showAll(storedParts.ranking.options) },
  }, [storedParts, names]);
  const [evaluators, setEvaluators] = useState<Evaluators | null>(null);
  const [view, setView] = useUrlChoice<View>("view", VIEWS);
  /** The tab shown while the address names none, decided once the options are known. */
  const [firstView, setFirstView] = useState<View | null>(null);
  const tabsId = useId();
  const [types, setTypes] = useState<ComparisonTypeEntry[]>([]);
  const [files, setFiles] = useState<FileAsset[]>([]);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [dialogError, setDialogError] = useState<string | null>(null);
  const lifecycle = useProjectLifecycle(projectId, "options_comparison");
  const approval = useApprovalStatus(projectId ? { projectId } : null, "options_comparison", comparison?.id, comparison?.status);

  const rights = useRecordRights({ projectId }, "options_comparison", comparison?.id, comparison?.row_version);
  const mayEdit = rights.may("edit");

  const decisionsOn = useProjectSubComponentEnabled(projectId, "decisions", "decision");
  const announceDecision = useCreatedToast(projectId, "decision");
  /** Changes when this page links a record, so the Links panel shows it. */
  const [linksKey, setLinksKey] = useState(0);

  const open = (next: Dialog) => { setDialogError(null); setDialog(next); };
  const close = () => { setDialog(null); setDialogError(null); };

  async function reload() {
    try {
      setComparison(await comparisonsApi.getComparison(projectId, comparisonId));
    } catch (err) {
      setLoadError(toErrorMessage(err, "This comparison could not be found, or you do not have access to it."));
    }
  }
  useLoadOnChange(reload, [projectId, comparisonId]);
  const [readingChange, setReadingChange] = useState(false);
  const changed = () => {
    setReadingChange(true);
    void reload().finally(() => setReadingChange(false));
  };

  useEffect(() => {
    let live = true;
    comparisonsApi.listComparisonTypes(projectId).then((rows) => { if (live) setTypes(rows); }).catch(() => { if (live) setTypes([]); });
    return () => { live = false; };
  }, [projectId]);

  useLoadOnChange(async () => {
    try {
      setFiles(await comparisonsApi.listComparisonFiles(projectId, comparisonId));
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load the files of this comparison."), "error");
    }
  }, [projectId, comparisonId]);

  async function loadParts() {
    try {
      const [criteria, ranking] = await Promise.all([
        comparisonsApi.getCriteria(projectId, comparisonId), comparisonsApi.getRanking(projectId, comparisonId),
      ]);
      setParts({ criteria, ranking });
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load the result of this comparison."), "error");
    }
  }
  useLoadOnChange(loadParts, [projectId, comparisonId, comparison?.row_version]);
  const content = useMatrixContent(projectId, comparisonId, comparison?.row_version ?? 0, names);
  if (firstView === null && content.grid) setFirstView(content.grid.option_ids.length === 0 || content.grid.criteria.length === 0 ? "matrix" : "result");

  const independent = comparison?.scoring_mode === "independent";
  async function loadEvaluators() {
    if (!independent) return;
    try {
      setEvaluators(await getEvaluators(projectId, comparisonId));
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load the evaluators of this comparison."), "error");
    }
  }
  useLoadOnChange(loadEvaluators, [projectId, comparisonId, comparison?.row_version, independent]);

  /** Runs a move that needs no answer from a form; a refusal is a toast. */
  async function run(action: () => Promise<Comparison>, message: string) {
    try {
      setComparison(await action());
      showToast(message);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update this comparison."), "error");
    }
  }

  /** What the approver should know, read when the approval dialog opens. */
  const advisories = comparison ? <ApprovalAdvisories projectId={projectId} artefactType="options_comparison" recordId={comparison.id} /> : null;

  const skipSteps = useSkipSteps<Comparison>({
    lifecycle, current: comparison?.status ?? "", labels: COMPARISON_STATUS_LABEL, noun: "comparison",
    move: (target, reason) => {
      if (!comparison || target !== "concluded") return Promise.reject(new Error("This move is not available."));
      return withLifecycleSkip(reason, () => comparisonsApi.concludeComparison(projectId, comparison, {
        recommended_option_ids: comparison.recommended_options.map((o) => o.id), recommendation_reason: comparison.recommendation_reason,
        summary: comparison.summary, recommendation: comparison.recommendation,
      }));
    },
    onMoved: setComparison,
    mayEnter: (state) => state !== "approved" && mayEdit,
  });

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (comparison === null || project === null) return <Spinner />;

  const { status } = comparison;
  const approvalUsed = !lifecycle.disabled.has("approved");
  const template = types.find((t) => t.id === comparison.comparison_type_id)?.template ?? null;
  const criteria = parts?.criteria.items ?? [];
  const gaps = parts?.criteria.enforced_gaps ?? [];
  const canEdit = mayEdit && !comparison.is_locked;
  const hasValues = content.grid !== null && [...gridValues(content.grid).values()].some((value) => value !== "");
  // The template is offered while the comparison has no more than what its type enforces.
  const isBare = criteria.length === 0 || (criteria.every((c) => c.enforced_by_type !== null) && !hasValues);
  const canApplyTemplate = canEdit && parts !== null && isBare && hasContent(template) && template.criteria.length > criteria.length;

  const tabs: TabDef<View>[] = VIEWS.filter((key) => independent || !INDEPENDENT_ONLY.includes(key)).map((key) => ({ key, label: VIEW_LABEL[key] }));
  const active = tabs.find((tab) => tab.key === view)?.key ?? firstView ?? "result";

  const next = lifecycle.nextOnPath(PATH, status);
  const promote: LifecyclePromote | undefined =
    next === "in_progress" ? rights.promote("edit", COMPARISON_STATUS_LABEL.in_progress, {
      to: "in_progress", onPromote: () => void run(() => comparisonsApi.startComparison(projectId, comparison), "Comparison started."),
    })
    : next === "concluded" ? rights.promote("edit", COMPARISON_STATUS_LABEL.concluded, { to: "concluded", onPromote: () => open("conclude") })
    : next === "approved" ? rights.promote("approve", COMPARISON_STATUS_LABEL.approved, approval.approve("approved", () => open("approve")))
    : undefined;
  const offPath = status === "withdrawn" || status === "abandoned" ? {
    key: status, label: COMPARISON_STATUS_LABEL[status], description: COMPARISON_STATUS_DESCRIPTION[status],
    after: lifecycle.lastOnPath(PATH, status === "abandoned" ? "in_progress" : "approved"),
    ...(status === "withdrawn" ? { locked: true, lockedReason: LOCKED_REASON } : {}),
  } : undefined;

  const uploadAttachment = async (file: File): Promise<FileAsset> => {
    const asset = await comparisonsApi.uploadComparisonFile(projectId, comparison.id, file);
    setFiles((prev) => [...prev, asset]);
    return asset;
  };

  async function saveEdit(values: ComparisonUpdateValues) {
    if (!comparison) return;
    setDialogError(null);
    try {
      setComparison(await comparisonsApi.updateComparison(projectId, comparison, values));
      showToast("Comparison updated.");
      close();
    } catch (err) {
      setDialogError(toErrorMessage(err, "Could not update this comparison."));
    }
  }

  async function conclude(values: ConcludeValues) {
    if (!comparison) return;
    setDialogError(null);
    try {
      const { version_number, warnings, ...concluded } = await comparisonsApi.concludeComparison(projectId, comparison, values);
      setComparison(concluded);
      showToast(`Comparison concluded as version ${version_number}.`, "success", { details: warnings.map((w) => w.text) });
      close();
    } catch (err) {
      setDialogError(toErrorMessage(err, "Could not conclude this comparison."));
    }
  }

  async function createDecision(values: { decision_type_id: string; title: string }) {
    if (!comparison) return;
    setDialogError(null);
    try {
      const created = await comparisonsApi.createDecisionFromComparison(projectId, comparison.id, values);
      announceDecision("Decision", { id: created.decision_id, unique_code: created.unique_code }, undefined, created.notices);
      setLinksKey((n) => n + 1);
      close();
    } catch (err) {
      setDialogError(toErrorMessage(err, "Could not create the Decision."));
    }
  }

  async function applyTemplate() {
    if (!comparison) return;
    try {
      const { notices } = await comparisonsApi.applyTemplate(projectId, comparison);
      showToast("The type's template was applied.", "success", { details: notices });
      await reload();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not apply the template."), "error");
    }
  }

  async function saveAsTemplate() {
    if (!comparison || !storedParts) return;
    close();
    try {
      await comparisonsApi.setProjectTemplate(projectId, comparison.comparison_type_id, templateOf(comparison, storedParts.criteria));
      setTypes(await comparisonsApi.listComparisonTypes(projectId));
      showToast("The type's template was replaced.");
    } catch (err) {
      showToast(toErrorMessage(err, "Could not save the template."), "error");
    }
  }

  return (
    <RecordCodesContext.Provider value={comparison.record_codes}>
      <DetailLayout
        record={{ projectId, artefactType: "options_comparison", artefactId: comparison.id }}
        pictures={{ files, upload: canEdit ? uploadAttachment : undefined }}
        activity={
          <RecordActivity
            projectId={projectId} artefactType="options_comparison" artefactId={comparison.id} refreshToken={recordActivityKey(comparison)}
          />
        }
        aside={<ArtefactLinksPanel key={linksKey} projectId={projectId} artefactType="options_comparison" artefactId={comparison.id} />}
      >
        <RecordHeader
          recordLabel="Comparison"
          title={comparison.title}
          code={comparison.unique_code}
          copy={{ artefactType: "options_comparison", code: comparison.unique_code, projectId }}
          approval={approval.status}
          tags={<RecordTags projectId={projectId} artefactType="options_comparison" artefactId={comparison.id} />}
          back={{ to: `/projects/${projectId}/modules/decisions/comparisons`, label: "Options comparisons" }}
          subtitle={comparison.comparison_type_name ?? "—"}
          badges={comparison.is_overdue ? <Badge tone="danger">Overdue</Badge> : undefined}
          onEdit={canEdit ? () => open("edit") : undefined}
          endState={{
            artefactType: "options_comparison", recordId: comparison.id, projectId, onChanged: () => void reload(),
            stateLabels: COMPARISON_STATUS_LABEL, refreshKey: status,
          }}
          actions={[
            skipSteps.menuRow,
            decisionsOn === true && (status === "concluded" || status === "approved") && { label: "Create Decision…", onSelect: () => open("decision") },
            rights.may("approve") && status === "concluded" && approvalUsed && { label: "Return to work…", onSelect: () => open("return") },
            mayEdit && (status === "concluded" || status === "approved") && { label: "Reopen…", onSelect: () => open("reopen") },
            rights.may("save_template") && criteria.length > 0 && { label: "Save as type template…", onSelect: () => open("save-template") },
          ]}
          lifecycle={{
            steps: lifecycle.visibleSteps(
              lifecycleSteps(PATH, COMPARISON_STATUS_LABEL, {
                descriptions: COMPARISON_STATUS_DESCRIPTION, locked: { concluded: LOCKED_REASON, approved: LOCKED_REASON },
              }),
              status,
            ),
            current: status, offPath, promote, skip: skipSteps.track,
          }}
        />
        {comparison.status_reason && (
          <Notice tone="warning" title="Returned to work" label="Why the comparison is in progress again">{comparison.status_reason}</Notice>
        )}
        <EnforcedCriteriaNotice
          projectId={projectId} comparison={comparison} gaps={gaps} onApplied={canEdit ? changed : undefined}
        />
        {canApplyTemplate && (
          <Notice
            title={criteria.length === 0 ? "No evaluation criteria yet" : "Only the enforced criteria so far"} label="Template of the comparison type"
            action={<button type="button" className="btn" onClick={() => void applyTemplate()}>Apply template</button>}
          >
            The type {comparison.comparison_type_name} has a template with evaluation criteria.
          </Notice>
        )}

        <Tabs idPrefix={tabsId} tabs={tabs} active={active} onChange={setView} />
        <div key={active} className="stack" {...tabPanelProps(tabsId, active)}>
          {(!parts || firstView === null) && active !== "details" && <Spinner />}
          {parts && active === "result" && (
            <ComparisonResultTab
              projectId={projectId} comparison={comparison} criteria={parts.criteria} ranking={parts.ranking} editable={canEdit}
              updating={readingChange || parts.criteria.row_version < comparison.row_version}
              mayConfirm={independent ? evaluators?.may_moderate ?? false : mayEdit} onChanged={changed}
            />
          )}
          {parts && active === "matrix" && (
            <ComparisonMatrixTab projectId={projectId} comparison={comparison} criteria={parts.criteria} content={content} editable={canEdit} onChanged={changed} />
          )}
          {parts && active === "weights" && (
            <ComparisonWeightsTab projectId={projectId} comparison={comparison} criteria={parts.criteria} grid={content.grid} editable={canEdit} onChanged={changed} />
          )}
          {INDEPENDENT_ONLY.includes(active) && !evaluators && <Spinner />}
          {parts && evaluators && active === "evaluators" && (
            <ComparisonEvaluatorsTab
              projectId={projectId} comparison={comparison} criteria={parts.criteria} evaluators={evaluators} orgUsers={orgUsers ?? []}
              organizationId={project.organization_id} onChanged={changed} onEvaluatorsChanged={() => void loadEvaluators()}
            />
          )}
          {parts && evaluators && active === "moderation" && (
            <ComparisonModerationTab
              projectId={projectId} comparison={comparison} criteria={parts.criteria} evaluators={evaluators} grid={content.grid} onChanged={changed}
            />
          )}
          {active === "details" && (
            <>
            <DetailCard>
              {comparison.question ? <MarkdownView math text={comparison.question} /> : <p className="text-muted">No question recorded.</p>}
              <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
                <RecordFieldGroup help={COMPARISONS_HELP.owner} label="Owner"><PrincipalBadge principal={comparison.owner} /></RecordFieldGroup>
                {comparison.moderator && (
                  <RecordFieldGroup help={COMPARISONS_HELP.moderator} label="Moderator"><PrincipalBadge principal={comparison.moderator} /></RecordFieldGroup>
                )}
                <RecordFieldGroup help={COMPARISONS_HELP.dueDate} label="Due date"><span>{comparison.due_date ?? "—"}</span></RecordFieldGroup>
              </div>
            </DetailCard>

            <ComparisonConclusion conclusion={comparison} />
            <ComparisonVersionsCard projectId={projectId} comparisonId={comparison.id} reloadKey={comparison.row_version} />

            <DetailCard heading="Attachments" rank="supporting">
              <FileAttachmentList
                files={files} disabled={!canEdit}
                emptyHint={comparison.is_locked ? "This comparison is locked; new attachments can no longer be added." : undefined}
                onUpload={async (file) => { await uploadAttachment(file); }}
                onRemove={async (fileId) => {
                  await comparisonsApi.removeComparisonFile(projectId, comparison.id, fileId);
                  setFiles((prev) => prev.filter((f) => f.id !== fileId));
                }}
              />
            </DetailCard>
            <RecordCommentsCards projectId={projectId} artefactType="options_comparison" recordId={comparison.id} currentUserId={user?.id} />
            </>
          )}
        </div>

        {skipSteps.dialog}
        {dialog === "edit" && (
          <ComparisonFormModal
            initial={comparison} types={types} orgUsers={orgUsers ?? []} organizationId={project.organization_id} projectId={projectId}
            currentUserId={user?.id} error={dialogError} onCancel={close} onUpdate={(values) => void saveEdit(values)}
          />
        )}
        {dialog === "conclude" && (
          <ConcludeComparisonDialog
            projectId={projectId} comparison={comparison} error={dialogError} onApplied={changed} onCancel={close}
            onConclude={(values) => void conclude(values)}
          />
        )}
        {dialog === "decision" && (
          <CreateDecisionFromComparisonDialog
            projectId={projectId} comparison={comparison} error={dialogError} onCancel={close} onCreate={(values) => void createDecision(values)}
          />
        )}
        {dialog === "approve" && (
          <CommentConfirmDialog
            title="Approve this comparison?" intro="This approves the conclusion with its options, criteria and scores. A comment is optional."
            notice={advisories} commentLabel="Approval comment" confirmLabel="Approve" onCancel={close}
            onConfirm={async (comment) => {
              close();
              await run(() => comparisonsApi.approveComparison(projectId, comparison, comment), "Comparison approved.");
            }}
          />
        )}
        {dialog === "return" && (
          <CommentConfirmDialog
            title="Return this comparison to work?" intro="The conclusion is kept as an earlier version. A reason is required."
            commentLabel="Reason" commentRequired confirmLabel="Return to work" onCancel={close}
            onConfirm={async (reason) => {
              close();
              await run(() => comparisonsApi.returnComparison(projectId, comparison, reason), "Comparison returned to work.");
            }}
          />
        )}
        {dialog === "reopen" && (
          <CommentConfirmDialog
            title="Reopen this comparison?"
            intro={`The ${status === "approved" ? "approved conclusion" : "conclusion"} is kept as an earlier version, and the comparison needs a new one. A reason is required.`}
            commentLabel="Reason" commentRequired confirmLabel="Reopen" onCancel={close}
            onConfirm={async (reason) => {
              close();
              await run(() => comparisonsApi.reopenComparison(projectId, comparison, reason), "Comparison reopened.");
            }}
          />
        )}
        {dialog === "save-template" && (
          <ConfirmDialog
            title="Save as the type's template?" confirmTone="primary" confirmLabel="Save as template" onCancel={close}
            message={`The evaluation criteria and scoring settings of this comparison replace this project's template for ${comparison.comparison_type_name ?? "the type"}. Existing comparisons do not change.${gaps.length > 0 ? ` The template then no longer enforces what this comparison does not have: ${gaps.map((g) => g.label).join(", ")}.` : ""}`}
            onConfirm={() => void saveAsTemplate()}
          />
        )}
      </DetailLayout>
    </RecordCodesContext.Provider>
  );
}
