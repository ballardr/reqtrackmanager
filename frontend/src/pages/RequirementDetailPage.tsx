import { useApprovalStatus } from "../hooks/useApprovalStatus";
import { useMutation } from "../hooks/useMutation";
import { useRecordCode } from "../hooks/useRecordCode";
import { Bell, BellOff, Check, FolderOpen, GitPullRequest, Plus, Trash2 } from "lucide-react";
import { RecordCode } from "../components/RecordCode";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { artefactLinksApi } from "../api/artefactLinks";
import { api } from "../api/client";
import { ActionMenu } from "../components/ActionMenu";
import { listRequirementTypes } from "../api/requirementTypes";
import type {
  ActionTypeDefinition,
  Comment,
  CustomFieldDefinition,
  FileAsset,
  Organization,
  OrgUser,
  Project,
  ProjectStage,
  Requirement,
  LinkedRequirementAction,
  RequirementAction,
  RequirementReviewOutcome,
  PrincipalRef,
  RequirementVersionEntry,
} from "../api/types";
import {
  ENTITY_ACCENT_COLOR,
  REQUIREMENT_ACTION_OUTCOME_LABEL,
  REQUIREMENT_ACTION_OUTCOME_TONE,
  REQUIREMENT_LEVEL_LABEL,
  REQUIREMENT_STATUS_LABEL,
  principalRef,
  REQUIREMENT_STATUS_TONE,
} from "../api/types";
import { ArtefactLinksPanel, type LinksChangeRequestMode } from "../components/ArtefactLinksPanel";
import { RecordActivity } from "../components/RecordActivity";
import { RecordTags } from "../components/RecordTags";
import { RequirementPlaces } from "../components/RequirementPlaces";
import { PrincipalBadge } from "../components/PrincipalBadge";
import { useWatchingTab } from "../hooks/useWatchingTab";
import { RequirementFields } from "../components/RequirementFields";
import { EMPTY_REQUIREMENT_FIELDS, requirementTypeSelection, type RequirementFieldValues } from "../components/requirementFieldValues";
import type { EffectiveTypeRow } from "../components/TypeVocabularyPanels";
import { ArtefactCommentsSection } from "../components/ArtefactCommentsSection";
import { CommentConfirmDialog } from "../components/CommentConfirmDialog";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { CustomFieldsForm } from "../components/CustomFieldsForm";
import { DetailLayout } from "../components/DetailLayout";
import { FileAttachmentList } from "../components/FileAttachmentList";
import { Modal } from "../components/Modal";
import { Popover } from "../components/Popover";
import { ResourcePickerModal } from "../components/ResourcePickerModal";
import { Spinner } from "../components/Spinner";
import { RecordHeader } from "../components/RecordHeader";
import type { LifecyclePromote } from "../components/LifecycleTrack";
import { lifecycleSteps } from "../components/lifecycleSteps";
import { useConfirmedAction } from "../components/useConfirmedAction";
import { useAuth } from "../context/AuthContext";
import { useOrgLabelCapitalized } from "../context/BrandingContext";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useMyProjectRoles } from "../hooks/useMyProjectRoles";
import { useProjectEnabledModules } from "../hooks/useProjectEnabledModules";
import { getInstalledModule } from "../modules/registry";
import { Badge } from "../components/Badge";
import { TextAreaField, TextField } from "../components/FormFields";
import { LabeledSelect } from "../components/LabeledSelect";
import { FormActions } from "../components/FormActions";
import { ActionFields } from "../components/ActionFields";
import { FormGrid, FormGridFull } from "../components/FormGrid";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { DetailCard } from "../components/DetailCard";
import { MarkdownView } from "../components/MarkdownView";

/**
 * Requirement detail view: direct editing while unlocked, a discussion thread,
 * a change log that excludes discussion comments, a Links card (the server
 * resolves direction and display name) and an Actions card for
 * `RequirementActionLink`s.
 * Links are ungated by default (metadata, not governed content); a project, or
 * an org-wide force minus a per-project exemption, can gate link add/remove
 * through `ADD_LINK`/`REMOVE_LINK` change requests. Actions are always gated
 * once locked (`services.requirements.LOCKED_STATUSES`) through
 * `ADD_ACTION`/`REMOVE_ACTION` change requests. See `docs/decisions.md`.
 */
export function RequirementDetailPage() {
  const run = useMutation();
  const strings = useStrings();
  const recordCode = useRecordCode();
  const { projectId, requirementId } = useParams<{ projectId: string; requirementId: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { showToast } = useToast();
  const myRoles = useMyProjectRoles(projectId);
  const orgLabelCap = useOrgLabelCapitalized();
  const canArchive = myRoles.includes("project_manager") || myRoles.includes("project_administrator");
  // The usual approver is the Project Manager, not the Administrator; the approval policy can add approvers or restrict
  // approval to its own (`approval.offered`), and the server enforces either way.
  const canApprove = myRoles.includes("project_manager");
  const canEdit = canArchive || myRoles.includes("stakeholder");
  const [requirement, setRequirement] = useState<Requirement | null>(null);
  const approval = useApprovalStatus(projectId ? { projectId } : null, "requirement", requirement?.id, requirement?.status);
  const [history, setHistory] = useState<RequirementVersionEntry[]>([]);
  const [comments, setComments] = useState<Comment[]>([]);
  const [form, setForm] = useState<RequirementFieldValues & { changeNote: string }>({ ...EMPTY_REQUIREMENT_FIELDS, changeNote: "" });
  // Guards `form` against the non-awaited `reload()` (run after unrelated
  // mutations) overwriting an edit made while it is in flight. Set by
  // `updateForm`, cleared once `save()` succeeds; same race as OrgAdminPage's
  // advancedDirtyRef.
  const formDirtyRef = useRef(false);

  function updateForm(updater: (f: typeof form) => typeof form) {
    formDirtyRef.current = true;
    setForm(updater);
  }

  const [saveError, setSaveError] = useState<string | null>(null);
  const [approving, setApproving] = useState(false);
  const [files, setFiles] = useState<FileAsset[]>([]);
  const [customFieldDefs, setCustomFieldDefs] = useState<CustomFieldDefinition[]>([]);
  const [customFieldValues, setCustomFieldValues] = useState<Record<string, unknown>>({});
  const [stages, setStages] = useState<ProjectStage[]>([]);
  const [requirementTypes, setRequirementTypes] = useState<EffectiveTypeRow[]>([]);
  const [reviewOutcome, setReviewOutcome] = useState<RequirementReviewOutcome>("met");
  const [reviewComment, setReviewComment] = useState("");
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  // Organisation id for browsing the org's shared resources; set once the
  // project resolves, independent of the org-member-only calls below.
  const [loadError, setLoadError] = useState<string | null>(null);
  const [organizationId, setOrganizationId] = useState<string | null>(null);
  const watchingTab = useWatchingTab({
    recordPath: projectId && requirementId ? `/api/v1/projects/${projectId}/requirements/${requirementId}` : undefined,
    organizationId: organizationId ?? undefined, projectId, canManage: canArchive, refreshKey: requirement?.is_subscribed,
  });
  const [showResourcePicker, setShowResourcePicker] = useState(false);
  // Whether link add/remove is gated: the project's
  // `require_change_request_for_approved_links` plus the org's force (minus
  // `exempt_from_org_link_lock`). Best-effort: if the org fetch fails,
  // `orgForceLinksLocked` stays false.
  const [project, setProject] = useState<Project | null>(null);
  const [orgForceLinksLocked, setOrgForceLinksLocked] = useState(false);

  // --- Traceability links (C-G-09) ------------------------------------
  // The shared Links panel (`ArtefactLinksPanel`) shows and edits every link.
  // This page decides only whether changes go through a change request
  // (`linksLockedForCR`) and supplies those calls; the token is bumped after
  // anything that could change links so the panel reloads.
  const [linksRefreshToken, setLinksRefreshToken] = useState(0);
  // Module-contributed sections (`requirementDetailSections`) render under the
  // Links panel; this page never imports a specific module's entity (same
  // convention as `overviewWidgets`).
  const { modules: enabledModules } = useProjectEnabledModules(projectId ?? null);
  const contributedLinkSections =
    projectId && requirementId && organizationId
      ? enabledModules.flatMap((entry) =>
          (getInstalledModule(entry.module_key)?.requirementDetailSections ?? []).map((section) => ({
            key: `${entry.module_key}:${section.key}`,
            node: section.render({ projectId, requirementId, organizationId, refreshToken: linksRefreshToken }),
          }))
        )
      : [];

  // --- Linked requirement actions --------------------------------------
  // "Link existing" is a one-field `Popover`, "create and link" opens a
  // `Modal`, and unlinking goes through `ConfirmDialog`.
  const [linkedActions, setLinkedActions] = useState<LinkedRequirementAction[]>([]);
  const [projectActionTypes, setProjectActionTypes] = useState<ActionTypeDefinition[]>([]);
  const [projectActions, setProjectActions] = useState<RequirementAction[]>([]);
  const [existingActionToLink, setExistingActionToLink] = useState("");
  const [linkExistingActionPopoverOpen, setLinkExistingActionPopoverOpen] = useState(false);
  const linkExistingActionTriggerRef = useRef<HTMLButtonElement>(null);
  const [showCreateAction, setShowCreateAction] = useState(false);
  const [newActionTitle, setNewActionTitle] = useState("");
  const [newActionDescription, setNewActionDescription] = useState("");
  const [newActionTypeId, setNewActionTypeId] = useState("");
  const [newActionAssignee, setNewActionAssignee] = useState<PrincipalRef | null>(null);
  const [newActionDueDate, setNewActionDueDate] = useState("");
  // Once locked, both flows above route through an ADD_ACTION change
  // request instead of the direct endpoint — same "reason for
  // change" field every other change request requires.
  const [addActionReason, setAddActionReason] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionToUnlink, setActionToUnlink] = useState<RequirementAction | null>(null);
  // Only rendered/required once
  // `requirement.is_locked` (unlinking an action is unconditionally gated
  // once locked, unlike links above).
  const [unlinkActionReason, setUnlinkActionReason] = useState("");

  function userDisplayName(userId: string | null): string {
    if (!userId) return strings.reviews.unassigned;
    return orgUsers.find((u) => u.user_id === userId)?.display_name ?? userId;
  }

  async function reload() {
    if (!projectId || !requirementId) return;
    const [req, hist, comm, fls, defs, stgs, actTypes, linkedActs, allActs, types] = await Promise.all([
      api.get<Requirement>(`/api/v1/projects/${projectId}/requirements/${requirementId}`),
      api.get<RequirementVersionEntry[]>(`/api/v1/projects/${projectId}/requirements/${requirementId}/history`),
      api.get<Comment[]>(`/api/v1/projects/${projectId}/requirements/${requirementId}/comments`),
      api.get<FileAsset[]>(`/api/v1/projects/${projectId}/requirements/${requirementId}/files`),
      api.get<CustomFieldDefinition[]>(`/api/v1/projects/${projectId}/custom-fields?entity_kind=requirement`),
      api.get<ProjectStage[]>(`/api/v1/projects/${projectId}/stages`),
      api.get<ActionTypeDefinition[]>(`/api/v1/projects/${projectId}/action-types`),
      api.get<LinkedRequirementAction[]>(`/api/v1/projects/${projectId}/requirements/${requirementId}/actions`),
      api.get<RequirementAction[]>(`/api/v1/projects/${projectId}/actions`),
      listRequirementTypes(projectId),
    ]);
    setRequirementTypes(types);
    setRequirement(req);
    setHistory(hist);
    setComments(comm);
    setFiles(fls);
    setCustomFieldDefs(defs);
    // Submitted together with `form` in the same save() PUT below, so it
    // shares formDirtyRef's guard against the same reload() race.
    if (!formDirtyRef.current) setCustomFieldValues(req.custom_fields);
    setStages(stgs);
    setProjectActionTypes(actTypes);
    setLinkedActions(linkedActs);
    setProjectActions(allActs);
    setLinksRefreshToken((t) => t + 1);
    if (!formDirtyRef.current) {
      setForm({
        name: req.name,
        reasoning: req.reasoning,
        clarification: req.clarification,
        description: req.description,
        changeNote: "",
        targetStageId: req.target_stage_id,
        level: req.level,
        typeId: requirementTypeSelection(types, req),
        reviewDate: req.review_date ?? "",
        reviewLeadDays: req.review_lead_days != null ? String(req.review_lead_days) : "",
        owner: principalRef(req.owner),
        reviewer: principalRef(req.reviewer),
      });
    }
  }

  function stageName(id: string | null) {
    return stages.find((s) => s.id === id)?.name ?? "—";
  }

  async function uploadFile(file: File) {
    if (!(await run(() => api.postFile(`/api/v1/projects/${projectId}/requirements/${requirementId}/files`, file), "upload", "file"))) return;
    reload();
  }

  /** Attaches a picture file to this record for a Markdown field's Picture button; resolves to the new attachment. */
  async function attachPicture(file: File): Promise<FileAsset> {
    const asset = await api.postFile<FileAsset>(`/api/v1/projects/${projectId}/requirements/${requirementId}/files`, file);
    setFiles((prev) => [...prev, asset]);
    return asset;
  }

  async function removeFile(fileId: string) {
    if (!(await run(() => api.delete(`/api/v1/projects/${projectId}/requirements/${requirementId}/files/${fileId}`), "remove", "file"))) return;
    reload();
  }

  /** Links organisation shared resources onto this requirement via
   * `POST .../files/link`, one request per file id (the endpoint takes one). */
  async function linkOrgResources(fileIds: string[]) {
    for (const fileId of fileIds) {
      await api.post(`/api/v1/projects/${projectId}/requirements/${requirementId}/files/link`, { file_id: fileId });
    }
    await reload();
    showToast(strings.resourcePicker.attachedToast(fileIds.length));
  }

  async function linkExistingAction() {
    if (!existingActionToLink) return;
    setActionError(null);
    try {
      if (requirement?.is_locked) {
        if (!addActionReason.trim()) return;
        await api.post(`/api/v1/projects/${projectId}/change-requests`, {
          kind: "add_action", requirement_id: requirementId,
          proposed_action_link_id: existingActionToLink, reason: addActionReason,
        });
        showToast(strings.changeRequests.created);
      } else {
        await api.post(`/api/v1/projects/${projectId}/requirements/${requirementId}/actions`, {
          action_id: existingActionToLink,
        });
        showToast(strings.requirements.linkExistingAction);
      }
      setExistingActionToLink("");
      setAddActionReason("");
      setLinkExistingActionPopoverOpen(false);
      reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : strings.common.error);
    }
  }

  async function createAndLinkAction() {
    if (!newActionTitle.trim() || !newActionTypeId) return;
    setActionError(null);
    try {
      if (requirement?.is_locked) {
        if (!addActionReason.trim()) return;
        await api.post(`/api/v1/projects/${projectId}/change-requests`, {
          kind: "add_action", requirement_id: requirementId,
          proposed_action_title: newActionTitle, proposed_action_description: newActionDescription,
          proposed_action_type_id: newActionTypeId, proposed_action_assignee: newActionAssignee,
          proposed_action_due_date: newActionDueDate || null, reason: addActionReason,
        });
        showToast(strings.changeRequests.created);
      } else {
        await api.post(`/api/v1/projects/${projectId}/requirements/${requirementId}/actions/create-and-link`, {
          title: newActionTitle,
          description: newActionDescription,
          action_type_id: newActionTypeId,
          assignee: newActionAssignee,
          due_date: newActionDueDate || null,
        });
      }
      setNewActionTitle("");
      setNewActionDescription("");
      setNewActionTypeId("");
      setNewActionAssignee(null);
      setNewActionDueDate("");
      setAddActionReason("");
      setShowCreateAction(false);
      reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : strings.common.error);
    }
  }

  /** Unlinking an action is gated in every project, unlike `removeLink`,
   * which gates only when `linksLockedForCR`. */
  // Confirms the carried-over link between this requirement and an action, so traceability counts it.
  async function confirmActionLink(action: LinkedRequirementAction) {
    if (!projectId || !requirementId) return;
    if (!(await run(() => artefactLinksApi.confirm(projectId, "requirement", requirementId, action.link_id), { failure: strings.artefactLinks.confirmFailed }))) return;
    showToast(strings.artefactLinks.confirmed);
    reload();
  }

  async function unlinkAction(actionId: string, reason?: string) {
    if (requirement?.is_locked) {
      await api.post(`/api/v1/projects/${projectId}/change-requests`, {
        kind: "remove_action", requirement_id: requirementId,
        proposed_action_link_id: actionId, reason: reason ?? "",
      });
      showToast(strings.changeRequests.created);
    } else {
      await api.delete(`/api/v1/projects/${projectId}/requirements/${requirementId}/actions/${actionId}`);
    }
    reload();
  }

  // The initial load reports a missing or inaccessible record instead of leaving the spinner up.
  async function loadRecord() {
    try {
      await reload();
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, `This ${strings.requirements.recordLabel.toLowerCase()} could not be found, or you do not have access to it.`));
    }
  }

  useLoadOnChange(loadRecord, [projectId, requirementId]);

  useEffect(() => {
    if (!projectId) return;
    (async () => {
      let proj: Project;
      try {
        proj = await api.get<Project>(`/api/v1/projects/${projectId}`);
      } catch {
        return;
      }
      setOrganizationId(proj.organization_id);
      setProject(proj);
      try {
        const users = await api.get<OrgUser[]>(`/api/v1/orgs/${proj.organization_id}/users`);
        setOrgUsers(users);
        // Readable by any org member, so it shares the try/catch with the
        // org-member-only calls above.
        const org = await api.get<Organization>(`/api/v1/orgs/${proj.organization_id}`);
        setOrgForceLinksLocked(org.force_require_change_request_for_approved_links);
      } catch {
        // Org member directory unreachable (no org role): the owner and
        // reviewer pickers search the server and stay usable;
        // `orgForceLinksLocked` keeps its default (false).
      }
    })();
  }, [projectId]);

  // Mirrors `services.requirements.requires_change_request_for_links`: the
  // project's own opt-in wins when set; otherwise the org's force applies
  // unless the project is exempt.
  const requiresCRForLinks = !!(
    project?.require_change_request_for_approved_links ||
    (orgForceLinksLocked && !project?.exempt_from_org_link_lock)
  );
  const linksLockedForCR = !!requirement?.is_locked && requiresCRForLinks;

  /** When `linksLockedForCR`, the Links panel proposes `add_link`/`remove_link`
   * change requests instead of calling the link endpoints; `undefined`
   * otherwise. An `add_link` request carries the one link the dialog chose;
   * the panel requires a reason. */
  const linksChangeRequest: LinksChangeRequestMode | undefined = linksLockedForCR
    ? {
        onPropose: async (link, reason) => {
          await api.post(`/api/v1/projects/${projectId}/change-requests`, {
            kind: "add_link", requirement_id: requirementId, proposed_links: [link], reason,
          });
          showToast(strings.changeRequests.created);
        },
        onProposeRemove: async (linkId, reason) => {
          await api.post(`/api/v1/projects/${projectId}/change-requests`, {
            kind: "remove_link", requirement_id: requirementId, proposed_link_id: linkId, reason,
          });
          showToast(strings.changeRequests.created);
        },
      }
    : undefined;

  async function save() {
    if (!requirement) return;
    setSaveError(null);
    try {
      await api.put(`/api/v1/projects/${projectId}/requirements/${requirementId}`, {
        name: form.name,
        reasoning: form.reasoning,
        clarification: form.clarification,
        description: form.description,
        component_id: requirement.component_id,
        category_id: requirement.category_id,
        owner: form.owner,
        target_stage_id: form.targetStageId,
        level: form.level,
        // Sent only when changed: an unrelated edit leaves the type as it is (it may no longer be on the list).
        ...(form.typeId !== requirementTypeSelection(requirementTypes, requirement) ? { type_id: form.typeId || null } : {}),
        custom_fields: customFieldValues,
        change_note: form.changeNote,
        review_date: form.reviewDate || null,
        review_lead_days: form.reviewLeadDays ? Number(form.reviewLeadDays) : null,
        reviewer: form.reviewer,
      });
      formDirtyRef.current = false;
      showToast(strings.mutation.success("{requirement}", strings.mutation.past.save));
      reload();
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : strings.common.error);
    }
  }

  async function archive() {
    try {
      await api.delete(`/api/v1/projects/${projectId}/requirements/${requirementId}`);
      showToast(strings.requirements.archived);
      navigate(`/projects/${projectId}/requirements`);
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  // Restore fires at once without a `ConfirmDialog` (as ProjectAdminPage's
  // unarchive does) because it is reversible.
  async function restore() {
    try {
      await api.post(`/api/v1/projects/${projectId}/requirements/${requirementId}/unarchive`);
      showToast(strings.requirements.restored);
      reload();
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  async function approveRequirement(comment: string) {
    setApproving(false);
    try {
      await api.post(`/api/v1/projects/${projectId}/requirements/${requirementId}/approve`, { comment: comment || null });
      showToast(strings.requirements.approved);
      reload();
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  async function markCompleted() {
    try {
      await api.post(`/api/v1/projects/${projectId}/requirements/${requirementId}/complete`);
      showToast(strings.requirements.completed);
      reload();
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  async function unmarkCompleted() {
    try {
      await api.post(`/api/v1/projects/${projectId}/requirements/${requirementId}/uncomplete`);
      showToast(strings.requirements.completionReverted);
      reload();
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  async function submitReview() {
    setReviewError(null);
    try {
      await api.post(`/api/v1/projects/${projectId}/requirements/${requirementId}/reviews`, {
        outcome: reviewOutcome,
        comment: reviewComment || null,
      });
      setReviewComment("");
      showToast(strings.mutation.success("review", strings.mutation.past.submit));
      reload();
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : strings.common.error);
    }
  }

  async function toggleSubscription() {
    if (!requirement) return;
    if (!(await run(() => (requirement.is_subscribed ? api.delete(`/api/v1/projects/${projectId}/requirements/${requirementId}/subscription`) : api.put(`/api/v1/projects/${projectId}/requirements/${requirementId}/subscription`)), { failure: "Could not update the subscription." }))) return;
    reload();
  }

  async function postComment(body: string): Promise<Comment> {
    const comment = await api.post<Comment>(`/api/v1/projects/${projectId}/requirements/${requirementId}/comments`, { body });
    reload();
    return comment;
  }

  async function editComment(commentId: string, body: string) {
    await api.patch(`/api/v1/projects/${projectId}/requirements/${requirementId}/comments/${commentId}`, { body });
    reload();
  }

  async function deleteComment(commentId: string) {
    if (!(await run(() => api.delete(`/api/v1/projects/${projectId}/requirements/${requirementId}/comments/${commentId}`), "delete", "comment"))) return;
    reload();
  }

  async function removeCommentAttachment(commentId: string, fileId: string) {
    if (!(await run(() => api.delete(`/api/v1/projects/${projectId}/requirements/${requirementId}/comments/${commentId}/files/${fileId}`), "remove", "comment attachment"))) return;
    reload();
  }

  async function toggleReaction(commentId: string, reacted: boolean) {
    if (!(await run(() => (reacted ? api.delete(`/api/v1/projects/${projectId}/requirements/${requirementId}/comments/${commentId}/reaction`) : api.put(`/api/v1/projects/${projectId}/requirements/${requirementId}/comments/${commentId}/reaction`)), { failure: "Could not update the reaction." }))) return;
    reload();
  }

  async function uploadCommentAttachment(commentId: string, file: File) {
    await api.postFile(`/api/v1/projects/${projectId}/requirements/${requirementId}/comments/${commentId}/files`, file);
    reload();
  }

  const archiveAction = useConfirmedAction(
    requirement && {
      label: requirement.is_archived ? strings.requirements.restore : strings.requirements.archive,
      danger: !requirement.is_archived,
      hidden: !canArchive,
      immediate: requirement.is_archived,
      title: strings.requirements.archiveTitle,
      message: strings.requirements.archiveConfirm,
      confirmLabel: strings.requirements.archive,
      onConfirm: requirement.is_archived ? restore : archive,
    },
  );

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (!requirement) return <Spinner />;

  // The next forward move: approval from draft or reviewed (a project manager, through the approval dialog), then
  // completion of an approved requirement. Reverting completion is a row of the actions menu.
  let nextPromotion: LifecyclePromote | undefined;
  if (requirement.requires_approval) {
    nextPromotion = approval.offered(canApprove)
      ? approval.approve("approved", () => setApproving(true))
      : { to: "approved", blockedReason: strings.lifecycle.notPermitted(REQUIREMENT_STATUS_LABEL.approved) };
  } else if (requirement.status === "approved" && !requirement.is_completed) {
    nextPromotion = canArchive
      ? { to: "completed", onPromote: markCompleted }
      : { to: "completed", blockedReason: strings.lifecycle.notPermitted(strings.requirements.completedBadge) };
  }

  return (
    <DetailLayout
      record={projectId && requirementId ? { projectId, artefactType: "requirement", artefactId: requirementId } : undefined}
      pictures={{ files, upload: requirement.is_locked ? undefined : attachPicture }}
      activity={projectId && requirementId ? <RecordActivity projectId={projectId} artefactType="requirement" artefactId={requirementId} refreshToken={linksRefreshToken} /> : undefined}
      extraTabs={watchingTab ? [watchingTab] : []}
      contained={false}
      aside={
        projectId && requirementId ? (
          <>
            <ArtefactLinksPanel
              projectId={projectId}
              artefactType="requirement"
              artefactId={requirementId}
              refreshToken={linksRefreshToken}
              changeRequest={linksChangeRequest}
              hideStructuralLinks
            />
            {contributedLinkSections.map(({ key, node }) => (
              <div key={key}>{node}</div>
            ))}
          </>
        ) : null
      }
    >
      <RecordHeader
        recordLabel={strings.requirements.recordLabel}
        back={projectId ? { to: `/projects/${projectId}/requirements`, label: strings.requirements.title } : undefined}
        title={requirement.name}
        code={requirement.unique_code}
        approval={approval.status}
        tags={projectId && requirementId ? <RecordTags projectId={projectId} artefactType="requirement" artefactId={requirementId} /> : undefined}
        badges={
          <>
            {requirement.is_archived && <Badge>{strings.requirements.archivedBadge}</Badge>}
            {requirement.is_subscribed && <Badge tone="info">{strings.requirements.subscribed}</Badge>}
          </>
        }
        actions={[
          {
            label: requirement.is_subscribed ? strings.requirements.unsubscribe : strings.requirements.subscribe,
            icon: requirement.is_subscribed ? <BellOff /> : <Bell />,
            onSelect: toggleSubscription,
          },
          // Only offered once the {requirement} is actually locked — a change request against a
          // still-draft/reviewed one is rejected server-side; an unlocked {requirement} is edited directly.
          requirement.is_locked && {
            label: strings.requirements.makeChangeRequest,
            icon: <GitPullRequest />,
            onSelect: () => navigate(`/projects/${projectId}/change-requests?requirement=${requirementId}`),
          },
          canArchive && requirement.is_completed && { label: strings.requirements.unmarkCompleted, onSelect: unmarkCompleted },
          archiveAction.item,
        ]}
        lifecycle={{
          steps: lifecycleSteps(requirement.status === "reviewed" ? ["draft", "reviewed", "approved", "completed"] : ["draft", "approved", "completed"], { ...REQUIREMENT_STATUS_LABEL, completed: strings.requirements.completedBadge }, {
            descriptions: strings.requirements.stateDescription,
            locked: { approved: strings.requirements.lockedReason, completed: strings.requirements.lockedReason },
          }),
          current: requirement.is_completed ? "completed" : requirement.status === "archived" ? "archived" : requirement.status,
          offPath: { key: "archived", label: REQUIREMENT_STATUS_LABEL.archived, description: strings.requirements.stateDescription.archived },
          promote: nextPromotion,
        }}
      />
      {archiveAction.dialog}
      {approving && (
        <CommentConfirmDialog
          title={strings.requirements.approveDialogTitle}
          intro={strings.requirements.approveDialogIntro}
          confirmLabel={strings.requirements.approve}
          commentLabel={strings.requirements.approveCommentLabel}
          onConfirm={approveRequirement}
          onCancel={() => setApproving(false)}
        />
      )}

      {projectId && (
        <RequirementPlaces
          projectId={projectId} requirement={requirement} canPlace={canEdit} canEdit={canEdit}
          onChanged={(updated) => {
            if (updated) setRequirement(updated);
            void reload();
          }}
        />
      )}

      {requirement.is_locked || !canEdit ? (
        <DetailCard>
          <div>
            <div className="text-muted">{strings.requirements.reasoning}</div>
            <MarkdownView math text={requirement.reasoning} />
          </div>
          {requirement.clarification && (
            <div>
              <div className="text-muted">{strings.requirements.clarification}</div>
              <MarkdownView math text={requirement.clarification} />
            </div>
          )}
          {requirement.description && (
            <div>
              <div className="text-muted">{strings.requirements.description}</div>
              <MarkdownView math text={requirement.description} />
            </div>
          )}
          <div className="row">
            <Badge tone={REQUIREMENT_STATUS_TONE[requirement.status]}>
              {strings.requirements.status}: {REQUIREMENT_STATUS_LABEL[requirement.status]}
            </Badge>
            {/* C-G-11: completion is a marker independent of lifecycle status,
                so it has its own badge. */}
            {requirement.is_completed && <Badge>{strings.requirements.completedBadge}</Badge>}
            <Badge>Target: {stageName(requirement.target_stage_id)}</Badge>
            <Badge>Level: {REQUIREMENT_LEVEL_LABEL[requirement.level]}</Badge>
            {requirement.type_name && <Badge>{strings.requirements.type}: {requirement.type_name}</Badge>}
            {requirement.review_date && <Badge>{strings.requirements.reviewDate}: {requirement.review_date}</Badge>}
            <Badge>
              {strings.requirements.owner}: <PrincipalBadge principal={requirement.owner} />
            </Badge>
          </div>
          <CustomFieldsForm definitions={customFieldDefs} values={customFieldValues} disabled onChange={() => {}} />
        </DetailCard>
      ) : (
        <DetailCard>
          <FormGrid minColumn="18rem">
            <RequirementFields
              values={form}
              onChange={(next) => updateForm((f) => ({ ...f, ...next }))}
              stages={stages}
              requirementTypes={requirementTypes}
              currentType={{ id: requirement.type_id, name: requirement.type_name }}
              orgUsers={orgUsers}
              organizationId={organizationId ?? undefined}
              projectId={projectId}
              saved={{ owner: requirement.owner, reviewer: requirement.reviewer }}
              ownerRequired
            />
            <FormGridFull>
              <CustomFieldsForm
                definitions={customFieldDefs}
                values={customFieldValues}
                onChange={(fieldId, value) => {
                  formDirtyRef.current = true;
                  setCustomFieldValues((v) => ({ ...v, [fieldId]: value }));
                }}
              />
            </FormGridFull>
            <FormGridFull>
              <TextField helpNotNeeded
                label={strings.requirements.changeNote}
                placeholder={strings.requirements.changeNote}
                value={form.changeNote}
                onChange={(next) => updateForm((f) => ({ ...f, changeNote: next }))}
              />
            </FormGridFull>
          </FormGrid>
          {saveError && <div style={{ color: "var(--color-danger)" }}>{saveError}</div>}
          <button className="btn btn-primary" onClick={save} disabled={!form.owner} style={{ alignSelf: "flex-start" }}>
            {strings.requirements.save}
          </button>
        </DetailCard>
      )}

      {requirement.review_date && (
        <DetailCard heading={strings.requirements.reviewSection}>
          <div className="row">
            <Badge>{strings.requirements.reviewDate}: {requirement.review_date}</Badge>
            <Badge>
              {strings.requirements.reviewer}: <PrincipalBadge principal={requirement.reviewer} placeholder={strings.reviews.unassigned} />
            </Badge>
          </div>
          <LabeledSelect helpNotNeeded
            label={strings.requirements.recordReviewOutcome}
            value={reviewOutcome}
            onChange={(next) => setReviewOutcome(next as RequirementReviewOutcome)}
            options={[{ value: "met", label: strings.requirements.reviewOutcomeMet }, { value: "failed", label: strings.requirements.reviewOutcomeFailed }]}
            placeholder={null}
          />
          {reviewOutcome === "failed" && (
            <TextAreaField markdown="simple" helpNotNeeded
              label={strings.requirements.reviewComment}
              value={reviewComment}
              onChange={setReviewComment}
              rows={2}
            />
          )}
          {reviewError && <div style={{ color: "var(--color-danger)" }}>{reviewError}</div>}
          <button className="btn btn-primary" onClick={submitReview} style={{ alignSelf: "flex-start" }}>
            {strings.requirements.submitReview}
          </button>
        </DetailCard>
      )}

      {/* The requirement's own version ledger stays in the body (a wide table never goes in the
          aside); what happened to it, links included, is the aside's Activity tab. */}
      <DetailCard heading={strings.requirements.versions} rank="supporting">
        <div style={{ overflowX: "auto" }}>
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>{strings.requirements.status}</th>
                <th>{strings.requirements.changeNote}</th>
                <th>{strings.requirements.changedBy}</th>
                <th>{strings.requirements.when}</th>
              </tr>
            </thead>
            <tbody>
              {history.map((h) => (
                <tr key={h.version_number}>
                  <td>{h.version_number}</td>
                  <td>{REQUIREMENT_STATUS_LABEL[h.status]}</td>
                  <td>{h.change_note}</td>
                  <td>{userDisplayName(h.created_by)}</td>
                  <td>{new Date(h.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </DetailCard>

      <DetailCard heading={strings.requirements.attachments} rank="supporting" action={
        <>
            {!requirement.is_locked && organizationId && (
              <button className="btn" onClick={() => setShowResourcePicker(true)}>
                <FolderOpen /> {strings.resourcePicker.linkFromSharedResources}
              </button>
            )}
        </>
      }>
        <FileAttachmentList
          files={files}
          onUpload={uploadFile}
          onRemove={removeFile}
          disabled={requirement.is_locked}
          emptyHint={strings.requirements.attachmentsLockedNotice}
        />
      </DetailCard>
      {showResourcePicker && organizationId && (
        <ResourcePickerModal
          title={strings.resourcePicker.linkFromSharedResources}
          sources={[
            {
              id: "org-resources",
              label: strings.resourcePicker.orgResourcesSource(orgLabelCap),
              loadFiles: () => api.get<FileAsset[]>(`/api/v1/orgs/${organizationId}/resources`),
            },
          ]}
          onClose={() => setShowResourcePicker(false)}
          onAttach={linkOrgResources}
        />
      )}

      <DetailCard heading={strings.requirements.actionsSection} action={
        <>
            <div className="row">
              <button
                ref={linkExistingActionTriggerRef}
                className="btn"
                onClick={() => {
                  setActionError(null);
                  setLinkExistingActionPopoverOpen((o) => !o);
                }}
              >
                <Plus /> {strings.requirements.linkExistingAction}
              </button>
              <button
                className="btn btn-primary"
                onClick={() => {
                  setActionError(null);
                  setShowCreateAction(true);
                }}
              >
                <Plus /> {strings.requirements.createAndLinkAction}
              </button>
            </div>
            {linkExistingActionPopoverOpen && (
              <Popover
                anchorRef={linkExistingActionTriggerRef}
                title={strings.requirements.linkExistingAction}
                onClose={() => setLinkExistingActionPopoverOpen(false)}
              >
                <LabeledSelect helpNotNeeded
                  label={strings.requirements.linkExistingAction}
                  value={existingActionToLink}
                  onChange={setExistingActionToLink}
                  options={projectActions
                    .filter((a) => !linkedActions.some((la) => la.id === a.id))
                    .map((a) => ({ value: a.id, label: `${recordCode.code(a.unique_code)} — ${a.title}` }))}
                  placeholder={strings.requirements.selectAnActionToLink}
                />
                {requirement.is_locked && (
                  <TextAreaField markdown="simple" helpNotNeeded
                    label={strings.changeRequests.reason}
                    value={addActionReason}
                    onChange={setAddActionReason}
                    rows={2}
                  />
                )}
                {actionError && <div style={{ color: "var(--color-danger)" }}>{actionError}</div>}
                <FormActions
                  onCancel={() => setLinkExistingActionPopoverOpen(false)}
                  onSave={linkExistingAction}
                  saveLabel={strings.requirements.linkExistingAction}
                  saveDisabled={!existingActionToLink || (requirement.is_locked && !addActionReason.trim())}
                />
              </Popover>
            )}
        </>
      }>
        {linkedActions.length === 0 && (
          <p className="text-muted" style={{ margin: 0 }}>{strings.requirements.noLinkedActions}</p>
        )}
        {linkedActions.map((a) => (
          <div
            key={a.id}
            className="row entity-accent-card"
            style={{
              justifyContent: "space-between",
              paddingLeft: "var(--space-3)",
              ["--entity-accent-color" as string]: ENTITY_ACCENT_COLOR.action,
            }}
          >
            <span>
              <Link to={`/projects/${projectId}/actions/${a.id}`}><RecordCode code={a.unique_code} /> — {a.title}</Link>{" "}
              <Badge tone={REQUIREMENT_ACTION_OUTCOME_TONE[a.outcome_status]}>
                {REQUIREMENT_ACTION_OUTCOME_LABEL[a.outcome_status]}
              </Badge>
              {a.link_note && <span className="text-muted"> {a.link_note}</span>}
            </span>
            {a.link_note ? (
              <ActionMenu
                triggerLabel={strings.requirements.linkedActionMenuLabel(a.title)}
                items={[
                  { label: strings.artefactLinks.confirmAction, icon: <Check aria-hidden="true" />, onSelect: () => void confirmActionLink(a) },
                  {
                    label: strings.requirements.unlinkAction, icon: <Trash2 aria-hidden="true" />, danger: true,
                    onSelect: () => {
                      setUnlinkActionReason("");
                      setActionToUnlink(a);
                    },
                  },
                ]}
              />
            ) : (
              <button
                className="btn btn-danger"
                title={strings.requirements.unlinkAction}
                aria-label={strings.requirements.unlinkAction}
                onClick={() => {
                  setUnlinkActionReason("");
                  setActionToUnlink(a);
                }}
              >
                <Trash2 />
              </button>
            )}
          </div>
        ))}
        {actionToUnlink && (
          <ConfirmDialog
            title={requirement.is_locked ? strings.requirements.unlinkActionViaChangeRequestTitle : strings.requirements.unlinkActionTitle}
            message={
              requirement.is_locked ? (
                <span className="stack" style={{ gap: "var(--space-3)" }}>
                  <span>{strings.requirements.unlinkActionViaChangeRequestConfirm}</span>
                  <TextAreaField markdown="simple" helpNotNeeded
                    label={strings.changeRequests.reason}
                    value={unlinkActionReason}
                    onChange={setUnlinkActionReason}
                    rows={2}
                  />
                </span>
              ) : (
                strings.requirements.unlinkActionConfirm
              )
            }
            confirmLabel={strings.requirements.unlinkAction}
            confirmDisabled={requirement.is_locked && !unlinkActionReason.trim()}
            onConfirm={async () => {
              const id = actionToUnlink.id;
              const reason = unlinkActionReason;
              setActionToUnlink(null);
              await unlinkAction(id, reason);
            }}
            onCancel={() => setActionToUnlink(null)}
          />
        )}
        {showCreateAction && (
          <Modal title={strings.requirements.createAndLinkAction} onClose={() => setShowCreateAction(false)} size="lg">
            <ActionFields
              values={{
                title: newActionTitle, description: newActionDescription, actionTypeId: newActionTypeId,
                assignee: newActionAssignee, dueDate: newActionDueDate,
              }}
              onChange={(v) => {
                setNewActionTitle(v.title);
                setNewActionDescription(v.description);
                setNewActionTypeId(v.actionTypeId);
                setNewActionAssignee(v.assignee);
                setNewActionDueDate(v.dueDate);
              }}
              actionTypes={projectActionTypes}
              typePlaceholder={strings.actions.actionType}
              orgUsers={orgUsers}
              organizationId={organizationId ?? undefined}
              projectId={projectId}
            />
            {requirement.is_locked && (
              <TextAreaField markdown="simple" helpNotNeeded
                label={strings.changeRequests.reason}
                value={addActionReason}
                onChange={setAddActionReason}
                rows={2}
              />
            )}
            {actionError && <div style={{ color: "var(--color-danger)" }}>{actionError}</div>}
            <button
              className="btn btn-primary" style={{ alignSelf: "flex-start" }}
              onClick={createAndLinkAction}
              disabled={!newActionTitle.trim() || !newActionTypeId || (requirement.is_locked && !addActionReason.trim())}
            >
              {strings.common.create}
            </button>
          </Modal>
        )}
      </DetailCard>

      <ArtefactCommentsSection
        comments={comments}
        onPost={postComment}
        onToggleReaction={toggleReaction}
        onUploadAttachment={uploadCommentAttachment}
        onRemoveAttachment={removeCommentAttachment}
        onEdit={editComment}
        onDelete={deleteComment}
        currentUserId={user?.id}
      />
    </DetailLayout>
  );
}
