from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The development default. Anyone who knows it can mint an admin token, so production refuses it.
DEV_JWT_SECRET = "dev-insecure-jwt-secret-change-me-please-rotate-in-prod-8f3a"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_prefix="",
    )

    app_name: str = "Stagewire API"
    # The release this build is (the release tag, e.g. stagewire-v1.27.0). The release image sets it
    # at build time (APP_VERSION build argument); a local run says "dev". Shown in the app's user
    # menu and by /health/live, so a self-hoster can tell which version they run.
    app_version: str = "dev"
    app_env: str = "development"
    # Log level for Stagewire's own loggers (DEBUG, INFO, WARNING, ...). See core/logging.py.
    log_level: str = "INFO"
    app_host: str = "0.0.0.0"
    app_port: int = 8010

    # Echo SQL to the logs. Off by default; enable for local debugging only
    # (it is very noisy in the container logs otherwise).
    sql_echo: bool = False

    database_url: str = "postgresql+asyncpg://stagewire:stagewire@localhost:5433/stagewire"
    redis_url: str = "redis://localhost:6380/0"

    cors_origins: str = "http://localhost:9010"

    stockwire_api_base_url: str = "https://rental-api.sj-tech.se"
    stockwire_api_token: str | None = None

    # --- NetBox IPAM/DCIM integration (optional) ---
    # These are only fallbacks; the real values live (encrypted) in the
    # ``netbox_integration`` AppSetting row, edited from the Settings page.
    netbox_api_base_url: str = ""
    netbox_api_token: str | None = None

    # --- Uploaded files (stage plot element images) ---
    # Directory the API stores uploaded files in. Serve it at /static via a
    # StaticFiles mount. In the container this is backed by a persistent volume.
    upload_dir: str = "/app/uploads"
    # Max upload size in bytes (default 5 MB).
    max_upload_bytes: int = 5 * 1024 * 1024
    # Max fixture import (CSV or MVR) in bytes. MVR files carry every GDTF of the rig, 3D models
    # included, so this is far above the image limit (default 512 MB).
    max_fixture_import_bytes: int = 512 * 1024 * 1024
    # Most the API reads of any other request body (JSON). Uploads (endpoints with a file) may send
    # up to MAX_FIXTURE_IMPORT_BYTES. See core/body_limit.py (default 8 MB).
    max_request_bytes: int = 8 * 1024 * 1024
    # Allowed image extensions (used for the generated filename only).
    upload_extensions: list[str] = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"]

    # --- Auth / JWT ---
    # Signs every login, crew share link and SSO state, and derives the key the stored integration
    # secrets are encrypted with. Production refuses to start on the default (see below).
    jwt_secret_key: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_access_expire_minutes: int = 60
    jwt_refresh_expire_days: int = 30
    # How long a rotated refresh token keeps working: covers a phone suspended mid-refresh that
    # never stored the new cookie, and two tabs refreshing at once.
    jwt_refresh_reuse_grace_seconds: int = 120
    # Day-of-show share tokens (minted by a logged-in user, consumed without login).
    # Default 1 day; 0 means the token never expires.
    share_token_ttl_minutes: int = 1440
    # Also limit failed sign-ins per client address (LOGIN_ADDRESS_MAX_FAILURES in the window), on
    # top of the per-account limit. Only turn it on where the API sees the real client address:
    # behind a proxy that sets X-Forwarded-For, with uvicorn trusting it (FORWARDED_ALLOW_IPS), as
    # the bundled deploy/docker-compose.yml does. Otherwise every sign-in shares the proxy's
    # address and one person's typos would lock the whole crew out.
    login_limit_per_address: bool = False
    login_address_max_failures: int = 30
    # Where a Link that is older than this server is sent to get a new one (sync.ready tells Link).
    link_download_url: str = "https://github.com/sj-tech-sweden/stagewire/releases/latest"

    # Where the SPA lives; used for SAML/SSO post-login redirects.
    effective_frontend_base_url: str = "http://localhost:9010"

    # --- SSO (OIDC + SAML) ---
    # Single OIDC provider (env-driven; mirror stockwire-rental's model).
    oidc_enabled: bool = False
    oidc_key: str = "oidc"
    oidc_display_name: str = "Single Sign-On"
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    oidc_authorization_endpoint: str = ""
    oidc_token_endpoint: str = ""
    oidc_jwks_uri: str = ""
    oidc_scopes: str = "openid email profile"
    oidc_email_claim: str = "email"
    oidc_name_claim: str = "name"
    oidc_subject_claim: str = "sub"
    oidc_group_claim: str = "groups"
    oidc_allow_auto_create: bool = True

    # Single SAML provider.
    saml_enabled: bool = False
    saml_key: str = "saml"
    saml_display_name: str = "Single Sign-On (SAML)"
    saml_idp_entity_id: str = ""
    saml_idp_sso_url: str = ""
    saml_idp_x509_cert: str = ""
    saml_sp_entity_id: str = ""
    saml_acs_url: str = ""
    saml_email_attribute: str = "email"
    saml_name_attribute: str = "name"
    saml_subject_attribute: str = "subject"
    saml_group_attribute: str = "groups"
    saml_allow_auto_create: bool = True

    # Global SSO behaviour.
    sso_enabled: bool = False
    sso_auto_create_users: bool = True
    sso_sync_roles_on_login: bool = True
    sso_default_role: str = "viewer"
    # Mapping of IdP group name -> stagewire role, comma-separated "group:role".
    sso_group_role_map: str = ""

    @property
    def sso_group_role_map_dict(self) -> dict[str, str]:
        result: dict[str, str] = {}
        for pair in (self.sso_group_role_map or "").split(","):
            if ":" not in pair:
                continue
            group, role = pair.split(":", 1)
            group = group.strip()
            role = role.strip()
            if group and role:
                result[group] = role
        return result

    @property
    def secure_cookies(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def cors_origins_list(self) -> list[str]:
        raw = (self.cors_origins or "").strip()
        if not raw:
            return []
        if raw.startswith("["):
            import json

            return [str(item) for item in json.loads(raw)]
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @field_validator("database_url")
    @classmethod
    def _require_async_driver(cls, v: str) -> str:
        # CloudNativePG (and most operators) hand out a bare `postgresql://` URI.
        # SQLAlchemy's asyncio engine needs a genuinely async DBAPI, so rewrite the
        # scheme to the psycopg3 dialect. psycopg2 (sync) is rejected.
        if v.startswith("sqlite") and "+aiosqlite" not in v:
            v = v.replace("sqlite", "sqlite+aiosqlite", 1)
        scheme = v.split(":", 1)[0]
        if scheme in ("postgresql", "postgres"):
            v = v.replace(scheme, "postgresql+psycopg", 1)
        elif scheme == "postgresql+psycopg2":
            v = v.replace("postgresql+psycopg2", "postgresql+psycopg", 1)
        return v

    @model_validator(mode="after")
    def _refuse_dev_secret_in_production(self) -> "Settings":
        # Like PASSWORD_PEPPER / API_KEY_PEPPER, which already refuse to run without a value in
        # production: a forgotten JWT_SECRET_KEY must stop the deploy, not quietly let anyone who
        # has read this file sign in as admin.
        if self.is_production and (
            self.jwt_secret_key == DEV_JWT_SECRET or len(self.jwt_secret_key) < 32
        ):
            raise ValueError(
                "JWT_SECRET_KEY must be set to a random value of at least 32 characters "
                "when APP_ENV=production"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
