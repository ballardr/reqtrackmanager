/**
 * A binary on/off switch styled as a pill, for settings that are a single yes/no state rather than a momentary action
 * (unlike `.btn`, which reads as "do this now"). Exposed as `role="switch"` for assistive technology, since the pill has
 * no native HTML equivalent.
 *
 * A switch that cannot be changed says why: `unavailableReason` draws it as unavailable, keeps it reachable by keyboard
 * (`aria-disabled`), and shows the reason in the shared `Tooltip` on hover, focus and tap, which is also its description
 * (docs/ux-style-guide.md, "Pattern: unavailable control"). `disabled` alone is for a switch whose own request is running.
 *
 * Stops click and key propagation because a call site (PreferencesPage.tsx's 2FA toggle) renders it inside a
 * `CollapsibleSection` title, whose clickable header would otherwise collapse the section and hide the UI the toggle
 * reveals, or take the key press meant for the switch.
 */
import { useId, type KeyboardEvent } from "react";

import { Tooltip } from "./Tooltip";

/** Keeps the keys that operate the switch from a clickable header around it. */
function keepSwitchKeys(e: KeyboardEvent) {
  if (e.key === "Enter" || e.key === " ") e.stopPropagation();
}

/**
 * @param checked Whether the switch is on.
 * @param onChange Called with the new state; never while the switch is unavailable.
 * @param disabled Unavailable without a reason to give: its own request is running.
 * @param unavailableReason Why the switch cannot be changed; `null` or omitted when it can. Wins over `disabled`.
 * @param label The accessible name.
 */
export function ToggleSwitch({
  checked,
  onChange,
  disabled = false,
  unavailableReason,
  label,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  disabled?: boolean;
  unavailableReason?: string | null;
  label?: string;
}) {
  const reasonId = useId();
  const unavailable = Boolean(unavailableReason);
  const inert = unavailable || disabled;
  const pill = (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      aria-disabled={unavailable || undefined}
      aria-describedby={unavailable ? reasonId : undefined}
      disabled={disabled && !unavailable}
      onKeyDown={keepSwitchKeys}
      onClick={(e) => {
        if (unavailable) return;
        e.stopPropagation();
        onChange(!checked);
      }}
      style={{
        width: 40,
        height: 22,
        borderRadius: "var(--radius-pill)",
        border: "1px solid var(--color-border)",
        background: checked ? "var(--color-primary)" : "var(--color-surface-alt)",
        position: "relative",
        cursor: inert ? "not-allowed" : "pointer",
        opacity: inert ? 0.55 : 1,
        padding: 0,
        flexShrink: 0,
        transition: "background 0.15s ease",
      }}
    >
      <span
        style={{
          position: "absolute",
          top: 2,
          left: checked ? 20 : 2,
          width: 16,
          height: 16,
          borderRadius: "50%",
          background: checked ? "var(--color-primary-contrast)" : "var(--color-text-muted)",
          transition: "left 0.15s ease",
        }}
      />
    </button>
  );
  if (!unavailableReason) return pill;
  // The press reaches the tooltip, which pins the reason, and stops there.
  return (
    <span className="switch-reason" onClick={(e) => e.stopPropagation()} style={{ display: "inline-flex", flexShrink: 0 }}>
      <Tooltip label={unavailableReason} wrap pinnable bubbleId={reasonId}>{pill}</Tooltip>
    </span>
  );
}
