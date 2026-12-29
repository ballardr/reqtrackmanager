/**
 * Module: compliance/help
 *
 * The `(?)` field help for this module's own fields (docs/ux-style-guide.md, "Pattern: field help").
 * It lives in the module, not in the core string table, so a module's copy never needs a core edit.
 * One or two sentences per field: what it is, what it affects, a typical value.
 */

/** Help text for the Compliance module's form fields, passed as `help` to the shared field components. */
export const COMPLIANCE_HELP = {
  complianceRequirementReference: "The identifier the standard itself uses for this requirement, such as a clause number (for example A.5.1).",
  complianceStandardReference: "The standard's published identifier, for example ISO/IEC 27001.",
  complianceMandatory: "Marks the action as required rather than optional for meeting the requirement.",
  complianceEffectiveDate: "The date this version of the standard comes into force.",
  complianceCloneFrom: "Copies the requirements of an existing version into the new one, so only the differences need editing.",
  complianceStatus: "Where the project stands against this requirement. A justification is required when you change it.",
  complianceStandardState: "The overall state of the standard in this project. In progress has at least one requirement assessed; Not assessed has none. Not applicable means that no requirement applies.",
  complianceApplicability: "Whether this requirement applies to the project at all. Marking it not applicable needs a reason.",
  complianceMappingRelationship: "How this requirement relates to the target one, for example whether the two are equivalent or only partly overlap.",
  complianceReviewRecurrence: "Repeat interval in days. Leave it blank if the review does not recur.",
  targetDateFilter: "Overdue is a target date before today. A standard that is already compliant, or does not apply, is neither overdue nor due.",
  targetComplianceDate: "The date by which the project aims to meet the standard.",
  issuingOrganisation: "The body that issued the evidence, such as a certification authority or auditor.",
  evidenceExpiry: "The date the evidence stops being valid, after which it needs renewing.",
  evidenceNewExpiry: "The date the renewed evidence is valid until.",
  migrationTargetVersion: "A newer published version of the standard. The assignment moves to it; the current assignment is archived and keeps its history.",
  migrationCarryForward: "Carries this requirement's assessment forward to the new version. Offered only where the mapping between the two versions states they are equivalent.",
  reviewFrequency: "How often the review takes place and what it covers, for example a quarterly access review.",
  reviewOwner: "The person or group responsible for carrying out the review.",
  standardIssuer: "The body that publishes the standard, such as ISO or NIST.",
  standardOwner: "The person or group responsible for keeping the standard up to date in the organisation.",
  standardInitialVersion: "The name of the first version, for example 2022 or v1.0. Later versions are added from the standard's page.",
  defaultManagersGroup: "Every standard needs at least one Standards Manager. Every member of this group counts as one for any standard with no manager of its own, for example where an identity provider manages the roles.",
  mappingTypes: "The relationships offered when a compliance requirement is mapped to one of another standard or version.\nImplies equivalence: assessments may be carried forward to a requirement linked by the type when a project moves to a newer version.",
  applicabilityDefault: "On: the standard applies to every project of the organisation, except the ones excluded below.\nOff: each project adds the standard itself on its Compliance page.",
} as const;
