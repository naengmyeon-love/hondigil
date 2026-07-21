"""Django settings for the Hondigil service."""

import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


DEBUG = env_bool("DEBUG", True)
SECRET_KEY = os.getenv(
    "SECRET_KEY",
    "django-insecure-hondigil-development-only-change-before-production",
)
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],testserver")
PUBLIC_FRONTEND_URL = os.getenv("PUBLIC_FRONTEND_URL", "https://hondigil.com/").strip()

if not DEBUG and SECRET_KEY.startswith("django-insecure-"):
    raise RuntimeError("운영 환경에서는 SECRET_KEY 환경변수를 안전한 값으로 설정해야 합니다.")


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "django_filters",
    "rest_framework",
    "api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.security.PermissionsPolicyMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "config.security.AdminOriginGuardMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if not DEBUG and not DATABASE_URL:
    raise RuntimeError("운영 환경에서는 영속 PostgreSQL DATABASE_URL이 필요합니다.")

DATABASES = {
    "default": dj_database_url.config(
        default=DATABASE_URL or f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=int(os.getenv("DATABASE_CONN_MAX_AGE", "600")),
        conn_health_checks=True,
        ssl_require=not DEBUG,
    )
}

CACHES = {
    "default": (
        {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "hondigil-development",
        }
        if DEBUG
        else {
            "BACKEND": "django.core.cache.backends.db.DatabaseCache",
            "LOCATION": "hondigil_cache",
            "TIMEOUT": 300,
            "OPTIONS": {"MAX_ENTRIES": 10_000, "CULL_FREQUENCY": 4},
        }
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ko-kr"
TIME_ZONE = "Asia/Seoul"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [path for path in [BASE_DIR / "static"] if path.exists()]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

ANALYTICS_RETENTION_DAYS = max(30, min(int(os.getenv("ANALYTICS_RETENTION_DAYS", "180")), 730))
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = env_bool("SESSION_COOKIE_SECURE", False)
SESSION_COOKIE_NAME = os.getenv(
    "SESSION_COOKIE_NAME",
    "sessionid" if DEBUG else "__Host-hondigil_session",
)
SESSION_COOKIE_AGE = int(os.getenv(
    "SESSION_COOKIE_AGE",
    str(60 * 60 * 24 * (ANALYTICS_RETENTION_DAYS + 7)),
))
SESSION_SAVE_EVERY_REQUEST = True
ADMIN_SESSION_AGE = int(os.getenv("ADMIN_SESSION_AGE", str(60 * 60 * 8)))
ADMIN_LOGIN_THROTTLE_LIMIT = int(os.getenv("ADMIN_LOGIN_THROTTLE_LIMIT", "10"))
ADMIN_LOGIN_THROTTLE_WINDOW = int(os.getenv("ADMIN_LOGIN_THROTTLE_WINDOW", "900"))
CSRF_COOKIE_HTTPONLY = env_bool("CSRF_COOKIE_HTTPONLY", not DEBUG)
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = env_bool("CSRF_COOKIE_SECURE", False)
CSRF_COOKIE_NAME = os.getenv(
    "CSRF_COOKIE_NAME",
    "csrftoken" if DEBUG else "__Host-hondigil_csrf",
)
if not DEBUG and (not SESSION_COOKIE_SECURE or not CSRF_COOKIE_SECURE):
    raise RuntimeError("운영 환경에서는 세션과 CSRF 쿠키에 Secure 설정이 필요합니다.")
if not DEBUG and SESSION_COOKIE_AGE < ANALYTICS_RETENTION_DAYS * 24 * 60 * 60:
    raise RuntimeError("운영 세션 수명은 분석 보존기간 이상이어야 삭제·철회 권리를 유지할 수 있습니다.")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True
# Never add credentialed CORS headers to Django admin or analytics dashboards.
CORS_URLS_REGEX = r"^/api/v1/"

GPS_RADIUS_METERS = float(os.getenv("GPS_RADIUS_METERS", "300"))
PHOTO_MAX_BYTES = 10 * 1024 * 1024
EVENT_INGEST_THROTTLE_RATE = os.getenv("EVENT_INGEST_THROTTLE_RATE", "120/hour").strip() or "120/hour"
API_WRITE_THROTTLE_RATE = os.getenv("API_WRITE_THROTTLE_RATE", "120/hour").strip() or "120/hour"
TRUSTED_PROXY_COUNT = int(os.getenv("TRUSTED_PROXY_COUNT", "0"))
if not 0 <= TRUSTED_PROXY_COUNT <= 5:
    raise RuntimeError("TRUSTED_PROXY_COUNT는 0에서 5 사이여야 합니다.")
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
    ],
    "DEFAULT_RENDERER_CLASSES": (
        ["rest_framework.renderers.JSONRenderer"]
        + (["rest_framework.renderers.BrowsableAPIRenderer"] if DEBUG else [])
    ),
    "DEFAULT_THROTTLE_RATES": {
        "event_ingest": EVENT_INGEST_THROTTLE_RATE,
    },
    # Never trust an arbitrary client-supplied X-Forwarded-For prefix. Set this
    # only to the verified number of reverse proxies in the deployment path.
    "NUM_PROXIES": TRUSTED_PROXY_COUNT,
    "EXCEPTION_HANDLER": "api.views.api_exception_handler",
}

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", False)
SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS", "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = env_bool("SECURE_HSTS_PRELOAD", False)
