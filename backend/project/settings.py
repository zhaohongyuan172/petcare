import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.getenv("DJANGO_DEBUG", "0") == "1"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-not-for-deployment" if DEBUG else "")
if not SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY before starting Django.")
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
CSRF_TRUSTED_ORIGINS = os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split()
CORS_ALLOWED_ORIGINS = os.getenv("DJANGO_CORS_ALLOWED_ORIGINS", "http://localhost:5173 http://127.0.0.1:5173" if DEBUG else "").split()

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "corsheaders", "rest_framework", "rest_framework.authtoken", "drf_spectacular", "care",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware", "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "project.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request", "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "project.wsgi.application"

DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": os.getenv("POSTGRES_DB", "petcare"), "USER": os.getenv("POSTGRES_USER", "petcare"),
    "PASSWORD": os.getenv("POSTGRES_PASSWORD", ""), "HOST": os.getenv("POSTGRES_HOST", "127.0.0.1"),
    "PORT": os.getenv("POSTGRES_PORT", "5432"),
}}
if DEBUG and os.getenv("PETCARE_DB") == "sqlite":
    DATABASES["default"] = {"ENGINE": "django.db.backends.sqlite3", "NAME": os.getenv("PETCARE_SQLITE_PATH", BASE_DIR / "local.sqlite3")}

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_ROOT = BASE_DIR / "media"
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024

PAYMENT_MODE = os.getenv("PAYMENT_MODE", "demo" if DEBUG else "wechat")
if PAYMENT_MODE not in {"demo", "wechat"} or (PAYMENT_MODE == "demo" and not DEBUG):
    raise ImproperlyConfigured("Demo payments require DJANGO_DEBUG=1.")
WX_APP_ID = os.getenv("WX_APP_ID", "")
WX_APP_SECRET = os.getenv("WX_APP_SECRET", "")
WX_MCH_ID = os.getenv("WX_MCH_ID", "")
WX_MCH_SERIAL = os.getenv("WX_MCH_SERIAL", "")
WX_MCH_KEY_PATH = os.getenv("WX_MCH_KEY_PATH", "")
WX_PAY_KEY_ID = os.getenv("WX_PAY_KEY_ID", "")
WX_PAY_KEY_PATH = os.getenv("WX_PAY_KEY_PATH", "")
WX_PAY_API_V3_KEY = os.getenv("WX_PAY_API_V3_KEY", "")
WX_PAY_NOTIFY_URL = os.getenv("WX_PAY_NOTIFY_URL", "")
WX_REFUND_NOTIFY_URL = os.getenv("WX_REFUND_NOTIFY_URL", "")
S3_BUCKET = os.getenv("S3_BUCKET", "")
S3_ENDPOINT = os.getenv("S3_ENDPOINT") or None
S3_REGION = os.getenv("S3_REGION", "ap-east-1")
if not DEBUG and (not S3_BUCKET or not all([
    WX_APP_ID, WX_APP_SECRET, WX_MCH_ID, WX_MCH_SERIAL, WX_MCH_KEY_PATH, WX_PAY_KEY_ID,
    WX_PAY_KEY_PATH, WX_PAY_NOTIFY_URL, WX_REFUND_NOTIFY_URL,
]) or len(WX_PAY_API_V3_KEY.encode()) != 32):
    raise ImproperlyConfigured("Production requires private storage and complete WeChat configuration.")
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["care.auth.SessionTokenAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_RATES": {"login": "20/minute"},
}
SPECTACULAR_SETTINGS = {
    "TITLE": "宠物上门喂养 API", "VERSION": "1.0.0",
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAdminUser"],
    "ENUM_NAME_OVERRIDES": {
        "OrderStatus": "care.models.Order.Status",
        "VisitStatus": "care.models.Visit.Status",
        "RefundStatus": "care.models.Refund.Status",
        "TicketStatus": "care.models.Ticket.Status",
    },
}
