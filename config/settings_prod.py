import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403

DEBUG = False

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY.strip():
    raise ImproperlyConfigured("DJANGO_SECRET_KEY es obligatoria en producción.")

allowed_hosts = os.environ.get("DJANGO_ALLOWED_HOSTS", "")
ALLOWED_HOSTS = [host.strip() for host in allowed_hosts.split(",") if host.strip()]
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS debe definir al menos un host.")

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]

database_url = os.environ.get("DATABASE_URL", "")
if not database_url:
    raise ImproperlyConfigured("DATABASE_URL es obligatoria en producción.")
if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":  # noqa: F405
    raise ImproperlyConfigured("La base de datos de producción debe ser PostgreSQL.")

private_media_root = os.environ.get("PRIVATE_MEDIA_ROOT", "")
if not private_media_root:
    raise ImproperlyConfigured(
        "PRIVATE_MEDIA_ROOT debe apuntar al volumen persistente privado de comprobantes."
    )
configured_private_media_root = Path(private_media_root)
if not configured_private_media_root.is_absolute():
    raise ImproperlyConfigured("PRIVATE_MEDIA_ROOT debe ser una ruta absoluta.")
PRIVATE_MEDIA_ROOT = configured_private_media_root.resolve()
if not PRIVATE_MEDIA_ROOT.is_dir():
    raise ImproperlyConfigured(
        "PRIVATE_MEDIA_ROOT debe ser una carpeta absoluta existente."
    )
if not os.access(PRIVATE_MEDIA_ROOT, os.W_OK):
    raise ImproperlyConfigured("PRIVATE_MEDIA_ROOT debe permitir escritura.")

EMAIL_HOST = os.environ.get("DJANGO_EMAIL_HOST", "")
if not EMAIL_HOST:
    raise ImproperlyConfigured("DJANGO_EMAIL_HOST es obligatorio en producción.")
DEFAULT_FROM_EMAIL = os.environ.get("DJANGO_DEFAULT_FROM_EMAIL", "")
if not DEFAULT_FROM_EMAIL:
    raise ImproperlyConfigured(
        "DJANGO_DEFAULT_FROM_EMAIL es obligatorio en producción."
    )
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_PORT = int(os.environ.get("DJANGO_EMAIL_PORT", "587"))
EMAIL_USE_TLS = os.environ.get("DJANGO_EMAIL_USE_TLS", "true").lower() == "true"
EMAIL_HOST_USER = os.environ.get("DJANGO_EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("DJANGO_EMAIL_HOST_PASSWORD", "")
EMAIL_TIMEOUT = 10

SECURE_SSL_REDIRECT = True
SECURE_REFERRER_POLICY = "no-referrer"
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 3600
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

if os.environ.get("DJANGO_TRUST_PROXY_SSL_HEADER", "false").lower() == "true":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
