"""
Module: schemas.auth

Request/response models for authentication and the current user's own
profile/preferences (C-U-17, U-U-01, U-U-03), two-factor auth (C-U-14),
and self-service profile fields (C-U-16, C-U-18).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.models.enums import OrgRole, ProjectRole
from app.models.notification import DigestMode
from app.models.user import User
from app.schemas.names import name_of
from app.security import MIN_PASSWORD_LENGTH
from app.services.password_policy import validate_new_password


class LoginRequest(BaseModel):
    """Credentials submitted to the login endpoint."""

    email: EmailStr
    password: str


class SignupRequest(BaseModel):
    """Public self-registration request (`routers/auth.py::signup`).

    `invite_token`, when present and valid, bypasses `ServerSettings.
    signup_mode` entirely — an explicit admin invite is authorization
    enough regardless of whether public signup is otherwise open. Without
    it, `signup_mode` and (for `org_specified`) a matching organisation
    domain gate whether the account is created at all.
    """

    email: EmailStr
    password: str = Field(min_length=MIN_PASSWORD_LENGTH)
    display_name: Annotated[str, name_of(User.display_name)]
    given_name: str | None = Field(default=None, max_length=255)
    family_name: str | None = Field(default=None, max_length=255)
    invite_token: str | None = None

    @model_validator(mode="after")
    def _password_follows_the_rule(self) -> SignupRequest:
        validate_new_password(self.password, str(self.email))
        return self


class SignupPendingResponse(BaseModel):
    """Answer to a public sign-up that must confirm its email address first: no session is issued."""

    confirmation_required: bool = True
    message: str = "Check your email for a link that confirms your address. You can sign in once you have opened it."


class ConfirmEmailRequest(BaseModel):
    """Spends an email confirmation link (`POST /auth/confirm-email`)."""

    token: str = Field(min_length=20, max_length=200)


class ResendConfirmationRequest(BaseModel):
    """Asks for the confirmation email again (`POST /auth/resend-confirmation`)."""

    email: EmailStr


class UserOut(BaseModel):
    """A user as returned to API clients (never includes password_hash/totp_secret)."""

    model_config = {"from_attributes": True}

    id: UUID
    email: str
    display_name: str
    given_name: str | None = None
    family_name: str | None = None
    is_server_admin: bool
    is_active: bool
    landing_preference: str
    theme_preference: str
    pronouns: str | None = None
    avatar_file_id: UUID | None = None
    display_name_locked: bool
    is_2fa_enabled: bool
    must_change_password: bool = False
    is_service_account: bool = False
    email_digest_mode: DigestMode
    ui_preferences: dict[str, Any] = Field(default_factory=dict)


class TokenResponse(BaseModel):
    """Successful (fully authenticated) login response."""

    access_token: str
    token_type: str = "bearer"
    user: UserOut


class MediaTokenResponse(BaseModel):
    """A short-lived credential for loading files into `<img>`/`<a>` tags and opening the live-update socket,
    the only places a token has to travel in a URL (`security.create_media_token`)."""

    token: str
    expires_in_seconds: int


class TwoFactorChallengeResponse(BaseModel):
    """Returned instead of `TokenResponse` when the account has 2FA enabled."""

    requires_2fa: bool = True
    challenge_token: str


class TwoFactorVerifyRequest(BaseModel):
    """Second step of a two-factor login: exchange the challenge + code for a real token."""

    challenge_token: str
    code: str


class TwoFactorEnrollResponse(BaseModel):
    """Returned when starting 2FA enrollment; scan the QR code in an authenticator app."""

    secret: str
    otpauth_uri: str
    qr_code_png_base64: str


class TwoFactorStatusUpdate(BaseModel):
    """Payload for `POST /auth/2fa/status`: the `confirm`/`disable` transitions in one schema, using the
    "action discriminates the transition" shape of `OrphanedUserStatusUpdate` (`routers.system`). Both
    transitions need only a `code`, so one schema serves rather than a `Union` of two identical ones.

    Attributes:
        action: Which 2FA transition to apply: `"confirm"` completes an enrolment started by `/2fa/enroll`;
            `"disable"` turns 2FA off for an already-enabled account.
        code: A current TOTP code from the user's authenticator app, proving control of it (initial for
            `confirm`; ongoing for `disable`).
    """

    action: Literal["confirm", "disable"]
    code: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH)

    @field_validator("new_password")
    @classmethod
    def _password_follows_the_rule(cls, value: str) -> str:
        return validate_new_password(value)


class ForgotPasswordRequest(BaseModel):
    """Asks for a password-reset link to be emailed (`POST /auth/forgot-password`)."""

    email: EmailStr


class ResetPasswordRequest(BaseModel):
    """Chooses a new password with a reset link's secret (`POST /auth/reset-password`)."""

    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH)

    @field_validator("new_password")
    @classmethod
    def _password_follows_the_rule(cls, value: str) -> str:
        return validate_new_password(value)


class UserPreferencesUpdate(BaseModel):
    """User-editable preferences and profile fields (U-U-01, U-U-03, C-U-18).

    `display_name` is rejected with 403 if the user's org admin has locked
    it (C-U-16).
    """

    landing_preference: str | None = Field(default=None, description="'auto', 'overview', or a project id")
    theme_preference: str | None = Field(default=None, pattern="^(light|dark|system)$")
    display_name: Annotated[str, name_of(User.display_name)] | None = None
    given_name: str | None = Field(default=None, max_length=255)
    family_name: str | None = Field(default=None, max_length=255)
    pronouns: str | None = Field(default=None, max_length=50)
    email_digest_mode: DigestMode | None = None
    ui_preferences: dict[str, Any] | None = Field(
        default=None,
        description="Partial update, shallow-merged into the existing bag by top-level key rather than "
        "replacing it wholesale — setting one key (e.g. a single list's tile/list choice) never needs to "
        "know or resend every other key already stored. A null value removes its key. The merged bag is "
        "bounded (key count, key length, total size); exceeding a limit is a 422.",
    )


class MyOrgGroupOut(BaseModel):
    """One org group the caller belongs to, per `GET /auth/me/memberships`."""

    id: UUID
    name: str
    direct: bool = Field(description="False if membership is only via a nested (ancestor) group.")


class MyProjectMembershipOut(BaseModel):
    id: UUID
    name: str
    roles: list[ProjectRole]


class MyOrgMembershipOut(BaseModel):
    organization_id: UUID
    organization_name: str
    #: The caller's handle here (without `@`); null while the organisation has turned handles off.
    handle: str | None = None
    handles_enabled: bool = True
    #: Whether the caller may change their own handle in this organisation.
    handles_self_service: bool = True
    org_roles: list[OrgRole]
    groups: list[MyOrgGroupOut]
    projects: list[MyProjectMembershipOut]


class MyMembershipsOut(BaseModel):
    """The current user's full cross-org membership picture — org roles,
    org-group membership (direct and inherited via nesting), and per-
    project roles — for the self-service "My groups & roles" view
    (`PreferencesPage.tsx`) and reused by the server-admin access-review
    directory (`GET /system/users`) for the same data about *other* users.
    """

    organizations: list[MyOrgMembershipOut]
