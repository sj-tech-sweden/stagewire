import base64
import json
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.domains.auth import ratelimit as login_limit
from app.domains.auth.deps import get_current_user, require_admin, viewer_allowed
from app.domains.auth.models import (
    APIKey,
    AppSetting,
    Role,
    User,
    UserInvite,
    UserRole,
    UserSession,
)
from app.domains.auth.schemas import (
    APIKeyCreate,
    APIKeyOut,
    InviteAccept,
    InviteCreate,
    InviteLink,
    InviteLookup,
    InviteOut,
    OIDCExchangeRequest,
    OIDCProviderConfig,
    RoleAssign,
    RoleCreate,
    SAMLAssertionRequest,
    SAMLProviderConfig,
    SSOConfig,
    SSOProviderSummary,
    Token,
    UserCreate,
    UserLogin,
    UserSelfUpdate,
    UserSummary,
    UserUpdate,
)
from app.domains.auth.security import (
    compute_refresh_token_hash,
    create_access_token,
    generate_refresh_token,
    hash_api_key,
    hash_api_key_lookup,
    hash_password,
    verify_password,
)
from app.domains.auth.sessions import device_name, sign_out_families
from app.domains.auth.sso import (
    build_oidc_authorize_url,
    build_saml_redirect_url,
    claims_to_identity,
    exchange_oidc_code,
    get_oidc_provider,
    get_saml_provider,
    list_enabled_providers,
    load_sso_config,
    oidc_login_secrets,
    parse_saml_response,
    upsert_external_user,
    verify_oidc_state,
)

settings = get_settings()
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

# The shortest password the server accepts for a local account. Checked wherever a password is set
# (first admin, admin-made user, own profile, invite and reset links), never at login, so an
# account made before the rule still signs in and is asked for nothing until it changes password.
MIN_PASSWORD_LENGTH = 8


def _require_password_rule(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters",
        )


def _refresh_cookie_samesite() -> str:
    # SameSite=None requires the Secure attribute to be honoured by browsers. Over
    # plain http (dev/test, secure_cookies=False) a None+insecure cookie is dropped,
    # which silently breaks the refresh flow — so fall back to Lax there. Lax is
    # still sent on same-origin requests, which is how the dev/PWA stack is served.
    return "none" if settings.secure_cookies else "lax"


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    max_age = settings.jwt_refresh_expire_days * 24 * 60 * 60
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        samesite=_refresh_cookie_samesite(),
        secure=settings.secure_cookies,
        path="/api/v1/auth",
        max_age=max_age,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.set_cookie(
        key="refresh_token",
        value="",
        httponly=True,
        samesite=_refresh_cookie_samesite(),
        secure=settings.secure_cookies,
        path="/api/v1/auth",
        max_age=0,
    )


def _create_refresh_session(
    db: AsyncSession, user: User, name: str = "", after: UserSession | None = None
) -> tuple[str, str]:
    """A new refresh session: (its token, its family). ``after`` is the session a refresh replaces,
    whose family, name and sign-in time it keeps (auth/sessions.py); otherwise a new family starts,
    named ``name``."""
    refresh_token = generate_refresh_token()
    token_hash = compute_refresh_token_hash(refresh_token)
    now = datetime.now(UTC)
    expires_at = now + timedelta(days=settings.jwt_refresh_expire_days)
    session = UserSession(
        session_id=token_hash,
        user_id=user.id,
        expires_at=expires_at,
        family_id=(after.family_id if after else "") or uuid.uuid4().hex,
        name=after.name if after else name[:120],
        started_at=(after.started_at if after else None) or now,
    )
    db.add(session)
    return refresh_token, session.family_id


async def _prune_expired_sessions(db: AsyncSession, user_id: int) -> None:
    """Nothing else removes a refresh session that simply ran out (only logout, using that token
    or a password change do), so a user's expired sessions are cleared each time they sign in."""
    await db.execute(
        delete(UserSession).where(
            UserSession.user_id == user_id, UserSession.expires_at < datetime.now(UTC)
        )
    )


async def _make_token_response(
    user: User, response: Response, db: AsyncSession, request: Request | None = None, name: str = ""
) -> Token:
    """Sign the user in: a new refresh session (one more signed-in device, named ``name`` or after
    the request's browser) and its access token."""
    await _prune_expired_sessions(db, user.id)
    if not name and request is not None:
        name = device_name(request.headers.get("user-agent"))
    refresh_token, family = _create_refresh_session(db, user, name)
    access_token_str = create_access_token(user.id, user.email, user.role, sid=family)
    await db.commit()
    _set_refresh_cookie(response, refresh_token)
    token = Token(
        access_token=access_token_str,
        user=UserSummary.model_validate(user),
        refresh_token=refresh_token,
    )
    return token


def _decode_saml_relay_state(relay_state: str) -> dict[str, Any]:
    if not relay_state:
        return {}
    try:
        decoded = base64.urlsafe_b64decode(relay_state.encode()).decode("utf-8")
        parsed = json.loads(decoded)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _saml_error_redirect(detail: str) -> RedirectResponse:
    encoded = base64.urlsafe_b64encode(detail.encode("utf-8")).decode().rstrip("=")
    target = f"{settings.effective_frontend_base_url}/login?reason=saml_error&detail={encoded}"
    return RedirectResponse(url=target, status_code=status.HTTP_303_SEE_OTHER)


def _decode_saml_redirect(relay_state: str) -> str | None:
    redirect = _decode_saml_relay_state(relay_state).get("redirect")
    if not isinstance(redirect, str):
        return None
    candidate = redirect.replace("\\", "/")
    parsed = urlparse(candidate)
    if (
        candidate.startswith("/")
        and not candidate.startswith("//")
        and not parsed.scheme
        and not parsed.netloc
    ):
        return candidate
    return None


@router.get("/sso/providers", response_model=list[SSOProviderSummary])
async def sso_providers(db: AsyncSession = Depends(get_db)) -> list[SSOProviderSummary]:
    config = await load_sso_config(db)
    if not config.enabled:
        return []
    return list_enabled_providers(config)


@router.get("/sso/config", response_model=SSOConfig)
async def get_sso_config(
    db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)
) -> SSOConfig:
    config = await load_sso_config(db)
    return SSOConfig(
        enabled=config.enabled,
        auto_create_users=config.auto_create_users,
        sync_roles_on_login=config.sync_roles_on_login,
        default_role=config.default_role,
        group_role_map=config.group_role_map,
        oidc_providers=[OIDCProviderConfig(**v) for v in config.oidc_providers.values()],
        saml_providers=[SAMLProviderConfig(**v) for v in config.saml_providers.values()],
    )


@router.put("/sso/config", response_model=SSOConfig)
async def update_sso_config(
    payload: SSOConfig,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
) -> SSOConfig:
    data = payload.model_dump(mode="json")
    result = await db.execute(select(AppSetting).where(AppSetting.key == "sso_config"))
    row = result.scalar_one_or_none()
    now = datetime.now(UTC)
    if row is None:
        row = AppSetting(key="sso_config", value=json.dumps(data), updated_at=now)
        db.add(row)
    else:
        row.value = json.dumps(data)
        row.updated_at = now
    await db.commit()
    await db.refresh(row)
    return payload


@router.get("/sso/oidc/authorize/{provider}")
async def oidc_authorize(
    provider: str, redirect_uri: str, db: AsyncSession = Depends(get_db)
) -> RedirectResponse:
    config = await load_sso_config(db)
    if not config.enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SSO not enabled")
    oidc = get_oidc_provider(provider, config)
    if not redirect_uri:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="redirect_uri is required"
        )
    authorize_url, state = build_oidc_authorize_url(oidc, redirect_uri)
    redirect = RedirectResponse(url=authorize_url, status_code=status.HTTP_303_SEE_OTHER)
    # Set on the redirect itself: a cookie set on the injected ``response`` is dropped when the
    # endpoint returns its own Response, which left the state unbound to the browser before.
    # Same SameSite rule as the refresh cookie, since the web app may call the API cross-origin.
    redirect.set_cookie(
        key="oidc_state",
        value=state,
        httponly=True,
        secure=settings.secure_cookies,
        samesite=_refresh_cookie_samesite(),
        path="/api/v1/auth",
        max_age=600,
    )
    return redirect


@router.get("/sso/saml/redirect/{provider}")
async def saml_redirect(provider: str, db: AsyncSession = Depends(get_db)) -> RedirectResponse:
    config = await load_sso_config(db)
    if not config.enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SSO not enabled")
    saml = get_saml_provider(provider, config)
    url = build_saml_redirect_url(saml)
    return RedirectResponse(url=url, status_code=status.HTTP_303_SEE_OTHER)


@router.post("/sso/oidc/exchange", response_model=Token)
async def oidc_exchange(
    payload: OIDCExchangeRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> Token:
    config = await load_sso_config(db)
    if not config.enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SSO not enabled")
    expected_state = request.cookies.get("oidc_state")
    if not verify_oidc_state(payload.state, expected_state):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or expired OIDC state"
        )
    response.delete_cookie("oidc_state", path="/api/v1/auth")
    oidc = get_oidc_provider(payload.provider, config)
    nonce, code_verifier = oidc_login_secrets(payload.state)
    claims = await exchange_oidc_code(
        oidc, payload.code, payload.redirect_uri, nonce=nonce, code_verifier=code_verifier
    )
    identity = claims_to_identity(oidc, claims)
    user = await upsert_external_user(
        db,
        provider_key=oidc.key,
        source="oidc",
        subject=identity["subject"],
        email=identity["email"],
        full_name=identity["full_name"],
        groups=identity["groups"],
        allow_auto_create=oidc.allow_auto_create,
        runtime=config,
        email_verified=identity["email_verified"],
    )
    return await _make_token_response(user, response, db, request)


@router.post("/sso/saml/login", response_model=Token)
async def saml_login(
    payload: SAMLAssertionRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> Token:
    config = await load_sso_config(db)
    if not config.enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SSO not enabled")
    saml = get_saml_provider(payload.provider, config)
    identity = parse_saml_response(saml, payload.saml_response)
    user = await upsert_external_user(
        db,
        provider_key=saml.key,
        source="saml",
        subject=identity["subject"],
        email=identity["email"],
        full_name=identity["full_name"],
        groups=identity["groups"],
        allow_auto_create=saml.allow_auto_create,
        runtime=config,
    )
    return await _make_token_response(user, response, db, request)


@router.post("/sso/saml/acs")
async def saml_acs(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    saml_response: str = Form(..., alias="SAMLResponse"),
    relay_state: str = Form(default="", alias="RelayState"),
) -> Response:
    config = await load_sso_config(db)
    if not config.enabled:
        return _saml_error_redirect("SSO not enabled")
    provider_key = _decode_saml_relay_state(relay_state).get("provider")
    if not provider_key:
        return _saml_error_redirect("Invalid SAML relay state")
    try:
        saml = get_saml_provider(provider_key, config)
    except HTTPException as exc:
        return _saml_error_redirect(str(exc.detail))
    try:
        identity = parse_saml_response(saml, saml_response)
        user = await upsert_external_user(
            db,
            provider_key=saml.key,
            source="saml",
            subject=identity["subject"],
            email=identity["email"],
            full_name=identity["full_name"],
            groups=identity["groups"],
            allow_auto_create=saml.allow_auto_create,
            runtime=config,
        )
    except HTTPException as exc:
        return _saml_error_redirect(str(exc.detail))
    refresh_token, family = _create_refresh_session(
        db, user, device_name(request.headers.get("user-agent"))
    )
    access_token_str = create_access_token(user.id, user.email, user.role, sid=family)
    await db.commit()
    _set_refresh_cookie(response, refresh_token)
    redirect_path = _decode_saml_redirect(relay_state) or "/"
    fragment = f"access_token={access_token_str}&refresh_token={refresh_token}"
    target = f"{settings.effective_frontend_base_url}{redirect_path}#{fragment}"
    return RedirectResponse(url=target, status_code=status.HTTP_303_SEE_OTHER)


@router.get("/bootstrap-status")
async def bootstrap_status(db: AsyncSession = Depends(get_db)) -> dict:
    result = await db.execute(select(func.count()).select_from(User))
    count = result.scalar() or 0
    return {"setup_needed": count == 0}


@router.post("/setup", response_model=Token, status_code=status.HTTP_201_CREATED)
async def setup_admin(
    payload: UserCreate, request: Request, response: Response, db: AsyncSession = Depends(get_db)
) -> Token:
    result = await db.execute(select(func.count()).select_from(User))
    count = result.scalar() or 0
    if count and count > 0:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Setup already complete")
    _require_password_rule(payload.password)
    user = User(
        email=payload.email.strip().lower(),
        password_hash=hash_password(payload.password),
        first_name=payload.first_name.strip(),
        last_name=payload.last_name.strip(),
        full_name=payload.full_name or f"{payload.first_name} {payload.last_name}".strip(),
        role="admin",
        is_active=True,
        is_admin=True,
        auth_source="local",
    )
    try:
        db.add(user)
        await db.commit()
        await db.refresh(user)
    except IntegrityError as exc:
        # Concurrent first-time setup: another request created the first admin first. Do not
        # sign this caller in as that account (it never proved the password); setup is done.
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Setup already complete"
        ) from exc
    return await _make_token_response(user, response, db, request)


@router.post("/login", response_model=Token)
async def login(
    payload: UserLogin, request: Request, response: Response, db: AsyncSession = Depends(get_db)
) -> Token:
    identifier = str(payload.email or "").strip().lower()
    address = request.client.host if request.client else None
    # Checked before the password, so guesses made while locked out learn nothing (ratelimit.py).
    await login_limit.check(identifier, address)
    result = await db.execute(select(User).where(func.lower(User.email) == identifier))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash or ""):
        await login_limit.record_failure(identifier, address)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    await login_limit.clear(identifier)
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")
    return await _make_token_response(user, response, db, request)


@router.post("/refresh", response_model=Token)
async def refresh_token(
    response: Response, request: Request, db: AsyncSession = Depends(get_db)
) -> Token:
    refresh_token = request.headers.get("X-Refresh-Token") or request.cookies.get("refresh_token")
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token missing"
        )
    token_hash = compute_refresh_token_hash(refresh_token)
    session = await db.get(UserSession, token_hash)
    if session is None:
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token"
        )
    now = datetime.now(UTC)
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < now:
        await db.delete(session)
        await db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired"
        )
    user = await db.get(User, session.user_id)
    if user is None or not user.is_active:
        await db.delete(session)
        await db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive"
        )
    # The old token keeps a short grace window; reusing it inside that window must not extend it.
    session.expires_at = min(
        expires_at, now + timedelta(seconds=settings.jwt_refresh_reuse_grace_seconds)
    )
    db.add(session)
    await db.commit()
    new_refresh, family = _create_refresh_session(db, user, after=session)
    new_token = create_access_token(user.id, user.email, user.role, sid=family)
    await db.commit()
    _set_refresh_cookie(response, new_refresh)
    result = Token(
        access_token=new_token, user=UserSummary.model_validate(user), refresh_token=new_refresh
    )
    return result


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response, request: Request, db: AsyncSession = Depends(get_db)
) -> Response:
    refresh_token = request.cookies.get("refresh_token") or request.headers.get("X-Refresh-Token")
    if refresh_token:
        token_hash = compute_refresh_token_hash(refresh_token)
        session = await db.get(UserSession, token_hash)
        if session is not None:
            # the whole device: its rotated rows too, and its access token from now on
            await sign_out_families(db, session.user_id, [session.family_id])
    _clear_refresh_cookie(response)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserSummary)
async def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.put("/me", response_model=UserSummary)
@viewer_allowed
async def update_me(
    payload: UserSelfUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    sso = str(current_user.auth_source or "local").strip().lower() in {"oidc", "saml"}
    new_password = str(payload.password or "").strip()
    normalized_email = None if payload.email is None else str(payload.email or "").strip().lower()
    changes_email = normalized_email is not None and normalized_email != current_user.email
    changes_name = bool(payload.first_name or payload.last_name or payload.full_name)
    if sso and (new_password or changes_email or changes_name):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Profile managed by your SSO provider"
        )
    if normalized_email is not None and not normalized_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is required")
    if (new_password or changes_email) and not verify_password(
        str(payload.current_password or ""), current_user.password_hash or ""
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Current password is incorrect"
        )
    if new_password:
        _require_password_rule(new_password)
    if changes_email:
        result = await db.execute(select(User).where(func.lower(User.email) == normalized_email))
        existing = result.scalar_one_or_none()
        if existing and existing.id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
            )
        current_user.email = normalized_email
    if changes_name:
        current_user.first_name = str(payload.first_name or "").strip() or current_user.first_name
        current_user.last_name = str(payload.last_name or "").strip() or current_user.last_name
        current_user.full_name = (
            payload.full_name or f"{current_user.first_name} {current_user.last_name}".strip()
        )
    if payload.preferred_language is not None:
        current_user.preferred_language = str(payload.preferred_language).strip().lower() or "en"
    if new_password:
        current_user.password_hash = hash_password(new_password)
        # Sign out every other device: whoever knew the old password may hold a refresh token.
        # The caller keeps working until its access token runs out, then signs in again.
        await _revoke_sessions(db, current_user.id)
    db.add(current_user)
    await db.commit()
    await db.refresh(current_user)
    return current_user


async def _revoke_sessions(db: AsyncSession, user_id: int) -> None:
    """End every refresh session of a user (a password change, a role or access change)."""
    await db.execute(delete(UserSession).where(UserSession.user_id == user_id))


async def _active_admins(db: AsyncSession) -> int:
    return (
        await db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.role == "admin", User.is_active.is_(True))
        )
    ) or 0


async def _keep_an_admin(db: AsyncSession, user: User, *, role: str | None, active: bool) -> None:
    """Refuse a change that would leave no active admin (nobody could manage users again)."""
    if user.role != "admin" or not user.is_active:
        return
    if role == "admin" and active:
        return
    if await _active_admins(db) <= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This is the last admin. Make someone else admin first.",
        )


@router.get("/users", response_model=list[UserSummary])
async def list_users(
    db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)
) -> list[User]:
    result = await db.execute(select(User).order_by(User.id))
    return [UserSummary.model_validate(u) for u in result.scalars().all()]


@router.post("/users", response_model=UserSummary, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreate, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)
) -> User:
    normalized_email = str(payload.email or "").strip().lower()
    if not normalized_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is required")
    result = await db.execute(select(User).where(func.lower(User.email) == normalized_email))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    _require_password_rule(payload.password)
    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        first_name=payload.first_name.strip(),
        last_name=payload.last_name.strip(),
        full_name=payload.full_name or f"{payload.first_name} {payload.last_name}".strip(),
        role=payload.role,
        is_active=payload.is_active,
        is_admin=payload.role == "admin",
        auth_source="local",
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@router.get("/users/{user_id}", response_model=UserSummary)
async def get_user(
    user_id: int, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)
) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


@router.put("/users/{user_id}", response_model=UserSummary)
async def update_user(
    user_id: int,
    payload: UserUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if payload.password:
        _require_password_rule(payload.password)
    if payload.email is not None:
        normalized = str(payload.email).strip().lower()
        if not normalized:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is required")
        result = await db.execute(
            select(User).where(func.lower(User.email) == normalized, User.id != user_id)
        )
        if result.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
            )
        user.email = normalized
    await _keep_an_admin(
        db,
        user,
        role=payload.role if payload.role is not None else user.role,
        active=payload.is_active if payload.is_active is not None else user.is_active,
    )
    if payload.password is not None and payload.password:
        user.password_hash = hash_password(payload.password)
        await _revoke_sessions(db, user.id)
    if payload.is_active is False:
        await _revoke_sessions(db, user.id)
    if payload.first_name is not None:
        user.first_name = payload.first_name.strip()
    if payload.last_name is not None:
        user.last_name = payload.last_name.strip()
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.role is not None:
        user.role = payload.role
        user.is_admin = payload.role == "admin"
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.preferred_language is not None:
        user.preferred_language = str(payload.preferred_language).strip().lower() or "en"
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: int, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)
) -> None:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    await _keep_an_admin(db, user, role=None, active=False)
    await db.delete(user)
    await db.commit()


# --- Invite and password reset links -------------------------------------------------------------
#
# Stagewire sends no email, so an admin makes a one-time link and passes it on (chat, SMS, mail
# from their own client). An invite creates a local account for the invited email; a reset sets a
# new password on an existing local account. See ``UserInvite`` for how the token is stored.

INVITE_TTL = timedelta(days=7)
RESET_TTL = timedelta(days=1)


def _aware(value: datetime) -> datetime:
    # SQLite (the test suite) hands back naive datetimes; Postgres keeps the zone.
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


async def _new_link(
    db: AsyncSession,
    *,
    purpose: str,
    email: str,
    role: str,
    user_id: int | None,
    created_by: int | None,
    ttl: timedelta,
) -> InviteLink:
    # An unused link for the same purpose and person is replaced, so only the newest link works
    # and the list never shows two for one person.
    old = select(UserInvite).where(UserInvite.purpose == purpose, UserInvite.used_at.is_(None))
    old = (
        old.where(UserInvite.user_id == user_id)
        if user_id
        else old.where(func.lower(UserInvite.email) == email)
    )
    for row in (await db.execute(old)).scalars().all():
        await db.delete(row)
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    row = UserInvite(
        token_hash=compute_refresh_token_hash(token),
        purpose=purpose,
        email=email,
        role=role,
        user_id=user_id,
        # API keys act as a synthetic user with id 0, which is not a row
        created_by=created_by or None,
        expires_at=now + ttl,
        created_at=now,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return InviteLink(**InviteOut.model_validate(row).model_dump(), token=token)


async def _live_link(db: AsyncSession, token: str) -> UserInvite:
    """The unused, unexpired link for ``token``; one answer for every kind of bad link."""
    row = await db.scalar(
        select(UserInvite).where(UserInvite.token_hash == compute_refresh_token_hash(token))
    )
    if row is None or row.used_at is not None or _aware(row.expires_at) < datetime.now(UTC):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This link is not valid any more. Ask your admin for a new one.",
        )
    return row


@router.get("/invites", response_model=list[InviteOut])
async def list_invites(
    db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)
) -> list[InviteOut]:
    """Links not used yet and not expired, newest first. Expired and used rows are cleared here."""
    now = datetime.now(UTC)
    rows = (await db.execute(select(UserInvite).order_by(UserInvite.created_at.desc()))).scalars()
    live: list[InviteOut] = []
    stale = False
    for row in rows.all():
        if row.used_at is not None or _aware(row.expires_at) < now:
            await db.delete(row)
            stale = True
        else:
            live.append(InviteOut.model_validate(row))
    if stale:
        await db.commit()
    return live


@router.post("/invites", response_model=InviteLink, status_code=status.HTTP_201_CREATED)
async def create_invite(
    payload: InviteCreate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
) -> InviteLink:
    email = str(payload.email or "").strip().lower()
    if not email or "@" not in email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is required")
    if await db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    return await _new_link(
        db,
        purpose="invite",
        email=email,
        role=payload.role,
        user_id=None,
        created_by=admin.id,
        ttl=INVITE_TTL,
    )


@router.post(
    "/users/{user_id}/reset-link", response_model=InviteLink, status_code=status.HTTP_201_CREATED
)
async def create_reset_link(
    user_id: int, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)
) -> InviteLink:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if str(user.auth_source or "local").lower() in {"oidc", "saml"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This account signs in with SSO; its password is set there",
        )
    return await _new_link(
        db,
        purpose="reset",
        email=user.email,
        role=user.role,
        user_id=user.id,
        created_by=admin.id,
        ttl=RESET_TTL,
    )


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invite(
    invite_id: uuid.UUID, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)
) -> None:
    row = await db.get(UserInvite, invite_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    await db.delete(row)
    await db.commit()


@router.get("/invites/lookup", response_model=InviteLookup)
async def lookup_invite(token: str, db: AsyncSession = Depends(get_db)) -> InviteLookup:
    """Public: what the link page shows (whose link, invite or reset) before a password is set."""
    row = await _live_link(db, token)
    return InviteLookup(purpose=row.purpose, email=row.email, expires_at=row.expires_at)


@router.post("/invites/accept", response_model=Token)
async def accept_invite(
    payload: InviteAccept, request: Request, response: Response, db: AsyncSession = Depends(get_db)
) -> Token:
    """Public: use a link. Sets the password, marks the link used and signs the person in."""
    row = await _live_link(db, payload.token)
    _require_password_rule(payload.password)
    now = datetime.now(UTC)
    # Claim the link before using it: of two requests with the same link at the same moment only
    # one sees it unused, so a link sets one password once.
    claimed = await db.execute(
        update(UserInvite)
        .where(UserInvite.id == row.id, UserInvite.used_at.is_(None))
        .values(used_at=now)
    )
    if claimed.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This link is not valid any more. Ask your admin for a new one.",
        )
    if row.purpose == "reset":
        user = await db.get(User, row.user_id) if row.user_id else None
        if user is None or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This link is not valid any more. Ask your admin for a new one.",
            )
        user.password_hash = hash_password(payload.password)
        # Whoever had the old password may hold a refresh token: sign out every device.
        await _revoke_sessions(db, user.id)
        await login_limit.clear(user.email)
    else:
        if await db.scalar(select(User.id).where(func.lower(User.email) == row.email.lower())):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
            )
        first = payload.first_name.strip()
        last = payload.last_name.strip()
        user = User(
            email=row.email.lower(),
            password_hash=hash_password(payload.password),
            first_name=first,
            last_name=last,
            full_name=f"{first} {last}".strip() or row.email,
            role=row.role,
            is_active=True,
            is_admin=row.role == "admin",
            auth_source="local",
        )
        db.add(user)
    row.used_at = now
    try:
        await db.commit()
    except IntegrityError as exc:
        # The same email was registered between the check and the commit.
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
        ) from exc
    await db.refresh(user)
    return await _make_token_response(user, response, db, request)


@router.get("/roles")
async def list_roles(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    result = await db.execute(select(Role).order_by(Role.id))
    return [
        {"id": r.id, "name": r.name, "display_name": r.display_name, "permissions": r.permissions}
        for r in result.scalars().all()
    ]


@router.post("/roles", status_code=status.HTTP_201_CREATED)
async def create_role(
    payload: RoleCreate, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)
):
    role = Role(
        name=payload.name,
        display_name=payload.display_name,
        permissions=json.dumps(payload.permissions or []),
    )
    db.add(role)
    await db.commit()
    await db.refresh(role)
    return {
        "id": role.id,
        "name": role.name,
        "display_name": role.display_name,
        "permissions": role.permissions,
    }


@router.get("/users/{user_id}/roles")
async def list_user_roles(
    user_id: int, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)
):
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return [{"id": r.id, "name": r.name} for r in user.roles]


@router.post("/users/{user_id}/roles", status_code=status.HTTP_201_CREATED)
async def assign_role_to_user(
    user_id: int,
    payload: RoleAssign,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    role = await db.get(Role, payload.role_id)
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found")
    result = await db.execute(
        select(UserRole).where(UserRole.user_id == user_id, UserRole.role_id == role.id)
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User already has role")
    ur = UserRole(user_id=user_id, role_id=role.id, is_active=True)
    db.add(ur)
    await db.commit()
    return {"id": role.id, "name": role.name}


@router.delete("/users/{user_id}/roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_role_from_user(
    user_id: int, role_id: int, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)
) -> None:
    result = await db.execute(
        select(UserRole).where(UserRole.user_id == user_id, UserRole.role_id == role_id)
    )
    ur = result.scalar_one_or_none()
    if ur is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Role assignment not found"
        )
    await db.delete(ur)
    await db.commit()


@router.get("/api-keys", response_model=list[APIKeyOut])
async def list_api_keys(db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    result = await db.execute(select(APIKey).where(APIKey.is_active.is_(True)).order_by(APIKey.id))
    return [APIKeyOut.model_validate(k) for k in result.scalars().all()]


@router.post("/api-keys", response_model=APIKeyOut, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    payload: APIKeyCreate, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)
):
    api_lookup = hash_api_key_lookup(payload.raw_key)
    api_hash = hash_api_key(payload.raw_key)
    ak = APIKey(
        name=payload.name,
        api_key_lookup=api_lookup,
        api_key_hash=api_hash,
        is_active=True,
        is_admin=payload.is_admin,
    )
    db.add(ak)
    await db.commit()
    await db.refresh(ak)
    return ak


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_api_key(
    key_id: int, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)
) -> None:
    ak = await db.get(APIKey, key_id)
    if ak is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    ak.is_active = False
    db.add(ak)
    await db.commit()
