/**
 * Module: modules/traceability/ExceptionFields
 *
 * The fields a traceability exception is raised with and later changed, shared by the request and edit dialogs: title,
 * reason, requester, nominated approver, expiry date and review date. The record and the rule are not here: they identify
 * the exception, so a different pair is a new one.
 *
 * Design decisions: an approved exception is locked, so `locked` leaves only the approver and the review date editable,
 * as the server does. Both dates are the person's own calendar days.
 *
 * Dependencies: shared form fields, `PrincipalFormField`.
 */
import type { OrgUser, Principal } from "../../api/types";
import { savedPrincipalDisplay } from "../../api/types";
import { DateField, TextAreaField, TextField } from "../../components/FormFields";
import { FormGridFull } from "../../components/FormGrid";
import { PrincipalFormField } from "../../components/PrincipalFormField";
import { localToday } from "../../utils/localDate";
import type { ExceptionValues } from "./exceptionApi";
import { EXCEPTION_HELP } from "./help";

/** The organisation the people pickers search. */
export interface ExceptionPeople {
  organizationId: string;
  projectId: string;
  orgUsers: OrgUser[];
}

/**
 * @param values The form's values.
 * @param onChange Called with the changed values.
 * @param people What the people pickers search.
 * @param saved The people already on the record, for their names.
 * @param locked The exception is approved: only the approver and the review date change.
 */
export function ExceptionFields({
  values, onChange, people, saved, locked = false,
}: {
  values: ExceptionValues;
  onChange: (values: ExceptionValues) => void;
  people: ExceptionPeople;
  saved?: { requester: Principal | null; approver: Principal | null };
  locked?: boolean;
}) {
  const set = <K extends keyof ExceptionValues>(key: K, value: ExceptionValues[K]) => onChange({ ...values, [key]: value });
  return (
    <>
      <FormGridFull>
        <TextField label="Title" help={EXCEPTION_HELP.title} value={values.title} disabled={locked} onChange={(v) => set("title", v)} inputProps={{ maxLength: 300 }} />
      </FormGridFull>
      <FormGridFull>
        <TextAreaField markdown required label="Reason" help={EXCEPTION_HELP.reason} value={values.reason} disabled={locked} onChange={(v) => set("reason", v)} />
      </FormGridFull>
      {!locked && (
        <PrincipalFormField
          label="Requester" help={EXCEPTION_HELP.requester} ariaLabel="Requester" emptyLabel="Defaults to you"
          orgUsers={people.orgUsers} organizationId={people.organizationId} projectId={people.projectId}
          value={values.requester} display={savedPrincipalDisplay(values.requester, saved?.requester)}
          onChange={(v) => set("requester", v)}
        />
      )}
      <PrincipalFormField
        label="Nominated approver" help={EXCEPTION_HELP.approver} ariaLabel="Nominated approver" emptyLabel="None"
        orgUsers={people.orgUsers} organizationId={people.organizationId} projectId={people.projectId}
        value={values.approver} display={savedPrincipalDisplay(values.approver, saved?.approver)}
        onChange={(v) => set("approver", v)}
      />
      <DateField
        label="Expiry date" help={EXCEPTION_HELP.expiresOn} value={values.expires_on ?? ""} disabled={locked}
        inputProps={{ min: localToday() }} onChange={(v) => set("expires_on", v || null)}
      />
      <DateField
        label="Review date" help={EXCEPTION_HELP.reviewDate} value={values.review_date ?? ""}
        inputProps={{ min: localToday() }} onChange={(v) => set("review_date", v || null)}
      />
    </>
  );
}
