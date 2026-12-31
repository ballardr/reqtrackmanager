/**
 * Module: traceability/help
 *
 * The `(?)` field help for the Governance screens' fields (docs/ux-style-guide.md, "Pattern: field help"). It lives in
 * the module, not in the core string table, so a module's copy never needs a core edit. One or two sentences per field:
 * what it is, what it affects, a typical value. A field with several options lists every option on its own line.
 */

/** Help text for the Governance fields, passed as `help` to the shared field components. */
export const GOVERNANCE_HELP = {
  overviewSetting: "Each governance setting of this project. Open one to read or change it.",
  overviewSource: [
    "Where the setting comes from. A part of it can come from several places.",
    "A profile name: a governance profile gives it. Open the name to read the profile.",
    "This project: set in this project's own settings.",
    "Parent project: follows the nearest parent project that sets it.",
    "Organisation default: the organisation's default.",
    "Built-in default: nothing sets it, so the built-in value applies.",
  ].join("\n"),
  overviewLock: "An Enforced profile sets part of this. This project can add to what it sets and cannot remove or relax it; only a person who can change the profile can.",
  overviewChangers: "The people who hold the right that changes the project's own part of the setting: the first ten by name, then a count. When the setting is locked, the people who can change the Enforced profile are listed beneath. Names appear only to people who may see member roles in this project; others see the right that is needed.",
  configurationRequirements: "What a project must have set up: a module (or a part of one) switched on, a type name (such as a requirement type) offered, or a configuration check passing, such as a compliance standard being assigned. Each requirement has a level. A requirement at the Blocking level refuses a stage or manual baseline until it is met.",
  configurationModule: "The module that must be on in the project. Only a module the organisation has on is offered.",
  configurationPart: "A part of the module that must also be on. Leave it empty to require the module as a whole.",
  configurationType: "The record type whose list of types must hold the name, such as Requirement.",
  configurationTypeName: "The name that must be offered. Choose one the organisation has or enter another, which is then added where the requirement applies. Capital letters make no difference.",
  configurationRules: "What the traceability rules cannot be met without. A Blocking rule keeps the modules and types it needs, so they cannot be changed here; change the rule to release them. What a Note or Warning rule names, or one of several alternatives, is recommended only.",
  configurationCheck: "The configuration check that must pass. A check of a module that is off reports that the module is not enabled.",
  configurationSetting: "The project setting whose value the profile requires. A setting marked report only is reported and never changed for a project. Where several profiles require one setting, the stricter value wins, a set takes the union and a mapping takes each entry from the first source.",
  linkReviewRules: "What happens to a link whose other record is withdrawn, rejected, cancelled or archived. Each link of a record is marked for review, and a row says what the mark causes for one record type and link type. A link that no row names is marked and its owner and project managers are told, and nothing is refused.",
  linkReviewRecordType: "The record that holds the link, the one that stays in force. Leave it empty for every record type.",
  linkReviewLinkType: "The relationship of the link, as the record that holds it reads it. Leave it empty for every link type.",
  linkReviewRequired: "A record with a marked link cannot be approved, baselined or moved forward until a person confirms, replaces or removes the link.",
  linkReviewNotValid: "A marked link is not counted by the traceability rules, so a rule that needs the link reports it as missing until it is handled.",
  linkReviewNotify: "Tells the owner of the record and the project managers when one of its links is marked. Turn it off where the mark alone is enough.",
  policyFileProfiles: "The profiles written to the file: each one's mode, the projects it reaches, its exemptions and every kind of policy it holds. A project's file can also carry the project's own policy. The file can hold a person's email address (a review policy's default owner), so keep it where only the people who may read policy can.",
  policyFileInEffect: "Writes every profile whose policy applies to the project, whoever owns it (the organisation, an ancestor project or this project), and the own policy the project follows, so the file states everything in force. An import reads it as the importing project's own profiles.",
  policyFileOwnPolicy: "Adds the project's own approval, review, baseline, rule and matrix policy to the file, beside its profiles.",
  policyFileSource: "A policy file exported from an organisation or from a project. Nothing is written until the changes shown have been read and Import is chosen.",
  policyFileDestination: [
    "Where this profile of the file goes.",
    "Same name: the profile of that name here, or a new one when there is none.",
    "A listed profile: its policy is updated from the file.",
    "A new profile: created under the name given.",
    "Clear the box of a profile to leave it out of this import.",
    "A policy file import never removes anything: a row the file lacks is left as it is, and the projects a profile reaches only grow. A setup file import in Replace mode also removes what the file lacks.",
  ].join("\n"),
  policyFileNewName: "The name of the new profile; it must differ from every profile of the same owner here.",
  policyFileOwnImport: "Applies the project's own policy rows in the file (approval, review, baseline, rules and matrices) to this project. Clear it to import only the profiles.",
  setupFileSections: "The settings written to the file, one box each. A setting that is unavailable to you is listed with its reason and is not written. The file can hold a person's email address (a review policy's default owner, the health check runner), so keep it where only the people who may manage governance can.",
  setupFileSource: "A setup file exported from an organisation or from a project. Nothing is written until the changes shown have been read and Import is chosen.",
  setupFileSection: "Clear the box to leave this section of the file out of the import. A section that is unavailable to you cannot be imported.",
  setupFileMode: [
    "How the file combines with what is set up here.",
    "Merge: adds and updates what the file names, and leaves everything else as it is.",
    "Replace: also removes, from each selected section, what the file lacks, except where the preview shows that it is kept. Asks for confirmation before importing.",
  ].join("\n"),
  definitionControl: [
    "Whether projects may define each kind of policy themselves.",
    "Allowed: a project sets its own, and inherits a parent project's where it has none.",
    "Not allowed: organisation profiles and built-in defaults apply. A project's own are kept, not in effect, and it cannot add or change them; the part stays switched on there.",
    "Takes a parent project's: a project that is not allowed still uses a parent's, where the parent may define them and shares them.",
    "Hiding an organisation default stays possible unless a profile requires it. A project can still opt out of a Default profile.",
  ].join("\n"),
  definitionGeneralRow: [
    "All kinds: applies to every kind of policy without a row of its own.",
    "A row for one kind: replaces the All kinds row for that kind. Add one only for a kind that differs.",
    "Changing the All kinds row needs the right to manage both governance and traceability.",
  ].join("\n"),
  definitionAddKind: "The kind of policy that gets a row of its own. It starts with the values of the All kinds row and keeps its own from then on.",
  definitionExemptions: [
    "Projects the setting does not decide.",
    "The nearest exemption applies: the project's own, then that of a parent which includes nested projects, then the setting.",
    "An exemption keeps its meaning when the setting changes.",
  ].join("\n"),
  definitionExemptionProject: "The project the exemption is for.",
  definitionExemptionEffect: [
    "What the exemption does for the project, whatever the setting says.",
    "Allowed: the project may define the chosen kinds.",
    "Not allowed: it may not.",
  ].join("\n"),
  definitionExemptionKinds: "The kinds of policy the exemption covers. A project cannot be both allowed and not allowed to define one kind.",
  definitionExemptionChildren: "Whether projects nested under this one are covered too, including ones created later.",
  definitionInherit: "Whether a project that may not define the kinds still takes those of a parent project that may define them and shares them. Off unless chosen.",
  profileMode: [
    "How the profile reaches the projects it targets.",
    "Enforced: binds every targeted project and keeps Traceability & Governance and all its parts switched on there; only a named exemption lifts it.",
    "Default: applies to every targeted project unless the project opts out.",
    "Opt-in: applies only to a targeted project that chooses it.",
  ].join("\n"),
  profileTargetKind: [
    "Which projects the profile reaches.",
    "All projects: every project of the organisation.",
    "Selected projects: only the projects listed, each optionally with its nested child projects.",
  ].join("\n"),
  projectProfileTargetKind: [
    "Which projects the profile reaches. A project's profile reaches only that project and the projects nested in it.",
    "This project and its nested projects: the whole subtree, including projects added to it later.",
    "Selected projects: only the projects listed from the subtree, each optionally with its nested child projects.",
  ].join("\n"),
  profileTargetChildren: "Reaches the project's nested child projects as well, so a programme and its sub-projects share one policy.",
  profileExemptionProject: "The project that the Enforced profile no longer binds. Its own choices and the organisation's other profiles still apply.",
  profileExemptionReason: "Why the project is exempt, kept for audit and review. Typically the approval or the risk that was accepted.",
  requiredGroupType: [
    "What the profile requires of every project it applies to.",
    "Existing organisation group: the group holds the roles in each project. Its members are managed by the organisation.",
    "New project group: each project gets a group of this profile's own, whose members its project managers add.",
  ].join("\n"),
  requiredOrgGroup: "The organisation group that gets the roles in every project the profile applies to. It cannot be deleted while a profile requires it.",
  requiredGroupName: "The name of the group each project gets, for example Safety team. Where a project already has a group of this name, the new group takes the profile's name after it.",
  requiredGroupRoles: "The roles every member of the group holds in each project. Add a project role, such as Member, for members to open the project.",
  profileRequiredGroups: "The groups the profile requires this project to hold, with their roles. Their members are managed under Groups; their roles cannot be changed there.",
  profileChoice: "Opt out of a Default profile, or opt in to an Opt-in profile. A project cannot opt out of an Enforced profile.",

  lifecycleRequired: "The optional states that every record of the type must pass through in the projects this profile applies to. A project cannot turn them off.",
  lifecycleSkip: "Forbids moving a record past intermediate steps in the projects this profile applies to.",
  stageWorkflow: "The organisation stage workflow that new stages of the projects this profile applies to start in. Existing stages are not moved.",
  stageWorkflowMode: [
    "How the required workflow binds a project.",
    "Start new stages in it: the project can still use its other workflows.",
    "Start new stages in it and allow only the named workflows: the project can use only the workflows its profiles name.",
  ].join("\n"),

  approvalMode: [
    "How the roles and groups chosen below count.",
    "May also approve: they approve beside whoever may approve this record type already.",
    "Only these may approve: nobody else may, project managers included, unless they are chosen. The creator of a record may still be barred by approval separation.",
  ].join("\n"),
  approvalSubtype: [
    "The type of record the approvers are limited to, such as one workflow type.",
    "A policy for one type decides for records of that type; records of every other type follow the policy for all of them.",
    "Another source never has its restriction relaxed by a policy for one type.",
  ].join("\n"),
  approvalRoles: "Roles whose holders may approve this record type, for example Quality Lead.",
  approvalGroups: "Groups whose members may approve this record type, nested groups included. A project manager who manages a project group's members thereby controls who approves; an organisation group avoids that. Individual people are not named.",
  approvalChangeRequests: "A change request can change an approved requirement. On: approving one also needs one of these approvers. Off: whoever may decide change requests can do so.",

  reviewInterval: "The longest gap, in days, between reviews of a record of this type. A review date set further ahead is brought back to this limit.",
  reviewLead: "How many days before a review is due the reminder is sent.",
  reviewOwner: "The user or group reminded when a record has no reviewer of its own.",

  baselineKinds: [
    "Which baselines the checks run before.",
    "Stage baseline: when a stage enters a locked status.",
    "Manual baseline: when a person takes a baseline.",
  ].join("\n"),
  baselineApprovals: [
    "Whether the checks also run before a record is approved. A failing check refuses the approval.",
    "Off: approvals are not checked.",
    "Manual approvals only: when a person approves one record, including by approving a change request.",
    "Automated approvals only: when a stage is approved automatically at its review deadline.",
    "Manual and automated approvals: both.",
    "A stage approved at its review deadline is also checked whenever Stage baseline is selected.",
  ].join("\n"),
  baselineMoves: [
    "Whether the Required fields check also runs before a record moves forward along its status path, such as submitting or approving it.",
    "On: a forward move is refused while a required field is empty, and the refusal names the field.",
    "Saving a draft, a move backward and a move to a status off the path are never refused.",
  ].join("\n"),
  baselineFieldSubtype: [
    "Limits the field to one type of record, such as one workflow type.",
    "With no limit, the field is required of every record of the type.",
    "Fields required by another source still apply, so a limit never relaxes them.",
  ].join("\n"),
  baselineNotify: "Tells the project managers when a failing check stops the automatic approval of a stage at its review deadline.",
  baselineChecks: "The checks that must pass before a baseline. A failing check refuses the whole baseline and lists every record and check at fault.",
  baselineRequiredFields: "Fields that every record of the type must have filled before a baseline. Used by the Required fields check.",
  baselineFieldType: "The record type whose field is required.",
  baselineFieldKey: "The field the record must have filled. Custom fields appear for the project chosen above.",
  baselineFieldsProject: "The project whose fields are offered. A profile's fields are not checked against a project, because custom fields differ between projects.",

  grantAuthority: [
    "Whether a person must be able to grant a required group's roles themselves before they can add the group, give it more roles or make it reach more projects.",
    "Off: anyone who manages organisation governance can do so.",
    "On: they also need to be able to grant each role in every project it adds: a project's manager or administrator, an organisation administrator or a holder of Grant Roles. A change that reaches projects created later needs the right for the whole organisation, and a custom role always does.",
    "Switching it on withdraws nothing already granted. Only an organisation administrator can change it.",
  ].join("\n"),
  crossProjectCounting: [
    "Which links into parent and child projects traceability status screens count. Baseline and approval checks always count every link.",
    "Projects the person can open: a person sees only the links into projects they have access to, so two people can see different results.",
    "Every parent and child project: everyone sees the same result, and learns that a qualifying link exists in a project they cannot open, never which record it reaches.",
  ].join("\n"),

  healthMode: [
    "How governance health is produced.",
    "On demand: computed for each viewer when they open it; nothing is stored.",
    "Snapshot at an interval: a stored snapshot refreshed at the chosen interval.",
    "Snapshot on change: a stored snapshot recomputed on the first read after the project's records change.",
  ].join("\n"),
  healthInterval: "How often an interval snapshot is refreshed.",
  healthRunner: "The person the baseline checks of a snapshot run as. With none, the checks run only when someone presses Refresh now.",
} as const;

/**
 * @param page The name of the project's status page.
 * @returns Where a person finds the figures a health setting produces.
 */
export function healthResultsHelp(page: string): string {
  return `Results appear on the Governance health tab of the project's ${page} page.`;
}

/** Help text for the traceability exception screens. */
export const EXCEPTION_HELP = {
  rule: "The traceability rule the record is excepted from.",
  record: "The one record the exception covers.",
  cover: [
    "Whether the record is excepted from the rule today.",
    "Covering: approved and in force.",
    "Not approved: requested, rejected, cancelled or withdrawn.",
    "Expired: the expiry date has passed.",
    "Rule no longer applies: the rule was removed, hidden or switched off.",
    "Needs organisation approval: the organisation enforces the rule and the approval was not given at that level.",
  ].join("\n"),
  expiresOn: "The last day the exception covers. Without a date it covers until withdrawn.",
  reviewDate: "When the exception is next to be reviewed. It sends a reminder and does not end the cover.",
  requester: [
    "The user or group asking for the exception.",
    "A requester does not approve it, except an organisation administrator where a separate approver is not required.",
  ].join("\n"),
  approver: "A nominated approver, told of the request. Nomination gives no right to approve.",
  openOnly: "Only exceptions awaiting a decision or approved and not expired.",
  recordType: "The type of the record to except. Only types that a rule judges are listed.",
  recordChoice: "The record to except. Records that do not meet a rule are listed first.",
  ruleChoice: "The rule the record is to be excepted from, with how the record stands against it.",
  title: "Empty for a title naming the rule.",
  reason: "Why the record cannot meet the rule. The approver decides on this.",
  nextReview: "When the exception is next to be reviewed. Empty for no further review.",
};

/** Help text for the traceability rule and matrix editors. */
export const RULE_HELP = {
  preview: "Counts the records in this project the rule would judge, and how many meet it, meet it through carried-over links, are excepted or do not meet it, as the form stands now. Nothing is saved.",
  level: [
    "How firmly the rule is expected to hold.",
    "Note: records that do not meet it are reported.",
    "Warning: they are highlighted.",
    "Blocking: a baseline or approval can be refused, where the baseline policy runs the traceability check. The rule can also refuse a link or a change of status itself.",
    "The modules and sub-types a Blocking rule cannot be met without are switched on, added and kept in every project it applies to. At the other levels they are recommended.",
  ].join("\n"),
  enabled: "A rule that is switched off is kept and not evaluated.",
  sourceType: "The records the rule judges.",
  sourceSubtype: "Limits the rule to one sub-type of the records, such as one requirement type.",
  appliesWhen: "Which of those records the rule judges. With no condition it judges all of them.",
  requires: "The links a record must have to meet the rule.",
  match: ["How the parts of the group combine.", "All of: every part must hold.", "Any of: at least one part must hold."].join("\n"),
  targets: "The record types at the other end of the link, counted together.",
  direction: [
    "Which record authored the link.",
    "From the record: the judged record links to the other.",
    "To the record: the other record links to it, as an action links to the requirement it verifies.",
  ].join("\n"),
  linkTypes: ["Which links count.", "Any link: every link, typed or not.", "Untyped links only: links with no relationship chosen.", "Chosen link types: only the link types listed."].join("\n"),
  chosenLinkTypes: "The relationships that count, each shown as its two phrases.",
  minimum: "The fewest different records that must be linked.",
  maximum: "The most linked records allowed. Empty for no limit.",
  linkProjects: [
    "Where the record at the other end may be. Nothing chosen is no limit.",
    "This project: the same project as the judged record.",
    "Parent project: a project above it.",
    "Child project: a project below it.",
    "Links into other projects count only while cross-project traceability is on.",
  ].join("\n"),
  leafLabel: "A name for this requirement on a record's status, in place of the generated description.",
  linkedOwner: [
    "Who owns the record at the other end of the link. Applies to every record type chosen above.",
    "Any owner: records of the organisation and of a project count.",
    "Organisation: only records the organisation owns count.",
    "Project: only records a project owns count.",
  ].join("\n"),
  linkedApproval: [
    "Whether the record at the other end has passed its approval. Applies to every record type chosen above.",
    "Any state: every record counts.",
    "Approved: only records in a state where they have been approved and are in force count.",
    "Not approved: only records that have not been approved, or are no longer in force, count.",
    "A record type with no approval is counted by neither Approved nor Not approved.",
  ].join("\n"),
  linkedConditions: [
    "Limits which linked records of this type count. One record must meet every condition set.",
    "Within a condition any one of the choices is enough. Nothing chosen is no limit.",
  ].join("\n"),
  enforceAt: [
    "Where a Blocking rule refuses something. It has no effect on a rule below the Blocking level.",
    "Every point the policy enables: a baseline or approval that runs the traceability check judges the rule.",
    "Stage baselines: a stage entering a locked status.",
    "Manual baselines: a baseline taken on request.",
    "Manual approvals: a person approving one record.",
    "Automated approvals: a stage approved at its review deadline.",
    "Choosing only approvals lets a draft link to drafts, and judges the links when the record is approved.",
  ].join("\n"),
  refuseLink: [
    "Whether a link that would take a requirement past its maximum is refused when it is made. It has no effect on a rule below the Blocking level.",
    "On: the link is not created and the message names the rule. A link that adds no record to the count, a rule met through another part, and a record an approved exception covers are not refused.",
    "Off: the link is created and the rule reports the record as unmet at baselines and approvals.",
  ].join("\n"),
  refuseMove: [
    "Whether a record that does not meet the rule can move forward along its status path. It has no effect on a rule below the Blocking level, and needs no baseline policy.",
    "On: the change is refused and the message names what is missing. A move back, a withdrawal, an archive and a record an approved exception covers are not refused.",
    "Off: the change is made and the rule reports the record as unmet at baselines and approvals.",
  ].join("\n"),
  moveStates: "The statuses the rule is checked before. Every forward change: each step forward is checked. A step that skips a chosen status is checked as well.",
  conditionField: "The property of the record the condition tests.",
  conditionValues: "The accepted values. Where the property has a fixed set, choose from it; otherwise separate the values with commas.",
  negate: "The condition holds when the comparison does not.",
};

/** Help text for the traceability matrix screens. */
export const MATRIX_HELP = {
  rowType: "The records of the first column.",
  rowSubtype: "Limits the first column to one sub-type.",
  rowCondition: "Limits the first column to the records matching these conditions.",
  columnLabel: "The column's heading. Empty for a generated one.",
  columnDirection: [
    "Which links reach the column's records.",
    "From the record: links authored by the record of the column before.",
    "To the record: links authored by the record reached.",
    "Either direction: both.",
  ].join("\n"),
  layout: ["How the matrix is drawn.", "Chain table: one row for each path through the columns.", "Grid: first-column records against second-column records, for a matrix with two columns."].join("\n"),
  gapsOnly: "Only the rows with a record that is missing a link.",
};
