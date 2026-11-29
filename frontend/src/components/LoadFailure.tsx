/**
 * Module: components/LoadFailure
 *
 * Shown where a part of the application could not be fetched, with the action that recovers from it.
 *
 * Dependencies: `TerminologyContext` strings.
 */
import { useStrings } from "../context/TerminologyContext";

/**
 * The failure message and its Reload button.
 *
 * Args:
 *     onReload: What the button does; reloads the page when omitted.
 */
export function LoadFailure({ onReload = () => window.location.reload() }: { onReload?: () => void }) {
  const text = useStrings().loadFailure;
  return (
    <div className="stack" role="alert" style={{ alignItems: "flex-start" }}>
      <p className="text-muted" style={{ margin: 0 }}>{text.message}</p>
      <button type="button" className="btn" onClick={onReload}>{text.reload}</button>
    </div>
  );
}
