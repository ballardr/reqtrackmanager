/**
 * Module: modules/compliance/outstandingSearch
 *
 * What the search box of the two outstanding-items pages (project and organisation) reads in a row: the project, the standard and
 * its version, the requirement, and the action, review or evidence the row is about. One rule serves every kind of row.
 */

/** The fields a row of any outstanding list may carry; each kind fills its own. */
interface OutstandingRow {
  project_name?: string | null;
  standard_reference?: string | null;
  standard_name?: string | null;
  version_label?: string | null;
  requirement_reference?: string | null;
  requirement_name?: string | null;
  required_action_name?: string | null;
  frequency_label?: string | null;
  title?: string | null;
}

/**
 * Whether a row matches the search text, ignoring case; an empty search matches every row.
 *
 * @param search The text in the search box.
 * @param rows The row, and any record nested in it that holds the rest of its fields (an organisation's review row).
 */
export function matchesOutstandingSearch(search: string, ...rows: OutstandingRow[]): boolean {
  const needle = search.trim().toLowerCase();
  if (!needle) return true;
  return rows
    .flatMap((row) => [
      row.project_name, row.standard_reference, row.standard_name, row.version_label, row.requirement_reference,
      row.requirement_name, row.required_action_name, row.frequency_label, row.title,
    ])
    .filter(Boolean).join(" ").toLowerCase().includes(needle);
}
