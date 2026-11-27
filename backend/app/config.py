from __future__ import annotations

from datetime import timedelta
import os
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
# python-dotenv correctly preserves deployment environment variables, but an
# inherited empty Mongo URI must not mask the configured project value while
# DEMO_MODE is disabled. Non-empty process values continue to take precedence.
if os.getenv("MONGODB_URI") == "":
    os.environ.pop("MONGODB_URI", None)
load_dotenv(PROJECT_ROOT / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_path(name: str, default: Path) -> Path:
    value = Path(os.getenv(name, str(default)))
    return value if value.is_absolute() else PROJECT_ROOT / value


class Config:
    # ``SECRET_KEY`` is the public configuration name.  Keep the historical
    # FLASK_SECRET_KEY alias so existing deployments continue to work.
    SECRET_KEY = os.getenv("SECRET_KEY") or os.getenv("FLASK_SECRET_KEY") or "development-only-change-me"
    DEBUG = env_bool("FLASK_DEBUG", False)
    ENVIRONMENT = os.getenv("FLASK_ENV", "development").strip().lower()
    PORT = int(os.getenv("PORT", "5005"))
    TESTING = False
    MONGODB_URI = os.getenv("MONGODB_URI", "")
    MONGODB_DATABASE = os.getenv("MONGODB_DATABASE", "moneda")
    # Startup retries are bounded and only used for transient DNS/network
    # failures. Permanent URI and authentication errors fail immediately.
    MONGODB_STARTUP_MAX_ATTEMPTS = max(1, int(os.getenv("MONGODB_STARTUP_MAX_ATTEMPTS", "3")))
    MONGODB_STARTUP_BACKOFF_SECONDS = max(0.0, float(os.getenv("MONGODB_STARTUP_BACKOFF_SECONDS", "1.0")))
    # Memory storage is an explicit demo-only choice. Missing MongoDB
    # configuration must never silently turn a normal environment into demo.
    DEMO_MODE = env_bool("DEMO_MODE", False)
    # JSON is bootstrap input. Production MongoDB is the runtime authority and
    # is never silently reseeded during a web-process restart.
    AUTO_SEED = env_bool("AUTO_SEED", False)
    DEV_AUTH_BYPASS = env_bool("DEV_AUTH_BYPASS", False)
    ALLOWED_SIGNUP_EMAIL_DOMAINS = tuple(
        part.strip().lower() for part in os.getenv(
            "ALLOWED_SIGNUP_EMAIL_DOMAINS", "monedatechnologies.com,chemo.in",
        ).split(",") if part.strip()
    )
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_PATH = "/"
    SESSION_COOKIE_DOMAIN = os.getenv("SESSION_COOKIE_DOMAIN") or None
    SESSION_COOKIE_NAME = "session"
    # Production sessions are always Secure, even if an old copied .env still
    # contains SESSION_COOKIE_SECURE=false. HTTP is available only through the
    # separately gated, loopback-only development exception.
    SESSION_COOKIE_SECURE = (
        True if ENVIRONMENT not in {"development", "dev", "test"}
        else env_bool("SESSION_COOKIE_SECURE", False)
    )
    LOCAL_HTTP_LOGIN_ENABLED = env_bool("LOCAL_HTTP_LOGIN_ENABLED", False)
    SESSION_REFRESH_EACH_REQUEST = True
    AUTH_SESSION_LIFETIME_DAYS = max(1, int(os.getenv("AUTH_SESSION_LIFETIME_DAYS", "30")))
    PERMANENT_SESSION_LIFETIME = timedelta(days=AUTH_SESSION_LIFETIME_DAYS)
    # New users can require administrator approval for every browser device;
    # deployments may retain the existing behavior with any_authorized_device.
    DEVICE_ACCESS_MODE = os.getenv("DEVICE_ACCESS_MODE", "approved_devices_only").strip().lower()
    DEVICE_COOKIE_NAME = os.getenv("DEVICE_COOKIE_NAME", "moneda_device")
    DEVICE_COOKIE_MAX_AGE = max(60, int(os.getenv("DEVICE_COOKIE_MAX_AGE", str(60 * 60 * 24 * 365))))
    DEVICE_ONLINE_WINDOW_SECONDS = max(60, int(os.getenv("DEVICE_ONLINE_WINDOW_SECONDS", "300")))
    DEVICE_RECENT_WINDOW_SECONDS = max(DEVICE_ONLINE_WINDOW_SECONDS, int(os.getenv("DEVICE_RECENT_WINDOW_SECONDS", "1800")))
    DEVICE_ACTIVITY_WRITE_INTERVAL_SECONDS = max(30, int(os.getenv("DEVICE_ACTIVITY_WRITE_INTERVAL_SECONDS", "60")))
    # Device location is approximate network geolocation only. Forwarded
    # headers are honored only when the direct peer is explicitly trusted.
    TRUSTED_PROXY_IPS = os.getenv("TRUSTED_PROXY_IPS", "")
    TRUSTED_PROXY_HOPS = int(os.getenv("TRUSTED_PROXY_HOPS", "0"))
    TRUSTED_PROXY_PROTO_HOPS = int(os.getenv("TRUSTED_PROXY_PROTO_HOPS", "0"))
    TRUSTED_PROXY_USE_X_REAL_IP = env_bool("TRUSTED_PROXY_USE_X_REAL_IP", False)
    CLOUDFLARE_PROXY_IPS = os.getenv("CLOUDFLARE_PROXY_IPS", "")
    LOGIN_LOCATION_POLICY_VERSION = "2026-11-27"
    LOGIN_GPS_MAX_AGE_SECONDS = 120
    LOGIN_GPS_MAX_ACCURACY_METERS = 1000
    LOGIN_LOCATION_RETENTION_DAYS = max(1, min(365, int(os.getenv("LOGIN_LOCATION_RETENTION_DAYS", "90"))))
    GPS_REVERSE_GEOCODER_URL = os.getenv("GPS_REVERSE_GEOCODER_URL", "")
    LOGIN_SECURITY_EMAIL_ASYNC = env_bool("LOGIN_SECURITY_EMAIL_ASYNC", True)
    IP_GEO_PROVIDER = os.getenv("IP_GEO_PROVIDER", "ipinfo").strip().lower()
    IP_GEO_DATABASE_PATH = os.getenv("IP_GEO_DATABASE_PATH", "")
    IP_GEO_API_KEY = os.getenv("IP_GEO_API_KEY", "")
    IP_GEO_CACHE_SECONDS = max(0, int(os.getenv("IP_GEO_CACHE_SECONDS", "86400")))
    SUPERADMIN_EMERGENCY_ACCESS_ENABLED = env_bool("SUPERADMIN_EMERGENCY_ACCESS_ENABLED", False)
    SUPERADMIN_EMERGENCY_KEY = os.getenv("SUPERADMIN_EMERGENCY_KEY", "")
    SUPERADMIN_EMERGENCY_KEY_HASH = os.getenv("SUPERADMIN_EMERGENCY_KEY_HASH", "")
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024
    JSON_SORT_KEYS = False
    FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:3005")
    APP_BASE_URL = os.getenv("APP_BASE_URL", "http://localhost:3005")
    DATA_DIRECTORY = env_path("DATA_DIRECTORY", PROJECT_ROOT / "data")
    PDF_DIRECTORY = env_path("PDF_DIRECTORY", PROJECT_ROOT / "generated" / "quotations")
    # ReportLab is the single quotation renderer used by preview, download,
    # print, and email attachments.
    PDF_RENDERER = "reportlab"
    UPLOAD_DIRECTORY = env_path("UPLOAD_DIRECTORY", PROJECT_ROOT / "uploads")
    MAIL_TEST_TO = os.getenv("MAIL_TEST_TO", "")
    # Zoho Mail API OAuth.  These values are server-side only; never expose
    # client secret or refresh token through the public configuration API.
    ZOHO_CLIENT_ID = os.getenv("ZOHO_CLIENT_ID", "")
    ZOHO_CLIENT_SECRET = os.getenv("ZOHO_CLIENT_SECRET", "")
    ZOHO_REFRESH_TOKEN = os.getenv("ZOHO_REFRESH_TOKEN", "")
    ZOHO_ACCOUNT_ID = os.getenv("ZOHO_ACCOUNT_ID", "")
    ZOHO_ACCOUNTS_BASE_URL = os.getenv("ZOHO_ACCOUNTS_BASE_URL", "https://accounts.zoho.in")
    ZOHO_OAUTH_REDIRECT_URI = os.getenv("ZOHO_OAUTH_REDIRECT_URI", "http://localhost:5005/api/v1/integrations/zoho/callback")
    ZOHO_WORKDRIVE_OAUTH_REDIRECT_URI = os.getenv(
        "ZOHO_WORKDRIVE_OAUTH_REDIRECT_URI",
        "http://localhost:5005/api/v1/integrations",
    )
    ZOHO_MAIL_API_BASE_URL = os.getenv("ZOHO_MAIL_API_BASE_URL", "")
    ZOHO_FROM_ADDRESS = os.getenv("ZOHO_FROM_ADDRESS", "business@monedatechnologies.com")
    # Zoho WorkDrive is an optional, server-side synchronization destination
    # for profile assets. Local files remain authoritative when disabled or
    # temporarily unavailable.
    ZOHO_WORKDRIVE_ENABLED = env_bool("ZOHO_WORKDRIVE_ENABLED", False)
    # WorkDrive can use the existing Moneda Technologies OAuth client.  A
    # dedicated client remains supported when explicitly configured.
    ZOHO_WORKDRIVE_CLIENT_ID = os.getenv("ZOHO_WORKDRIVE_CLIENT_ID", "") or ZOHO_CLIENT_ID
    ZOHO_WORKDRIVE_CLIENT_SECRET = os.getenv("ZOHO_WORKDRIVE_CLIENT_SECRET", "") or ZOHO_CLIENT_SECRET
    ZOHO_WORKDRIVE_REFRESH_TOKEN = os.getenv("ZOHO_WORKDRIVE_REFRESH_TOKEN", "")
    ZOHO_WORKDRIVE_ROOT_FOLDER_ID = os.getenv("ZOHO_WORKDRIVE_ROOT_FOLDER_ID", "")
    # Optional persisted/configured sibling of Users for customer assets. When
    # absent, WorkDriveService idempotently discovers/creates Companies under
    # the configured Team Folder root and persists the returned ID per asset.
    ZOHO_WORKDRIVE_COMPANIES_ROOT_FOLDER_ID = os.getenv("ZOHO_WORKDRIVE_COMPANIES_ROOT_FOLDER_ID", "")
    ZOHO_WORKDRIVE_TEAM_FOLDER_ID = os.getenv("ZOHO_WORKDRIVE_TEAM_FOLDER_ID", "")
    ZOHO_WORKDRIVE_API_BASE_URL = os.getenv("ZOHO_WORKDRIVE_API_BASE_URL", "https://www.zohoapis.in/workdrive/api/v1")
    ZOHO_WORKDRIVE_ACCOUNT_REGION = os.getenv("ZOHO_WORKDRIVE_ACCOUNT_REGION", "in").strip().lower()
    ZOHO_WORKDRIVE_TIMEOUT_SECONDS = max(2.0, float(os.getenv("ZOHO_WORKDRIVE_TIMEOUT_SECONDS", "8")))
    # Sender identities are aliases on the single Zoho OAuth mailbox. Keep the
    # purpose mapping here so application workflows never hardcode addresses.
    MAIL_OTP_FROM = os.getenv("MAIL_OTP_FROM", "otp@monedatechnologies.com")
    MAIL_OTP_FROM_NAME = os.getenv("MAIL_OTP_FROM_NAME", "Moneda OTP")
    MAIL_QUOTATION_FROM = os.getenv("MAIL_QUOTATION_FROM", "quotations@monedatechnologies.com")
    MAIL_QUOTATION_FROM_NAME = os.getenv("MAIL_QUOTATION_FROM_NAME", "Moneda Quotations")
    MAIL_ORDER_FROM = os.getenv("MAIL_ORDER_FROM", "orders@monedatechnologies.com")
    MAIL_ORDER_FROM_NAME = os.getenv("MAIL_ORDER_FROM_NAME", "Moneda Orders")
    MAIL_GENERAL_FROM = os.getenv("MAIL_GENERAL_FROM", ZOHO_FROM_ADDRESS)
    MAIL_GENERAL_FROM_NAME = os.getenv("MAIL_GENERAL_FROM_NAME", "Moneda Technologies")
    MAIL_CUSTOMER_CC_BUSINESS = os.getenv("MAIL_CUSTOMER_CC_BUSINESS", "business@monedatechnologies.com")
    MAIL_CUSTOMER_CC_VBHUTA = os.getenv("MAIL_CUSTOMER_CC_VBHUTA", "vbhuta@monedatechnologies.com")
    MAIL_CUSTOMER_CC_VBHUTA_ENABLED = env_bool("MAIL_CUSTOMER_CC_VBHUTA_ENABLED", False)
    MAIL_CUSTOMER_CC_ADMIN = os.getenv("MAIL_CUSTOMER_CC_ADMIN", "admin@monedatechnologies.com")
    MAIL_CUSTOMER_CC_ADMIN_ENABLED = env_bool("MAIL_CUSTOMER_CC_ADMIN_ENABLED", False)
    MAIL_CUSTOMER_BCC_OPERATIONS = os.getenv("MAIL_CUSTOMER_BCC_OPERATIONS", "operations@chemo.in")
    MAIL_CUSTOMER_BCC_OPERATIONS_ENABLED = env_bool("MAIL_CUSTOMER_BCC_OPERATIONS_ENABLED", True)
    # A stable, deployment-only key is preferred. SECRET_KEY is the secure
    # backwards-compatible fallback so existing deployments can connect.
    INTEGRATION_ENCRYPTION_KEY = os.getenv("INTEGRATION_ENCRYPTION_KEY") or SECRET_KEY
    EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "zoho_mail_api")
    EXCHANGE_RATE_PROVIDER = os.getenv("EXCHANGE_RATE_PROVIDER", "frankfurter")
    EXCHANGE_RATE_API_KEY = os.getenv("EXCHANGE_RATE_API_KEY", "")
    EXCHANGE_RATE_CACHE_SECONDS = int(os.getenv("EXCHANGE_RATE_CACHE_SECONDS", "21600"))
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    WHATSAPP_ENABLED = env_bool("WHATSAPP_ENABLED", False)


class TestConfig(Config):
    TESTING = True
    DEMO_MODE = True
    AUTO_SEED = True
    # Tests must never inherit or mutate a developer/production MongoDB.
    MONGODB_URI = ""
    MONGODB_DATABASE = "moneda-test-memory"
    RATELIMIT_STORAGE_URI = "memory://"
    DEV_AUTH_BYPASS = True
    SECRET_KEY = "test-secret-key"
    ZOHO_WORKDRIVE_ENABLED = False
    ZOHO_WORKDRIVE_REFRESH_TOKEN = ""
    ZOHO_WORKDRIVE_ROOT_FOLDER_ID = ""
    ZOHO_WORKDRIVE_COMPANIES_ROOT_FOLDER_ID = ""
    DEVICE_ACCESS_MODE = "any_authorized_device"
    TRUSTED_PROXY_IPS = ""
    TRUSTED_PROXY_HOPS = 0
    TRUSTED_PROXY_PROTO_HOPS = 0
    TRUSTED_PROXY_USE_X_REAL_IP = False
    CLOUDFLARE_PROXY_IPS = ""
    LOGIN_SECURITY_EMAIL_ASYNC = False
