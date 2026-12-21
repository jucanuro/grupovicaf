"""
Configuración de Django para el entorno de PRODUCCIÓN.
"""
from .base import *
import os

DEBUG = False

ALLOWED_HOSTS = os.environ.get(
    'ALLOWED_HOSTS',
    'laboratorio.grupovicaf.com,email.grupovicaf.com,clientes.grupovicaf.com,grupovicaf.com,www.grupovicaf.com,localhost,127.0.0.1'
).split(',')

CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get(
    'CSRF_TRUSTED_ORIGINS',
    'https://laboratorio.grupovicaf.com,https://email.grupovicaf.com,https://clientes.grupovicaf.com,https://grupovicaf.com,https://www.grupovicaf.com'
).split(',') if o.strip()]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'correo.middleware.CorreoHostMiddleware',
    'capacitaciones.middleware.CapacitacionesHostMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # Obliga a cambiar la contraseña temporal (HU de claves): estaba en base.py pero faltaba en esta lista.
    'core.middleware.ClaveTemporalMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
if SITE_ROLE == 'clientes':
    MIDDLEWARE.append('portal_clientes.middleware.PortalCabecerasMiddleware')

CORREO_HOST = os.environ.get('CORREO_HOST') or 'email.grupovicaf.com'
LAB_HOST = os.environ.get('LAB_HOST') or 'laboratorio.grupovicaf.com'
# Portal de clientes (portal_clientes, SITE_ROLE=clientes): enlaces de sus correos y de la validación por QR.
MEDIA_ACCEL_PREFIX = os.environ.get('MEDIA_ACCEL_PREFIX') or '/_protegido/'   # location interna de nginx (deploy/nginx)
CLIENTES_HOST = os.environ.get('CLIENTES_HOST') or 'clientes.grupovicaf.com'
PORTAL_URL = os.environ.get('PORTAL_URL') or f'https://{CLIENTES_HOST}'
LIMS_URL = os.environ.get('LIMS_URL') or f'https://{LAB_HOST}'
CORREO_BASE_URL = CORREO_BASE_URL or f'https://{CORREO_HOST}'
LAB_BASE_URL = LAB_BASE_URL or f'https://{LAB_HOST}'
CAPACITACIONES_HOST = os.environ.get('CAPACITACIONES_HOST') or 'capacitaciones.grupovicaf.com'
CAPACITACIONES_BASE_URL = CAPACITACIONES_BASE_URL or f'https://{CAPACITACIONES_HOST}'
if CAPACITACIONES_HOST not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(CAPACITACIONES_HOST)

# Los hosts propios del LIMS y del correo siempre son origen confiable,
# aunque el .env defina CSRF_TRUSTED_ORIGINS vacío o sin ellos.
for _host in (CORREO_HOST, LAB_HOST, CLIENTES_HOST, CAPACITACIONES_HOST):
    if f'https://{_host}' not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(f'https://{_host}')

STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'

from .base import _entero_env  # noqa: E402  (import * no trae nombres con _)

# nginx delante de gunicorn: la IP del cliente para el límite de intentos.
REST_FRAMEWORK['NUM_PROXIES'] = _entero_env('API_NUM_PROXIES', 1) or None

SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Seguros por defecto: si el .env no los define, producción queda en HTTPS.
# Requiere que nginx mande X-Forwarded-Proto (deploy/nginx/grupovicaf.conf);
# sin esa cabecera SECURE_SSL_REDIRECT entra en bucle de redirecciones.
SECURE_SSL_REDIRECT = os.environ.get('SECURE_SSL_REDIRECT', 'True') == 'True'
SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'True') == 'True'
CSRF_COOKIE_SECURE = os.environ.get('CSRF_COOKIE_SECURE', 'True') == 'True'

SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'

# HSTS se sube por etapas desde el .env: 3600 (1 h) → 86400 (1 día) →
# 31536000 (1 año) cuando todo responda bien por HTTPS. Bajarlo después no
# borra lo que los navegadores ya guardaron.
SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '3600'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ.get('DB_NAME'),
        'USER': os.environ.get('DB_USER'),
        'PASSWORD': os.environ.get('DB_PASSWORD'),
        'HOST': os.environ.get('DB_HOST', '127.0.0.1'),
        'PORT': os.environ.get('DB_PORT', '5432'),
    }
}

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
        },
        'file': {
            'level': 'WARNING',
            'class': 'logging.FileHandler',
            'filename': BASE_DIR / 'django_production.log',
            'formatter': 'verbose',
        },
    },
    # Root: los logger.exception() de las apps propias (proyectos.views,
    # web_contacto.tasks...) llegan al mismo archivo y a journald.
    'root': {
        'handlers': ['console', 'file'],
        'level': 'WARNING',
    },
    'loggers': {
        'django': {
            'handlers': ['console', 'file'],
            'level': 'WARNING',
            'propagate': False,
        },
    },
}
