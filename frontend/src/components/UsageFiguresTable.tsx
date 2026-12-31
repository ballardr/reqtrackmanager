/**
 * Module: components/UsageFiguresTable
 *
 * A two-column table of an organisation's figures, one measure to a row. Shared by the organisation's own overview
 * (`OrgUsageTable`) and the overview a person with a server role sees without membership (`OrgOperatorView`).
 *
 * External dependencies: `DirectoryTable`.
 */
import { useStrings } from "../context/TerminologyContext";
import { DirectoryTable } from "./DirectoryTable";

/** One figure: what is measured and its value as text. */
export interface UsageFigure {
  key: string;
  measure: string;
  value: string;
}

/** @param rows The figures, in the order shown. */
export function UsageFiguresTable({ rows }: { rows: UsageFigure[] }) {
  const strings = useStrings();
  return (
    // filter-not-needed: a fixed set of figures
    <DirectoryTable
      ariaLabel={strings.orgAdmin.usage.title}
      columns={[
        { key: "measure", label: strings.orgAdmin.usage.measure, render: (row) => row.measure },
        { key: "value", label: strings.orgAdmin.usage.value, render: (row) => row.value },
      ]}
      rows={rows}
      rowKey={(row) => row.key}
      emptyState={null}
    />
  );
}
