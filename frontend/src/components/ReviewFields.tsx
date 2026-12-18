/**
 * Module: components/ReviewFields
 *
 * The fields of a record's review schedule, shared by the dialog on the record page (`ReviewScheduleModal`) and the
 * create form's `ReviewField`, so a field added later reaches both: the next review date and the reviewer (a user or a
 * group). A review policy's longest interval is shown beside the date as a limit to type within.
 */
import type { Principal } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import type { ReviewDraft } from "../hooks/reviewDraft";
import { DateField } from "./FormFields";
import { FormGrid } from "./FormGrid";
import { PrincipalFormField } from "./PrincipalFormField";

/**
 * @param draft The values.
 * @param onChange Called with the changed draft.
 * @param organizationId The record's organisation, for the picker of users and groups.
 * @param projectId The record's project, so project groups can be named; omit for a record the organisation owns.
 * @param display The reviewer as the server resolved it, for the name the picker shows.
 * @param intervalDays The review policy's longest gap in days, or null for no limit.
 */
export function ReviewFields({
  draft, onChange, organizationId, projectId, display, intervalDays,
}: {
  draft: ReviewDraft;
  onChange: (draft: ReviewDraft) => void;
  organizationId: string;
  projectId?: string;
  display?: Principal | null;
  intervalDays: number | null;
}) {
  const allStrings = useStrings();
  const strings = allStrings.recordReviews;
  return (
    <FormGrid minColumn="14rem">
      <DateField
        label={strings.reviewDate} value={draft.date} onChange={(date) => onChange({ ...draft, date })}
        help={allStrings.help.recordReviewDate}
        hint={intervalDays !== null ? strings.intervalHint(intervalDays) : undefined}
      />
      <PrincipalFormField
        label={strings.reviewer} help={allStrings.help.recordReviewer} orgUsers={[]} organizationId={organizationId}
        projectId={projectId} value={draft.reviewer} display={draft.reviewer && display?.id === draft.reviewer.id ? display : undefined}
        onChange={(reviewer) => onChange({ ...draft, reviewer })} ariaLabel={strings.reviewerAria}
        emptyLabel={strings.reviewerEmpty}
      />
    </FormGrid>
  );
}
