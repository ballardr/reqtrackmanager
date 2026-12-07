/**
 * Module: components/TextProblemList
 *
 * The list of problems found in a text a person edits (a report layout, a diagram text): a heading with the count, then one row
 * per problem, "Line 3, column 5: message". A row that can jump puts the caret on its line in the text box, so the person
 * finds the line without counting.
 *
 * Design: the rows are buttons only when `onJump` is given, and a problem about the whole text (line 0) is plain text. The
 * list is the one place this wording is written, so every text editor words a problem the same way.
 */
import { t } from "../i18n/strings";

const strings = t();

/** One problem: where it is (line 1-based, `column` null when the whole line is meant) and what is wrong. */
export interface TextProblem {
  line: number;
  column: number | null;
  message: string;
}

/**
 * @param problems The problems to list; nothing is drawn for an empty list.
 * @param onJump Called with a problem's line when its row is chosen; rows are plain text without it.
 * @param title The heading when it is not "N problems to fix" (a list of warnings).
 */
export function TextProblemList({
  problems, onJump, title: heading,
}: { problems: readonly TextProblem[]; onJump?: (line: number) => void; title?: string }) {
  if (problems.length === 0) return null;
  const title = heading ?? strings.common.problemsTitle(problems.length);
  return (
    <div className="stack" style={{ gap: "var(--space-2)" }}>
      <strong>{title}</strong>
      <ul className="layout-problems" aria-label={title}>
        {problems.map((problem, index) => {
          const where = problem.line > 0 ? `${strings.common.problemLine(problem.line, problem.column && problem.column > 0 ? problem.column : null)}: ` : "";
          return (
            <li key={index} style={onJump && problem.line > 0 ? undefined : { color: "var(--color-danger)" }}>
              {onJump && problem.line > 0 ? (
                <button type="button" onClick={() => onJump(problem.line)}>{where}{problem.message}</button>
              ) : (
                <>{where}{problem.message}</>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
