"""
Module: models

Imports every ORM model so that `Base.metadata` is fully populated for
Alembic autogeneration and for `Base.metadata.create_all()` in tests.
"""

from app.models.action_type import ActionTypeDefinition
from app.models.announcement import Announcement
from app.models.audit import AuditEvent, LoginEvent
from app.models.change_request import (
    ChangeRequest,
    ChangeRequestProposedLink,
    ChangeRequestTask,
    ChangeRequestVersion,
    ChangeRequestVote,
)
from app.models.code_prefix import OrganizationCodePrefix, ProjectCodePrefix
from app.models.configuration_application import ConfigurationApplication
from app.models.credential_reset import CredentialResetToken
from app.models.custom_field import CustomFieldDefinition
from app.models.custom_role import (
    CustomRoleDefinition,
    CustomRolePermission,
    GroupCustomRoleGrant,
    ProjectGroupCustomRoleGrant,
    UserCustomRoleGrant,
)
from app.models.definition_suppression import ProjectDefinitionSuppression
from app.models.engagement import Subscription
from app.models.external_reference import (
    ExternalReference,
    ExternalSystemDefinition,
    ProjectExternalSystem,
)
from app.models.file import FileAsset, RequirementActionFile, RequirementFile
from app.models.generated_report import GeneratedReport
from app.models.group_manager import GroupManager
from app.models.handle import OrganizationHandle
from app.models.heavy_work import HeavyOperation, HeavyWorkRefusal
from app.models.lifecycle import (
    OrganizationLifecycleExemption,
    OrganizationLifecycleRequirement,
    ProjectLifecycleSetting,
)
from app.models.managed_grant import ManagedGrant, ManagedProjectGroup
from app.models.module import OrganizationModuleEnablement, OrganizationModuleEntitlement, ServerModuleDefault
from app.models.module_role import (
    GroupModuleRole,
    ModuleRoleDefinitionRow,
    OrganizationModuleRoleLink,
    ProjectGroupModuleRole,
    ProjectModuleRoleLink,
    UserModuleRole,
)
from app.models.notification import Notification, NotificationPreference
from app.models.org_dashboard import OrganizationDashboard, OrganizationDashboardViewer
from app.models.organization import (
    Organization,
    OrgGroup,
    OrgGroupMember,
    PendingInvite,
    ServerSettings,
    UserOrgRole,
)
from app.models.pat import PersonalAccessToken
from app.models.placement import ArtefactPlacement
from app.models.policy import PolicyAcknowledgement, PolicyAudience, PolicyDocument, PolicyDocumentVersion
from app.models.project import (
    FavoriteProject,
    OrgGroupProjectRole,
    Project,
    ProjectCategory,
    ProjectComponent,
    ProjectGroup,
    ProjectGroupMember,
    ProjectGroupRole,
    ProjectMemberSource,
    ProjectStage,
    StageReviewResponse,
    UserProjectRole,
)
from app.models.project_definition import ProjectDefinitionWithheld
from app.models.project_status import ProjectStatusDefinition
from app.models.rate_limit import RateLimitBucket
from app.models.record_comment import RecordComment, RecordCommentFile, RecordCommentPin, RecordCommentReaction
from app.models.record_outcome import (
    EndReasonDefinition,
    OrganizationReinstateWindow,
    ProjectEndReason,
    ProjectReinstateWindow,
    RecordOutcome,
)
from app.models.record_policy import OrganizationRecordSensitivityOverride, ServerRecordSensitivityDefault
from app.models.record_review import RecordReview
from app.models.relationship import ArtefactLink
from app.models.report_folder import ReportFolder
from app.models.report_font import ServerReportFont
from app.models.report_layout import ReportLayout, ReportLayoutDraft, ReportLayoutVersion
from app.models.report_pack import ReportPack, ReportPackSetOverride, ReportPackVariableSet, ReportPackVersion
from app.models.report_placement import ReportPlacement
from app.models.report_snippet import SavedReportSnippet
from app.models.requirement import (
    Baseline,
    BaselineItem,
    Requirement,
    RequirementReview,
    RequirementVersion,
)
from app.models.requirement_action import RequirementAction, RequirementActionResult
from app.models.requirement_alias import RequirementAlias
from app.models.requirement_link_type import (
    ArtefactTypeLinkRule,
    ArtefactTypeLinkRuleEntry,
    ProjectLinkTypeVisibility,
    RequirementLinkTypeDefinition,
)
from app.models.requirement_type import ProjectRequirementType, RequirementTypeDefinition
from app.models.scheduled_run import ScheduledRun
from app.models.scoring import (
    ScoringBand,
    ScoringCellRating,
    ScoringCustomAxis,
    ScoringCustomModel,
    ScoringEnabledModel,
    ScoringHiddenCriterion,
    ScoringLevel,
    ScoringLevelThreshold,
    ScoringModelDefault,
)
from app.models.sequence import OrganizationSequenceCounter, ProjectSequenceCounter
from app.models.server_role import UserServerRole
from app.models.service_user import ServiceUserProfile
from app.models.stage_workflow import ComponentStageState, StagePhasePlan, StageWorkflow, StageWorkflowPhase
from app.models.stale_policy import OrganizationStalePolicy, ProjectStalePolicy, RecordStaleReminder
from app.models.tag import ArtefactTag, Tag
from app.models.user import User

__all__ = [
    "ActionTypeDefinition",
    "ExternalReference",
    "ExternalSystemDefinition",
    "OrganizationCodePrefix",
    "OrganizationLifecycleExemption",
    "OrganizationLifecycleRequirement",
    "ProjectLifecycleSetting",
    "ProjectCodePrefix",
    "ProjectDefinitionWithheld",
    "ProjectExternalSystem",
    "ProjectRequirementType",
    "RequirementTypeDefinition",
    "ArtefactPlacement",
    "RecordComment",
    "RecordCommentFile",
    "RecordCommentReaction",
    "RecordCommentPin",
    "RecordReview",
    "OrganizationStalePolicy",
    "ProjectStalePolicy",
    "RecordStaleReminder",
    "ConfigurationApplication",
    "RecordOutcome",
    "OrganizationReinstateWindow",
    "ProjectReinstateWindow",
    "ProjectEndReason",
    "EndReasonDefinition",
    "RequirementActionResult",
    "ArtefactTag",
    "Tag",
    "Announcement",
    "PolicyAcknowledgement",
    "PolicyAudience",
    "PolicyDocument",
    "PolicyDocumentVersion",
    "AuditEvent",
    "RateLimitBucket",
    "ScheduledRun",
    "LoginEvent",
    "ChangeRequest",
    "ChangeRequestTask",
    "ChangeRequestProposedLink",
    "ChangeRequestVersion",
    "ChangeRequestVote",
    "CredentialResetToken",
    "CustomFieldDefinition",
    "CustomRoleDefinition",
    "CustomRolePermission",
    "GroupCustomRoleGrant",
    "ProjectGroupCustomRoleGrant",
    "UserCustomRoleGrant",
    "Subscription",
    "FileAsset",
    "GeneratedReport",
    "HeavyOperation",
    "HeavyWorkRefusal",
    "GroupManager",
    "OrganizationHandle",
    "RequirementAlias",
    "RequirementFile",
    "RequirementActionFile",
    "Notification",
    "NotificationPreference",
    "Organization",
    "OrgGroup",
    "OrgGroupMember",
    "PendingInvite",
    "ReportLayout",
    "ReportLayoutDraft",
    "ReportLayoutVersion",
    "ReportPack",
    "SavedReportSnippet",
    "ReportPackSetOverride",
    "ReportPackVariableSet",
    "ReportPackVersion",
    "ReportFolder",
    "ReportPlacement",
    "ServerSettings",
    "UserOrgRole",
    "PersonalAccessToken",
    "OrganizationRecordSensitivityOverride",
    "ServerRecordSensitivityDefault",
    "FavoriteProject",
    "OrgGroupProjectRole",
    "Project",
    "ProjectCategory",
    "ProjectComponent",
    "ProjectGroup",
    "ProjectGroupMember",
    "ProjectGroupRole",
    "ProjectMemberSource",
    "ProjectStage",
    "ProjectStatusDefinition",
    "ComponentStageState",
    "StagePhasePlan",
    "OrganizationDashboard",
    "OrganizationDashboardViewer",
    "StageWorkflow",
    "StageWorkflowPhase",
    "StageReviewResponse",
    "UserProjectRole",
    "ArtefactLink",
    "Baseline",
    "BaselineItem",
    "Requirement",
    "ArtefactTypeLinkRule",
    "ArtefactTypeLinkRuleEntry",
    "ProjectDefinitionSuppression",
    "ProjectLinkTypeVisibility",
    "RequirementLinkTypeDefinition",
    "RequirementAction",
    "RequirementReview",
    "RequirementVersion",
    "OrganizationSequenceCounter",
    "ProjectSequenceCounter",
    "ScoringBand",
    "ScoringLevelThreshold",
    "ScoringCellRating",
    "ScoringCustomAxis",
    "ScoringCustomModel",
    "ScoringEnabledModel",
    "ScoringHiddenCriterion",
    "ScoringLevel",
    "ScoringModelDefault",
    "UserServerRole",
    "ServiceUserProfile",
    "OrganizationModuleEntitlement",
    "OrganizationModuleEnablement",
    "ServerModuleDefault",
    "ServerReportFont",
    "GroupModuleRole",
    "OrganizationModuleRoleLink",
    "ProjectGroupModuleRole",
    "ProjectModuleRoleLink",
    "ManagedGrant",
    "ManagedProjectGroup",
    "ModuleRoleDefinitionRow",
    "UserModuleRole",
    "User",
]
