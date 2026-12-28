"""
Module: routers.system.config

Deployment-wide configuration and build metadata: the running backend's build identity, the server-wide
public self-signup mode and the deployment-wide SMTP test-email action. `GET /signup-config` is
unauthenticated (the signup form's first call precedes any session), as `branding.get_branding`.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import get_current_user
from app.models.enums import SignupMode
from app.models.organization import Organization, ServerSettings
from app.models.user import User
from app.schemas.branding import DefaultStorageQuota, DefaultWorkLimit, FileUploadsConfig
from app.schemas.email import TestEmailRequest
from app.schemas.signup import SelfSignupOrgOut, SignupConfigOut, SignupConfigUpdate
from app.services.audit import log_event
from app.services.branding import get_server_settings
from app.services.email import send_email
from app.services.email_branding import resolve_email_branding
from app.services.email_templates import render_email
from app.services.files import get_storage_backend
from app.services.rbac import require_server_admin
from app.services.storage_health import probe_storage
from app.version import APP_VERSION, BUILD_DATE, GIT_SHA

router = APIRouter(tags=["system-config"])
settings = get_settings()


class VersionOut(BaseModel):
    """The running backend's own build identity — see `app.version`."""

    version: str
    git_sha: str
    build_date: str


@router.get("/version", response_model=VersionOut)
def get_version(current_user: User = Depends(get_current_user)) -> VersionOut:
    """Returns the running backend's semantic version, commit SHA, and
    build timestamp, for display alongside the frontend's own (bundled at
    build time) build identity — a way to confirm what's actually deployed
    without shell access. Any authenticated user may call this; it's build
    metadata, not data within an organisation, so no `require_server_admin`
    gate (same reasoning as `/health`, just requiring a session since this
    lives under `/api/v1` rather than being a bare infra probe).
    """
    return VersionOut(version=APP_VERSION, git_sha=GIT_SHA, build_date=BUILD_DATE)


class ClientConfigOut(BaseModel):
    """Deployment settings the frontend shell needs after login.

    Attributes:
        help_enabled: Whether to show the header Help link.
        help_url: Where the Help link opens; always set, only meaningful when
            `help_enabled`.
    """

    help_enabled: bool
    help_url: str


@router.get("/client-config", response_model=ClientConfigOut)
def get_client_config(current_user: User = Depends(get_current_user)) -> ClientConfigOut:
    """Returns the deployment's frontend-facing settings (`HELP_ENABLED`, `HELP_URL`).

    Any authenticated user may call it; the values are operator-set and not
    sensitive, and the Help link only renders inside the logged-in shell.
    """
    return ClientConfigOut(help_enabled=settings.help_enabled, help_url=settings.help_url)


class StorageHealthOut(BaseModel):
    """A live write probe of the file storage backend.

    Attributes:
        backend: `local` or `s3`.
        healthy: True when a write, read-back and delete succeeded.
        error: The failure when not healthy.
        checked_at: When the probe ran.
    """

    backend: str
    healthy: bool
    error: str | None
    checked_at: datetime


@router.get("/storage-health", response_model=StorageHealthOut)
def get_storage_health(current_user: User = Depends(require_server_admin)) -> StorageHealthOut:
    """Probes the file storage backend now (write, read back, delete) and reports the result.

    Server admins only (each call writes a small object). The test suites call it up front to fail
    fast, with a clear reason, when storage is full instead of failing later in unrelated uploads.
    """
    result = probe_storage(get_storage_backend())
    return StorageHealthOut(backend=result.backend, healthy=result.healthy, error=result.error, checked_at=result.checked_at)


@router.post("/test-email", status_code=status.HTTP_204_NO_CONTENT)
def send_system_test_email(
    payload: TestEmailRequest,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """Sends a test email through the deployment-wide SMTP configuration (`Settings.smtp_*`, `config.py`) so a
    server admin can confirm outgoing mail (C-N-03) works without waiting for a real notification. The
    organisation-scoped equivalent is `routers/orgs.py::send_org_test_email`.

    Raises:
        HTTPException: 502 if the send fails (surfaced with the underlying error, since confirming
            deliverability is the purpose of this action).
    """
    to_email = payload.to_email or current_user.email
    branding = resolve_email_branding(db, organization_id=None)
    html_body, text_body = render_email(
        "test_email", branding=branding, source_description="ReqTrackManager's deployment-wide SMTP configuration",
        cta_url=settings.frontend_base_url,
    )
    inline_images = {"brand_logo": (branding.logo_bytes, branding.logo_content_type)} if branding.logo_bytes else None
    try:
        send_email(to_email, "ReqTrackManager test email", text_body, html_body=html_body, inline_images=inline_images)
    except Exception as err:  # noqa: BLE001 - surfacing the underlying SMTP failure is the entire point of a test-email action
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Failed to send test email: {err}") from err
    log_event(db, entity_type="system", entity_id="platform", action="test_email_sent",
              actor_id=current_user.id, detail={"to": to_email})
    db.commit()


# --- Public self-signup mode -------------------------------------------------


@router.get("/signup-config", response_model=SignupConfigOut)
def get_signup_config(db: Session = Depends(get_db)):
    """Public, unauthenticated (no `current_user` dependency at all — the
    signup form's first call happens before any session exists, same as
    `orgs.py::get_org_login_info`). Only lists organisation *names* open to
    `ORG_SPECIFIED` self-signup, never their configured email domain — see
    `SelfSignupOrgOut`'s docstring."""
    server_settings = get_server_settings(db)
    orgs: list[SelfSignupOrgOut] = []
    if server_settings.signup_mode == SignupMode.ORG_SPECIFIED:
        orgs = [
            SelfSignupOrgOut(id=org.id, name=org.name)
            for org in db.scalars(
                select(Organization).where(
                    Organization.allow_self_signup.is_(True), Organization.is_active.is_(True)
                ).order_by(Organization.name, Organization.id)
            ).all()
        ]
    return SignupConfigOut(signup_mode=server_settings.signup_mode, self_signup_organizations=orgs)


@router.put("/signup-config", response_model=SignupConfigOut)
def update_signup_config(
    payload: SignupConfigUpdate,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """Sets the server-wide public self-signup mode (server-admin only)."""
    server_settings = get_server_settings(db)
    server_settings.signup_mode = payload.signup_mode
    log_event(db, entity_type="system", entity_id="platform", action="signup_mode_updated",
              actor_id=current_user.id, detail={"signup_mode": payload.signup_mode.value})
    db.commit()
    db.refresh(server_settings)
    return get_signup_config(db)


# --- File uploads ------------------------------------------------------------------------------------------


@router.put("/file-uploads", response_model=FileUploadsConfig)
def update_file_uploads(
    payload: FileUploadsConfig,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
) -> FileUploadsConfig:
    """Enables or disables new file uploads for the whole deployment (server-admin only).

    Disabling stops new files only: existing files stay readable and deletable. The current value is read by every
    client from `GET /system/branding`. The audit event carries the new value and nothing about any file.
    """
    server_settings = get_server_settings(db)
    server_settings.file_uploads_enabled = payload.file_uploads_enabled
    log_event(db, entity_type="system", entity_id="platform", action="file_uploads_updated",
              actor_id=current_user.id, detail={"file_uploads_enabled": payload.file_uploads_enabled})
    db.commit()
    return FileUploadsConfig(file_uploads_enabled=server_settings.file_uploads_enabled)


@router.get("/default-storage-quota", response_model=DefaultStorageQuota)
def get_default_storage_quota(
    current_user: User = Depends(require_server_admin), db: Session = Depends(get_db),
) -> DefaultStorageQuota:
    """Reads the storage limit applied to organisations that have none of their own (server-admin only)."""
    return DefaultStorageQuota(default_storage_quota_bytes=db.scalar(select(ServerSettings.default_storage_quota_bytes)))


@router.put("/default-storage-quota", response_model=DefaultStorageQuota)
def update_default_storage_quota(
    payload: DefaultStorageQuota,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
) -> DefaultStorageQuota:
    """Sets the storage limit applied to organisations that have none of their own (server-admin only).

    A deployment-wide setting, so it stays with the server administrator; a Platform subscription manager sets a limit
    for one organisation instead. Null removes the default. Lowering it only blocks new files. The audit event carries
    the old and new values and nothing about any file.
    """
    server_settings = get_server_settings(db)
    before = server_settings.default_storage_quota_bytes
    server_settings.default_storage_quota_bytes = payload.default_storage_quota_bytes
    log_event(db, entity_type="system", entity_id="platform", action="default_storage_quota_updated",
              actor_id=current_user.id,
              detail={"before": before, "after": payload.default_storage_quota_bytes})
    db.commit()
    return DefaultStorageQuota(default_storage_quota_bytes=server_settings.default_storage_quota_bytes)


@router.get("/default-work-limit", response_model=DefaultWorkLimit)
def get_default_work_limit(
    current_user: User = Depends(require_server_admin), db: Session = Depends(get_db),
) -> DefaultWorkLimit:
    """Reads how many heavy operations an organisation without a limit of its own may run at once (server-admin only)."""
    return DefaultWorkLimit(default_work_limit=db.scalar(select(ServerSettings.default_work_limit)))


@router.put("/default-work-limit", response_model=DefaultWorkLimit)
def update_default_work_limit(
    payload: DefaultWorkLimit, current_user: User = Depends(require_server_admin), db: Session = Depends(get_db),
) -> DefaultWorkLimit:
    """Sets how many heavy operations an organisation without a limit of its own may run at once (server-admin only).

    Null removes the default. It applies to the next operation, without a restart; work in progress is never stopped.
    """
    server_settings = get_server_settings(db)
    before = server_settings.default_work_limit
    server_settings.default_work_limit = payload.default_work_limit
    log_event(db, entity_type="system", entity_id="platform", action="default_work_limit_updated",
              actor_id=current_user.id, detail={"before": before, "after": payload.default_work_limit})
    db.commit()
    return DefaultWorkLimit(default_work_limit=server_settings.default_work_limit)
