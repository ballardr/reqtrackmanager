import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { ApiError, api } from "../api/client";
import type { SignupConfig } from "../api/types";
import { useAuth } from "../context/AuthContext";
import { useOrgLabelPlural } from "../context/BrandingContext";
import { t } from "../i18n/strings";
import { resolvePostSignInPath } from "../utils/signInDestination";
import { AuthCard } from "../components/AuthCard";
import { TextField } from "../components/FormFields";

const strings = t();

/**
 * Public self-registration form (`ServerSettings.signup_mode`). Reads the public
 * signup-config on mount: nothing usable when `disabled` (an invite token in the
 * URL bypasses the mode, see `routers/auth.py::signup`), a plain form for
 * `always_on`, and the same form plus a hint for `org_specified` (the domain
 * match happens server-side on submit).
 */
export function SignupPage() {
  const { signup } = useAuth();
  const orgLabelPlural = useOrgLabelPlural();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const inviteToken = searchParams.get("invite") ?? undefined;

  const [config, setConfig] = useState<SignupConfig | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [givenName, setGivenName] = useState("");
  const [familyName, setFamilyName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [awaitingConfirmation, setAwaitingConfirmation] = useState(false);
  const [resent, setResent] = useState(false);

  useEffect(() => {
    api.get<SignupConfig>("/api/v1/system/signup-config").then(setConfig);
  }, []);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user = await signup(email, password, displayName, inviteToken, { given_name: givenName, family_name: familyName });
      if (user === null) {
        setAwaitingConfirmation(true);
        return;
      }
      navigate(await resolvePostSignInPath(user));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : strings.signup.error);
    } finally {
      setSubmitting(false);
    }
  }

  async function resend() {
    setResent(false);
    try {
      await api.post("/api/v1/auth/resend-confirmation", { email });
    } finally {
      setResent(true);
    }
  }

  if (awaitingConfirmation) {
    return (
      <AuthCard>
        <h1 style={{ margin: 0, fontSize: "1.4rem" }}>{strings.signup.confirmTitle}</h1>
        <p>{strings.signup.confirmBody}</p>
        <button className="btn" type="button" onClick={() => void resend()}>
          {strings.signup.resend}
        </button>
        {resent && <p role="status" className="text-muted">{strings.signup.resent}</p>}
        <a className="text-muted" href="/login">
          {strings.signup.backToLogin}
        </a>
      </AuthCard>
    );
  }

  if (config === null) {
    return null; // brief loading flash only — avoids rendering a form that might immediately need to be replaced
  }

  const signupUsable = inviteToken || config.signup_mode !== "disabled";
  if (!signupUsable) {
    return (
      <AuthCard>
        <p>{strings.signup.unavailable}</p>
        <a className="btn" href="/login">
          {strings.signup.backToLogin}
        </a>
      </AuthCard>
    );
  }

  return (
    <AuthCard onSubmit={handleSubmit}>
      <h1 style={{ margin: 0, fontSize: "1.4rem" }}>{strings.signup.title}</h1>
      {inviteToken ? (
        <p className="text-muted">{strings.signup.invitePrompt}</p>
      ) : (
        config.signup_mode === "org_specified" && <p className="text-muted">{strings.signup.orgSpecifiedHint(orgLabelPlural)}</p>
      )}
      <TextField helpNotNeeded required
        label={strings.signup.displayName}
        value={displayName}
        onChange={setDisplayName}
        inputProps={{ autoFocus: true }}
      />
      <TextField help={strings.help.givenName} label={strings.signup.givenName} value={givenName} onChange={setGivenName} />
      <TextField help={strings.help.familyName} label={strings.signup.familyName} value={familyName} onChange={setFamilyName} />
      <TextField helpNotNeeded required
        label={strings.signup.email}
        value={email}
        onChange={setEmail}
        inputProps={{ type: "email" }}
      />
      <TextField helpNotNeeded required
        label={strings.signup.password}
        value={password}
        onChange={setPassword}
        inputProps={{ minLength: 8, type: "password" }}
      />
      {error && <div style={{ color: "var(--color-danger)" }}>{error}</div>}
      <button className="btn btn-primary" type="submit" disabled={submitting}>
        {submitting ? "…" : strings.signup.submit}
      </button>
      <a className="text-muted" href="/login">
        {strings.signup.backToLogin}
      </a>
    </AuthCard>
  );
}
