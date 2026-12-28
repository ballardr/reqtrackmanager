/**
 * Module: components/columnKeys
 *
 * The column keys every record list gives the same meaning, so the table and the tile view treat those columns alike
 * without the list saying so again.
 */

/** The column that holds the record's code: its cells stay on one line, and a tile draws it above the title. */
export const CODE_COLUMN_KEYS: ReadonlySet<string> = new Set(["code", "unique_code", "record_code"]);

/** The column that holds the record's name, which a tile draws as its title. */
export const NAME_COLUMN_KEYS: ReadonlySet<string> = new Set(["name", "title", "question", "filename", "group"]);

/** Columns of row controls, which a tile draws at the right of its title or leaves out. */
export const CONTROL_COLUMN_KEYS: ReadonlySet<string> = new Set(["actions", "delete", "preview", "order", "reorder", "select"]);
