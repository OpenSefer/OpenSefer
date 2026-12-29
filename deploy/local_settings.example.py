# OpenSefer operator settings TEMPLATE (PNSFR-9, decision D4).
#
# This file is committed as a template only. To use it, copy it
# to deploy/local_settings.py (gitignored) and supply every
# secret through the environment (deploy/.env, see
# deploy/.env.example):
#
#     cp deploy/local_settings.example.py deploy/local_settings.py
#
# sefaria/settings.py loads deploy/local_settings.py first and
# falls back to the legacy sefaria/local_settings.py location;
# when both exist the deploy file wins and startup warns.
#
# Rules this template follows:
#   * OpenSefer blocks and environment variable names only. No
#     secret value is committed, here or anywhere else in the fork.
#   * Secrets come from the environment only. A required secret
#     that is missing or empty raises at import time (fail closed)
#     instead of booting with a placeholder.
#   * DEBUG comes from the environment and defaults to false.
#   * Unused upstream integration settings (CRM, donor webhooks,
#     analytics, Strapi, Varnish, Cloudflare, ...) are dropped, not
#     copied. A name is kept only when upstream code imports it
#     directly or reads it without a default; kept integration
#     names carry disabled (empty/None/False) values.
#   * The Library Assistant is out of this fork (decision D1): no
#     assistant patches, prompts, or service settings are carried.
#     The two CHATBOT_* names below exist only because
#     reader/views.py imports them from settings; both are empty,
#     which points at no chatbot service. The widget itself is
#     gated off in code (see DIVERGENCE.md).
#
# Derived from the layer's deploy/local-settings-additions.py
# blocks (public host, search URL, template precedence, PDF
# store) plus the fork's settings shape. The old
# STATICFILES_DIRS shadowing block is gone: brand files are tracked
# at their real paths and the theme lives in static/otzar/, which
# upstream's STATICFILES_DIRS already serves.

import os
from datetime import timedelta
from pathlib import Path

from sefaria import settings as _sefaria_settings

# The loader registers this file as sefaria.local_settings.
# __file__ sits in deploy/ (or sefaria/ for the legacy location);
# either way its parent is the repo root (/app in the compose
# stack).
_REPO_ROOT = Path(__file__).resolve().parent.parent


def _required_env(name):
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(
            f"{name} is not set. OpenSefer operator settings read "
            "secrets from the environment only and fail closed; "
            f"set {name} in the deployment environment (see "
            "deploy/docker-compose.otzar.yml and RUNBOOK.md)."
        )
    return value


def _env_bool(name, default=False):
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


# --- Core -----------------------------------------------------------------

DEBUG = _env_bool("DEBUG", default=False)
OFFLINE = False
DOWN_FOR_MAINTENANCE = False
MAINTENANCE_MESSAGE = ""

SECRET_KEY = _required_env("SECRET_KEY")
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(days=1),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=90),
    "ROTATE_REFRESH_TOKENS": True,
    "SIGNING_KEY": _required_env("JWT_SIGNING_KEY"),
}

# The one indispensable line: selects the OpenSefer site package
# (site settings, URLs, categories) through sefaria/site/.
SITE_PACKAGE = "sites.otzar"

_PUBLIC_HOST = os.environ.get("OTZAR_PUBLIC_HOST", "otzar.rabbihecht.com")
_PUBLIC_URL = (os.environ.get("OTZAR_PUBLIC_URL") or f"https://{_PUBLIC_HOST}").rstrip("/")

ALLOWED_HOSTS = [
    "127.0.0.1",
    "0.0.0.0",
    "[::1]",
    "localhost",
    "voices.localhost",
    "web",
    _PUBLIC_HOST,
]
CSRF_TRUSTED_ORIGINS = [_PUBLIC_URL]
FRONT_END_URL = _PUBLIC_URL

# Both modules point at the public host, both languages. The
# "voices" key must stay: sefaria/hosts.py indexes
# DOMAIN_MODULES[lang]["voices"] with no guard, and removing the
# key crash-loops web (verified live in the layer deployment).
# Pointed at the library URL, its host pattern is identical to the
# library pattern, which is listed first and wins, so the sheets
# URLconf stays unreachable on this domain.
DOMAIN_MODULES = {
    "en": {"library": _PUBLIC_URL, "voices": _PUBLIC_URL},
    "he": {"library": _PUBLIC_URL, "voices": _PUBLIC_URL},
}

_ADMIN_EMAIL = os.environ.get("OTZAR_ADMIN_EMAIL", "")
ADMINS = [("OpenSefer admin", _ADMIN_EMAIL)] if _ADMIN_EMAIL else []
MANAGERS = ADMINS
ADMIN_PATH = os.environ.get("OTZAR_ADMIN_PATH", "admin")

# Drives parashat hashavua diaspora/Israel schedule selection when
# no cf-ipcountry header is present.
PINNED_IPCOUNTRY = os.environ.get("OTZAR_PINNED_IPCOUNTRY", "IL")

# --- Databases --------------------------------------------------------------

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("OTZAR_SQLITE_PATH", str(_REPO_ROOT / "db.sqlite3")),
        "USER": "",
        "PASSWORD": "",
        "HOST": "",
        "PORT": "",
    },
    # Semantic-search vector store (pgvector compose service).
    # Credentials come from the environment; the password is a
    # required secret and fails closed when missing.
    "vector_db": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("PGVECTOR_DB", "pgvector"),
        "USER": os.environ.get("PGVECTOR_USER", "pgvector"),
        "PASSWORD": _required_env("PGVECTOR_PASSWORD"),
        "HOST": os.environ.get("PGVECTOR_HOST", "pgvector"),
        "PORT": os.environ.get("PGVECTOR_DB_PORT", "5432"),
    },
}

MONGO_HOST = os.environ.get("MONGO_HOST", "db")
MONGO_PORT = int(os.environ.get("MONGO_PORT", "27017"))
MONGO_REPLICASET_NAME = None
SEFARIA_DB = os.environ.get("SEFARIA_DB", "sefaria")
SEFARIA_DB_USER = os.environ.get("SEFARIA_DB_USER", "")
SEFARIA_DB_PASSWORD = os.environ.get("SEFARIA_DB_PASSWORD", "")
APSCHEDULER_NAME = "apscheduler"

# --- Cache / Redis ----------------------------------------------------------

CACHES = {
    "shared": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": "redis://cache:6379/1",
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "SERIALIZER": "sefaria.system.serializers.JSONSerializer",
        },
        "TIMEOUT": None,
    },
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": "redis://cache:6379/0",
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
        },
        "TIMEOUT": 60 * 60 * 24 * 30,
    },
}
SESSION_CACHE_ALIAS = "default"
USER_AGENTS_CACHE = "default"
SHARED_DATA_CACHE_ALIAS = "shared"

REDIS_URL = os.environ.get("REDIS_URL", "redis://cache")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.environ.get("REDIS_PASSWORD", "")
# No Redis Sentinel in this deployment.
SENTINEL_HEADLESS_URL = None
SENTINEL_PASSWORD = ""
SENTINEL_TRANSPORT_OPTS = {}
SENTINEL_MASTER_SET = "mymaster"
DEFAULT_CACHE_DB_NUM = 4
SHARED_CACHE_DB_NUM = 5
GENCACHE_REDIS_DB_NUM = 6
GENCACHE_CHECK_INTERVAL_SECONDS = 2
GENCACHE_JITTER_MAX_SECONDS = 3
DEPLOY_ENV = os.environ.get("DEPLOY_ENV", "")

CELERY_ENABLED = False
CELERY_QUEUES = {}
CELERY_REDIS_BROKER_DB_NUM = 2
CELERY_REDIS_RESULT_BACKEND_DB_NUM = 3

# --- OpenSefer blocks (from the layer additions) ----------------------------

# Theme delivery is native: templates/base.html carries the
# display-mode stamp, ground style, otzar.css link, and the
# deferred load-otzar-css.js script, with content-hash versioning
# from the sefaria_tags {% static %} tag. No theme middleware, no
# STATICFILES_DIRS change: static/otzar/ is collected from
# upstream's existing entry (see the statics block below).

# Statics (layer-hack retirement item 7, 2026-12-11): WhiteNoise
# serves /static/ from STATIC_ROOT (/app/static-collected,
# upstream's setting) with DEBUG off, replacing
# `runserver --insecure`. The compose web command runs
# a clean collectstatic in the container's own volume before starting
# gunicorn, so a fresh host needs no manual static step and no
# host web server configuration. WhiteNoise sits directly after
# HostsRequestMiddleware (which must stay first) and before the
# session/auth stack, so static requests skip that work.
# CompressedStaticFilesStorage gzip-compresses at collect time
# without manifest hashing or CSS URL rewriting: template URLs
# already carry a content hash (?v=... from the sefaria_tags
# static tag), webpack bundles carry a hash in the filename, and
# CSS references absolute /static/ paths that manifest
# post-processing would have to rewrite. Files whose names carry
# a content hash are cached forever; everything else gets one
# hour and revalidates by ETag.
_MIDDLEWARE = list(_sefaria_settings.MIDDLEWARE)
_MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
MIDDLEWARE = _MIDDLEWARE
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
WHITENOISE_MAX_AGE = 3600
WHITENOISE_IMMUTABLE_FILE_TEST = r"(\.|-)[0-9a-f]{8,}\.[^/]+$"
# WhiteNoise's built-in types miss the theme's font formats.
WHITENOISE_MIMETYPES = {".ttf": "font/ttf", ".otf": "font/otf"}

# Block 5: template precedence. Our package templates dir goes
# first so sites/otzar/templates/static/{terms,privacy-policy}.html
# and static/{en,he}/about.html shadow upstream's, while every
# other template still resolves upstream; base.html is the
# fork's own edited copy (theme head block, see above).
# Each engine dict is copied before its DIRS list is rebuilt, so
# the partially initialised settings module is never mutated.
_OTZAR_TEMPLATES = []
for _engine in _sefaria_settings.TEMPLATES:
    _engine = dict(_engine)
    _engine["DIRS"] = [str(_REPO_ROOT / "sites" / "otzar" / "templates")] + list(
        _engine.get("DIRS", [])
    )
    _OTZAR_TEMPLATES.append(_engine)
TEMPLATES = _OTZAR_TEMPLATES

# Django gives the first matching catalog priority for shared msgids.
LOCALE_PATHS = (str(_REPO_ROOT / "sites" / "otzar" / "locale"),) + tuple(_sefaria_settings.LOCALE_PATHS)

# Block 6: printed-edition PDF store, mounted read-only by compose
# at /app/otzar-pdfs and served by sites/otzar/pdfs.py.
OTZAR_PDF_DIR = os.environ.get("OTZAR_PDF_DIR", "/app/otzar-pdfs")

# --- Search -----------------------------------------------------------------

# Block 4: Elasticsearch on the compose network. Upstream builds
# every ES client from this bare URL; the service publishes no
# host port, so the compose-network address is the whole config.
SEARCH_URL = os.environ.get("SEARCH_URL", "http://elasticsearch:9200")
SEARCH_INDEX_ON_SAVE = False
SEARCH_INDEX_NAME_TEXT = "text"
SEARCH_INDEX_NAME_SHEET = "sheet"
SEARCH_INDEX_NAME_TOPIC = "topic"
SEARCH_INDEX_NAME_BOOK = "book"
SEARCH_INDEX_NAME_CATEGORY = "category"
DISABLE_AUTOCOMPLETER = False
DISABLE_INDEX_SAVE = False
NAME_SERVICE = False
ENABLE_LINKER = False
GPU_SERVER_URL = ""

# --- Semantic search (local embedder only) ----------------------------------

SEMANTIC_EMBEDDER_BACKEND = "local"
LOCAL_EMBEDDER_URL = os.environ.get("LOCAL_EMBEDDER_URL", "http://embedder:8000")
# No external embedding service: the Gemini key stays empty by
# design, so flipping the backend cannot silently start billing.
GEMINI_API_KEY = ""
# Required: /api/knn-search fails closed (401) without it, and this
# template fails closed at boot so the misconfiguration is loud.
SEMANTIC_SEARCH_API_TOKEN = _required_env("SEMANTIC_SEARCH_API_TOKEN")
SEMANTIC_SEARCH_TABLE_VERSION = os.environ.get("SEMANTIC_SEARCH_TABLE_VERSION", "new")

# --- Node SSR ---------------------------------------------------------------

USE_NODE = True
NODE_HOST = os.environ.get("NODE_HOST", "http://node:4040")
NODE_TIMEOUT = 10
FAIL_IF_NODE_SSR_UNAVAILABLE = False

# --- Assistant: out of this fork (decision D1) ------------------------------
# No chatbot service is configured and nothing may call one. These
# names exist only because reader/views.py imports them; empty
# values point nowhere. CHATBOT_USE_LOCAL_SCRIPT=False is already
# upstream's settings.py default. MCP sign-in stays disabled.

CHATBOT_API_BASE_URL = ""
CHATBOT_USER_ID_SECRET = ""
CHATBOT_USE_LOCAL_SCRIPT = False
MCP_TOKEN_SECRET = ""
MCP_AUTH_CALLBACK_URLS = []

# --- Disabled upstream integrations -----------------------------------------
# Names upstream code imports directly or reads without a default,
# kept with disabled values. Everything else from the upstream
# example file (CRM, donor webhooks, NationBuilder/Salesforce,
# ActiveCampaign, Classy, Formstack, ...) is dropped: those code
# paths read their settings with getattr defaults or never run
# with CRM_TYPE="NONE".

CRM_TYPE = "NONE"
STRAPI_LOCATION = None
STRAPI_PORT = None
GOOGLE_GTAG = ""
GOOGLE_TAG_MANAGER_CODE = ""
HOTJAR_ID = None
SENTRY_DSN = None
CLIENT_SENTRY_DSN = None
SLACK_URL = ""
MOBILE_APP_KEY = os.environ.get("MOBILE_APP_KEY", "")
USE_VARNISH = False
USE_VARNISH_ESI = False
VARNISH_ADM_ADDR = ""
VARNISH_FRNT_PORT = 0
VARNISH_HOST = ""
VARNISH_SECRET = ""
CLOUDFLARE_ZONE = ""
CLOUDFLARE_EMAIL = ""
CLOUDFLARE_TOKEN = ""
GOOGLE_OAUTH2_CLIENT_ID = ""
GOOGLE_OAUTH2_CLIENT_SECRET = ""
GOOGLE_OAUTH2_CLIENT_SECRET_FILEPATH = ""
GOOGLE_APPLICATION_CREDENTIALS_FILEPATH = ""
SEFARIA_DATA_PATH = os.environ.get("SEFARIA_DATA_PATH", "/app/otzar-data")
SEFARIA_EXPORT_PATH = os.environ.get("SEFARIA_EXPORT_PATH", "/app/otzar-data/export")
WEBHOOK_USERNAME = None
WEBHOOK_PASSWORD = None
POWERED_BY_FORMSTACK_HMAC_SECRET = None
FAIL_GRACEFULLY = False

# SSO names settings.py reads after importing local_settings.
# Empty disables Google/Apple sign-in; env vars of the same names
# take precedence in settings.py if a deployment ever enables it.
GOOGLE_SSO_CLIENT_ID = ""
APPLE_SSO_CLIENT_ID = ""
APPLE_SSO_IOS_BUNDLE_ID = ""
APPLE_SSO_TEAM_ID = ""
APPLE_SSO_KEY_ID = ""
APPLE_SSO_PRIVATE_KEY = ""

# --- Logging ----------------------------------------------------------------
# No override here: sefaria/settings.py carries the console JSON
# LOGGING dict and the structlog configuration (layer-hack
# retirement item 9, 2026-12-11). Do not re-add a LOGGING block
# to this template; change settings.py instead.

# --- reCAPTCHA --------------------------------------------------------------
# Keys come from the environment. With no keys set and DEBUG off,
# django_recaptcha's system check otherwise blocks boot; silence
# exactly that check only while the keys are unset. Forms that use
# reCAPTCHA stay unusable until real keys are supplied.

RECAPTCHA_PUBLIC_KEY = os.environ.get("RECAPTCHA_PUBLIC_KEY", "")
RECAPTCHA_PRIVATE_KEY = os.environ.get("RECAPTCHA_PRIVATE_KEY", "")
if not (RECAPTCHA_PUBLIC_KEY and RECAPTCHA_PRIVATE_KEY):
    SILENCED_SYSTEM_CHECKS = ["django_recaptcha.recaptcha_test_key_error"]

# --- Email / cookies --------------------------------------------------------

EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "1025"))
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"

SESSION_SAVE_EVERY_REQUEST = True
SESSION_SERIALIZER = "django.contrib.sessions.serializers.JSONSerializer"
SESSION_COOKIE_DOMAIN = os.environ.get("OTZAR_SESSION_COOKIE_DOMAIN") or None
SESSION_COOKIE_SECURE = _env_bool("OTZAR_SESSION_COOKIE_SECURE", default=True)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = _env_bool("OTZAR_CSRF_COOKIE_SECURE", default=True)
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = "Lax"
