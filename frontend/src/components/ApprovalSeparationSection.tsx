/**
 * Module: components/ApprovalSeparationSection
 *
 * The Approval section of the project Lifecycles group: for each record type with an approval step, whether the person
 * who created a record may approve it.
 *
 * Responsibilities:
 * - Read the project's rules (`ApprovalSeparationApi`) and hold changed choices until the group's Save (`useRuleDrafts`);
 *   `api` is injectable for stories.
 * - Offer three choices per type (default, submitter may approve with a comment, separate approver required), shown
 *   locked with the reason when the organisation requires a separate approver and the project is not exempt.
 * - For a type whose self-approval only an organisation administrator may give, name the administrator in the choices and
 *   help, so they never read as letting any submitter approve.
 *
 * Design decisions: the default choice stores nothing, so a nested project follows its parent project until it sets its
 * own; a locked type still names the organisation as the reason rather than failing on save.
 */
import { AddRecordType } from "./AddRecordType";
import { UnsavedBadge } from "./UnsavedBadge";
import { useAddedTypes } from "../hooks/useAddedTypes";
import { storeNamed, useRuleDrafts } from "../hooks/useRuleDrafts";
import { ALL_TYPES } from "./PolicyTable";
import { useCallback, useState } from "react";

import { approvalSeparationApi, type ApprovalSeparationApi, type ProjectSeparation, type ProjectSeparations } from "../api/approvalSeparation";
import { useStrings } from "../context/TerminologyContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { Badge } from "./Badge";
import { HeadedSection } from "./HeadedSection";
import { LabeledSelect } from "./LabeledSelect";
import { SettingsForm } from "./SettingsForm";
import { Spinner } from "./Spinner";

type Choice = "inherit" | "creator" | "separate";

/** The choice a type's own setting stands for. */
function choiceOf(type: ProjectSeparation): Choice {
  if (type.own === null) return "inherit";
  return type.own ? "separate" : "creator";
}

/**
 * @param projectId The project whose rules are configured.
 * @param api The calls (the live ones by default).
 */
export function ApprovalSeparationSection({ projectId, api = approvalSeparationApi }: { projectId: string; api?: ApprovalSeparationApi }) {
  const strings = useStrings();
  const text = strings.approvalSeparation;
  const [data, setData] = useState<ProjectSeparations | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await api.project(projectId));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [api, projectId]);
  useLoadOnChange(load, [api, projectId]);

  const choices = useRuleDrafts(new Map((data?.types ?? []).map((type) => [type.artefact_type, choiceOf(type)])));

  /** Stores every changed choice; a refusal names its record type and leaves the rest to save again. */
  async function save() {
    await choices.saveAll((key, choice) => storeNamed(
      data?.types.find((type) => type.artefact_type === key)?.label ?? key,
      async () => setData(await api.setProject(projectId, key, choice === "inherit" ? null : choice === "separate")),
    ));
  }

  const types = useAddedTypes(new Set((data?.types ?? []).filter((type) => type.specific).map((type) => type.artefact_type)));
  if (failed && !data) return <p className="text-muted" role="alert">{text.loadFailed}</p>;
  if (!data) return <Spinner />;
  // The general rule, the types with a rule of their own and those added here.
  const isShown = (type: ProjectSeparation) => type.artefact_type === ALL_TYPES || type.specific || types.added.has(type.artefact_type);
  const optionsFor = (type: ProjectSeparation) => [
    {
      value: "inherit",
      label: data.has_parent ? text.followParent : type.self_approval_org_admins_only ? text.byDefaultOrgAdmin : text.byDefault,
    },
    { value: "creator", label: type.self_approval_org_admins_only ? text.orgAdminWithComment : text.creatorWithComment },
    { value: "separate", label: text.separate },
  ];

  return (
    <HeadedSection
      title={text.heading}
      actions={data.can_manage ? (
        <AddRecordType
          options={data.types.filter((t) => !isShown(t)).map((t) => ({ value: t.artefact_type, label: t.label }))}
          onAdd={types.add}
        />
      ) : undefined}
    >
      <SettingsForm
        dirty={choices.changed.length > 0} onSave={save} successMessage={text.saved} saveName={text.saveRules}
        readOnly={!data.can_manage}
      >
      {data.types.length === 0 && <p className="text-muted">{text.noTypes}</p>}
      {data.types.filter(isShown).map((type) => {
        const locked = type.required;
        return (
          <div key={type.artefact_type} className="row" style={{ alignItems: "flex-end" }}>
            <LabeledSelect
              label={text.fieldLabel(type.label)}
              help={type.self_approval_org_admins_only ? strings.help.approvalSeparationProjectOrgAdmins : strings.help.approvalSeparationProject}
              placeholder={null} fixedWidth="22rem" value={locked ? "separate" : choices.valueOf(type.artefact_type) ?? "inherit"} options={optionsFor(type)}
              disabled={!data.can_manage || locked} onChange={(value) => choices.set(type.artefact_type, value as Choice)}
            />
            {types.pending(type.artefact_type) && <UnsavedBadge />}
            {types.pending(type.artefact_type) && (
              <button
                type="button" className="btn"
                onClick={() => { types.discard(type.artefact_type); choices.drop(type.artefact_type); }}
              >
                {strings.policyTable.remove}
              </button>
            )}
            {locked && <Badge>{text.requiredByOrganisation}</Badge>}
            {type.exempt && <Badge tone="info">{text.exempt}</Badge>}
            {!locked && type.source === "parent_project" && type.own === null && <Badge>{text.inheritedParent}</Badge>}
          </div>
        );
      })}
      </SettingsForm>
    </HeadedSection>
  );
}
