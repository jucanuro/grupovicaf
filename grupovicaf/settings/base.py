"""
Configuración Base de Django para el proyecto GRUPO VICAF (LIMS).
Contiene ajustes comunes para todos los entornos.
"""
import os
import re
from pathlib import Path
from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured

# Cargar variables del archivo .env
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / '.env')

# --- CONFIGURACIÓN DE SEGURIDAD Y ENTORNO ---
SECRET_KEY = os.environ.get('SECRET_KEY')

# --- ROL DEL SITIO: 'lab' (LIMS), 'web' (institucional pública) o 'clientes' (portal de clientes) ---
SITE_ROLE = os.environ.get('SITE_ROLE', 'lab')
if SITE_ROLE not in ('lab', 'web', 'clientes'):
    raise ImproperlyConfigured(f"SITE_ROLE inválido: {SITE_ROLE}")
ROOT_URLCONF = f'grupovicaf.urls_{SITE_ROLE}'
SESSION_COOKIE_NAME = f'gv_{SITE_ROLE}_sessionid'
CSRF_COOKIE_NAME = f'gv_{SITE_ROLE}_csrftoken'
# Los tests de las apps web_* usan urls_web.py con cualquier SITE_ROLE.
TEST_RUNNER = 'grupovicaf.test_runner.SiteRoleTestRunner'
SITE_URL = os.environ.get('SITE_URL', 'http://127.0.0.1:8000')

# Interruptor de indexación para el rol 'web' (regla 15 + fase de
# despliegue): en True, todas las páginas públicas emiten noindex,nofollow
# y robots.txt devuelve Disallow: / sin importar el noindex de cada página.
# Se apaga (SITE_NOINDEX=False en .env) cuando el contenido esté listo para
# salir a producción.
SITE_NOINDEX = os.environ.get('SITE_NOINDEX', 'True') == 'True'

# Apps por defecto y de terceros
INSTALLED_APPS = [
    
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sites',
    'django.contrib.sitemaps',
    'django.contrib.postgres',

    # API REST para la app móvil (Flutter): solo se enruta en el rol lab.
    'rest_framework',
    'rest_framework_simplejwt.token_blacklist',
    'drf_spectacular',

    # Tus apps
    'core',
    'clientes',
    'trabajadores',
    'servicios',
    'proyectos',
    'actividades',
    'analisis',
    'correo',
    'api',
    'siteconfig',
    'web_inicio',
    'web_nosotros',
    'web_acreditacion',
    'web_catalogo',
    'web_contacto',
    'portal_clientes',
    'capacitaciones',
]

SITE_ID = 1

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'correo.middleware.CorreoHostMiddleware',
    'capacitaciones.middleware.CapacitacionesHostMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'core.middleware.ClaveTemporalMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
if SITE_ROLE == 'clientes':
    MIDDLEWARE.append('portal_clientes.middleware.PortalCabecerasMiddleware')

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'trabajadores.context_processors.permisos_usuario',
                'grupovicaf.context_processors.site_url',
                'siteconfig.context_processors.negocio',
                'web_catalogo.context_processors.footer_lineas',
            ],
        },
    },
]

WSGI_APPLICATION = 'grupovicaf.wsgi.application'

# Base de Datos por defecto (local)
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# Validadores de contraseña
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 10},
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# Internacionalización y Zona Horaria (Perú)
LANGUAGE_CODE = 'es-pe'
TIME_ZONE = 'America/Lima'
USE_I18N = True
USE_TZ = True

# Archivos estáticos
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [
    BASE_DIR / 'static',
]

# Archivos media
MEDIA_URL = '/media/'
# Prefijo interno de nginx (X-Accel-Redirect) para entregar la media protegida; vacío = la entrega Django (local).
MEDIA_ACCEL_PREFIX = os.environ.get('MEDIA_ACCEL_PREFIX', '')
MEDIA_ROOT = BASE_DIR / 'mediafiles'

# Login / Logout
# Tras el login se muestra la pantalla de entrada (tarjetas Correos / Sistema,
# app correo). Si el usuario venía de una URL concreta (?next=), va ahí.
LOGIN_REDIRECT_URL = 'inicio'
AUTHENTICATION_BACKENDS = ['core.backends.UsuarioOCorreoBackend']
LOGIN_URL = 'login'
LOGOUT_REDIRECT_URL = 'login'
if SITE_ROLE == 'clientes':
    LOGIN_URL = 'portal:ingresar'
    LOGOUT_REDIRECT_URL = 'portal:ingresar'
    # Sesión del portal: 8 h sin uso.
    SESSION_COOKIE_AGE = 8 * 60 * 60
    SESSION_SAVE_EVERY_REQUEST = True

# Portal de clientes (portal_clientes): dirección pública para los enlaces de los
# correos que se arman fuera de una petición (p. ej. al aprobar desde el admin del LIMS).
PORTAL_URL = os.environ.get('PORTAL_URL') or 'http://clientes.localhost:8002'
# «Continuar con Google» en el portal (Google Cloud → Credenciales → ID de cliente OAuth, tipo web).
# URI de redirección autorizada: <PORTAL_URL>/google/volver/. Sin estas dos, el botón avisa que no está activo.
GOOGLE_OAUTH_CLIENT_ID = os.environ.get('GOOGLE_OAUTH_CLIENT_ID', '')
GOOGLE_OAUTH_CLIENT_SECRET = os.environ.get('GOOGLE_OAUTH_CLIENT_SECRET', '')
# Host del LIMS: la validación pública del QR (/proyectos/v/<uuid>/) vive allí.
LIMS_URL = os.environ.get('LIMS_URL') or SITE_URL
PORTAL_REMITENTE = os.environ.get('PORTAL_REMITENTE') or 'Portal VICAF <portal@grupovicaf.com>'

# Cache (Redis, DB 0). Usado por web_catalogo en las vistas de listado
# (15 min, ver web_catalogo/cache.py); aún no se usa para sesiones.
REDIS_URL = os.environ.get('REDIS_URL', 'redis://127.0.0.1:6379/0')
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': REDIS_URL,
    }
}


def _redis_db(url, db):
    """Misma instancia de Redis que ``url`` pero en otra base lógica."""
    return re.sub(r'/\d+\Z', f'/{db}', url, count=1)


# --- Celery ---
# Toda tarea de más de ~1s (PDF, QR, correo, SMS) va aquí en vez de bloquear
# la request. Comparte la instancia de Redis con el cache pero en otra base
# lógica (DB 1): así un FLUSHDB del cache no se lleva por delante la cola.
CELERY_BROKER_URL = os.environ.get('CELERY_BROKER_URL') or _redis_db(REDIS_URL, 1)
CELERY_RESULT_BACKEND = os.environ.get('CELERY_RESULT_BACKEND') or _redis_db(REDIS_URL, 1)
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
# Silencia el CPendingDeprecationWarning de Celery 5.x: reintenta la conexión
# con el broker durante el arranque del worker (comportamiento por defecto en 6.0).
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# --- Email ---
# Sin valores en el código (regla 6): todo viene de .env; ver .env.example.
# Sin EMAIL_HOST (dev local) los correos se imprimen en consola en vez de
# tumbar el worker de Celery.
EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT') or 587)
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'True') == 'True'
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'no-reply@grupovicaf.com')
EMAIL_BACKEND = os.environ.get(
    'EMAIL_BACKEND',
    'django.core.mail.backends.smtp.EmailBackend' if EMAIL_HOST
    else 'django.core.mail.backends.console.EmailBackend',
)

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# --- Módulo de correo (app correo, VCF-LIMS) ---
# El mismo proceso del rol 'lab' sirve dos hosts: el LIMS (LAB_HOST) y el
# correo (CORREO_HOST). correo.middleware.CorreoHostMiddleware elige el
# URLconf según el host. Las cookies NO se comparten entre hosts (regla 5):
# el paso de uno a otro usa un enlace firmado de un solo uso.
CORREO_HOST = os.environ.get('CORREO_HOST') or 'email.localhost'
LAB_HOST = os.environ.get('LAB_HOST') or 'localhost'
# URLs base absolutas (con esquema y puerto). Vacías = se arman con el
# esquema y el puerto de la petición actual (cómodo en desarrollo).
CORREO_BASE_URL = os.environ.get('CORREO_BASE_URL', '').rstrip('/')
LAB_BASE_URL = os.environ.get('LAB_BASE_URL', '').rstrip('/')
# Vigencia del enlace firmado laboratorio -> correo, en segundos.
CORREO_ENLACE_SEGUNDOS = int(os.environ.get('CORREO_ENLACE_SEGUNDOS') or 60)
# Si el usuario solo tiene acceso a un módulo, saltar la pantalla de entrada.
CORREO_OMITIR_ENTRADA = (os.environ.get('CORREO_OMITIR_ENTRADA') or 'True') == 'True'
# Dónde van los .eml y adjuntos: 'local' (carpeta privada, dev y pruebas) o
# 'r2' (bucket PRIVADO de Cloudflare R2 vía django-storages, producción).
CORREO_ALMACEN = os.environ.get('CORREO_ALMACEN') or 'local'
# Carpeta privada del modo 'local'. Fuera de MEDIA_ROOT: nunca la sirve nginx.
CORREO_ALMACEN_DIR = os.environ.get('CORREO_ALMACEN_DIR') or str(BASE_DIR / 'correo_privado')

# Fotos de los ensayos (HU-LIMS-14). Carpeta privada, fuera de MEDIA_ROOT:
# nginx nunca la sirve; se descargan por una vista con sesión y permiso.
ENSAYOS_FOTOS_DIR = os.environ.get('ENSAYOS_FOTOS_DIR') or str(BASE_DIR / 'ensayos_privado')
# PDF de informes: carpeta privada, fuera de MEDIA_ROOT (los entregan las vistas con sesión; ver AlmacenInformes).
INFORMES_PRIVADO_DIR = os.environ.get('INFORMES_PRIVADO_DIR') or str(BASE_DIR / 'informes_privado')
# Modo 'r2': bucket, endpoint S3 de la cuenta (https://<id>.r2.cloudflarestorage.com)
# y un token de API de R2 con permiso solo sobre ese bucket.
CORREO_R2_BUCKET = os.environ.get('CORREO_R2_BUCKET', '')
CORREO_R2_ENDPOINT = os.environ.get('CORREO_R2_ENDPOINT', '').rstrip('/')
CORREO_R2_ACCESS_KEY = os.environ.get('CORREO_R2_ACCESS_KEY', '')
CORREO_R2_SECRET_KEY = os.environ.get('CORREO_R2_SECRET_KEY', '')
# Dominios que puede tener una cuenta creada desde «Administrar cuentas».
CORREO_DOMINIOS = [d.strip().lower() for d in (os.environ.get('CORREO_DOMINIOS') or 'grupovicaf.com').split(',') if d.strip()]
# Manda a No deseado lo que dice ser de nuestro dominio sin firma DKIM (suplantación).
CORREO_FILTRAR_SUPLANTACION = os.environ.get('CORREO_FILTRAR_SUPLANTACION', 'False').lower() in ('1', 'true', 'yes')
# Vigencia de los enlaces firmados de descarga y de las URL prefirmadas de R2.
CORREO_URL_FIRMADA_SEGUNDOS = int(os.environ.get('CORREO_URL_FIRMADA_SEGUNDOS') or 300)
# Límite total de adjuntos al redactar.
CORREO_MAX_ADJUNTOS_BYTES = 25 * 1024 * 1024
# Segundos que el envío espera en la cola para que «Deshacer» lo pueda frenar (HU-LIMS-62).
CORREO_DESHACER_SEGUNDOS = int(os.environ.get('CORREO_DESHACER_SEGUNDOS') or 10)
# Envío: 'simulado' (no sale nada) o 'smtp'. En dev el SMTP es Mailpit
# (docker-compose.dev.yml); en producción, el SMTP de Amazon SES (Paso 5).
# Es un SMTP aparte de EMAIL_* (avisos del sistema y formulario de contacto).
CORREO_ENVIO = os.environ.get('CORREO_ENVIO') or 'simulado'
CORREO_SMTP_HOST = os.environ.get('CORREO_SMTP_HOST', '')
CORREO_SMTP_PUERTO = int(os.environ.get('CORREO_SMTP_PUERTO') or 587)
CORREO_SMTP_USUARIO = os.environ.get('CORREO_SMTP_USUARIO', '')
CORREO_SMTP_CLAVE = os.environ.get('CORREO_SMTP_CLAVE', '')
CORREO_SMTP_TLS = os.environ.get('CORREO_SMTP_TLS', 'True') == 'True'

# Los correos automáticos del sistema (formulario de contacto, avisos de informes y de la agenda) usan el SMTP común de
# Django (EMAIL_*). Sin EMAIL_HOST propio salen por el mismo SMTP del módulo de correo (Amazon SES en producción, Mailpit en
# local): antes, sin EMAIL_HOST se imprimían en consola y no llegaban a nadie. Un EMAIL_HOST explícito sigue mandando.
if not EMAIL_HOST and CORREO_ENVIO == 'smtp' and CORREO_SMTP_HOST:
    EMAIL_HOST = CORREO_SMTP_HOST
    EMAIL_PORT = CORREO_SMTP_PUERTO
    EMAIL_HOST_USER = CORREO_SMTP_USUARIO
    EMAIL_HOST_PASSWORD = CORREO_SMTP_CLAVE
    EMAIL_USE_TLS = CORREO_SMTP_TLS
    if 'EMAIL_BACKEND' not in os.environ:
        EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
# Solo desarrollo: API de Mailpit. Con valor, beat trae cada 15 s lo que llegó
# a las cuentas VICAF (hace las veces de Cloudflare Email Routing).
CORREO_MAILPIT_URL = os.environ.get('CORREO_MAILPIT_URL', '').rstrip('/')
# Paso 4: secreto compartido con el Email Worker de Cloudflare (HMAC-SHA256) y
# tolerancia del reloj en segundos. Sin secreto, el webhook responde 503.
CORREO_WEBHOOK_SECRET = os.environ.get('CORREO_WEBHOOK_SECRET', '')
CORREO_WEBHOOK_TOLERANCIA = int(os.environ.get('CORREO_WEBHOOK_TOLERANCIA') or 300)
# Dominios de entrada del piloto que equivalen al dominio real:
# «entrada.grupovicaf.com=grupovicaf.com» (separados por coma). Así
# informes@entrada.grupovicaf.com llega a la cuenta informes@grupovicaf.com.
CORREO_ENTRADA_ALIAS = dict(
    (a.strip().lower(), b.strip().lower())
    for a, _, b in (par.partition('=') for par in (os.environ.get('CORREO_ENTRADA_ALIAS') or '').split(',') if '=' in par)
)
# Paso 5: conjunto de configuración de SES (rebotes/quejas), token secreto de
# la URL que recibe los avisos de SNS y, si se quiere, el ARN del tema SNS.
CORREO_SES_CONFIG_SET = os.environ.get('CORREO_SES_CONFIG_SET', '')
CORREO_SES_TOKEN = os.environ.get('CORREO_SES_TOKEN', '')
CORREO_SES_TOPIC_ARN = os.environ.get('CORREO_SES_TOPIC_ARN', '')
# Tamaño máximo de un correo entrante completo (.eml).
CORREO_MAX_ENTRANTE_BYTES = 40 * 1024 * 1024



# --- Capacitaciones del personal (app capacitaciones, HU-LIMS-80 a 92) ---
# Mismo proceso 'lab', otro host: capacitaciones.middleware cambia a urls_capacitaciones.py
# (como el correo). Se entra solo con un código enviado al correo (DP-LIMS-82).
CAPACITACIONES_HOST = os.environ.get('CAPACITACIONES_HOST') or 'capacitaciones.localhost'
# URL absoluta para los enlaces de los correos (vacía = se arma con la petición; en prod https://<host>).
CAPACITACIONES_BASE_URL = os.environ.get('CAPACITACIONES_BASE_URL', '').rstrip('/')
CAPACITACIONES_REMITENTE = (os.environ.get('CAPACITACIONES_REMITENTE')
                            or 'Capacitaciones VICAF <capacitaciones@grupovicaf.com>')
# A dónde van las respuestas a los avisos (capacitaciones@ solo envía, DP-LIMS-85). Vacío = sin Reply-To.
CAPACITACIONES_RESPONDER_A = os.environ.get('CAPACITACIONES_RESPONDER_A', '')
# Sesión en el equipo tras ingresar con el código (DP-LIMS-83): 30 días.
CAPACITACIONES_SESION_DIAS = int(os.environ.get('CAPACITACIONES_SESION_DIAS') or 30)
# Código de acceso: vigencia en minutos (uso único, 5 intentos).
CAPACITACIONES_CODIGO_MINUTOS = int(os.environ.get('CAPACITACIONES_CODIGO_MINUTOS') or 10)
# Evidencias y exámenes: mismo almacén privado del correo (carpeta local o R2), bajo «capacitaciones/».
CAPACITACIONES_MAX_ARCHIVO_BYTES = 10 * 1024 * 1024


# --- API REST para la app móvil (app api, VCF-APP) ---
# Solo JWT en cabecera (Authorization: Bearer <access>): la API no usa la
# cookie de sesión, así que no necesita CSRF. Sin interfaz navegable.
from datetime import timedelta  # noqa: E402


def _entero_env(nombre, defecto):
    valor = os.environ.get(nombre, '')
    return int(valor) if valor.strip() else defecto


REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
        'api.permissions.SinClaveTemporal',
    ],
    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer'],
    'DEFAULT_PARSER_CLASSES': ['rest_framework.parsers.JSONParser'],
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    # Límite de intentos de login (api/throttles.py). Usa el cache (Redis).
    'DEFAULT_THROTTLE_RATES': {
        'login_ip': os.environ.get('API_LOGIN_LIMITE_IP') or '10/min',
        'login_usuario': os.environ.get('API_LOGIN_LIMITE_USUARIO') or '5/min',
        'refresh': os.environ.get('API_REFRESH_LIMITE') or '30/min',
        'cambiar_clave': os.environ.get('API_CAMBIAR_CLAVE_LIMITE') or '5/min',
        'correo_responder': os.environ.get('API_CORREO_RESPONDER_LIMITE') or '20/min',
    },
    # Detrás de nginx la IP real viene en X-Forwarded-For (prod: 1 proxy).
    'NUM_PROXIES': _entero_env('API_NUM_PROXIES', 0) or None,
}

# Avisos push de la app (HU-APP-09): ruta al JSON de la cuenta de servicio de Firebase
# (fuera del repo). Vacío = avisos apagados.
FCM_CREDENCIALES = os.environ.get('FCM_CREDENCIALES', '')
FCM_PROYECTO = os.environ.get('FCM_PROYECTO', '')

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=_entero_env('API_ACCESS_MINUTOS', 15)),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=_entero_env('API_REFRESH_DIAS', 7)),
    # Cada refresh entrega uno nuevo y el anterior queda en la lista negra:
    # un refresh robado deja de servir en cuanto el dueño lo usa.
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,
    # Clave propia opcional; si falta, la SECRET_KEY de siempre (regla 6).
    'SIGNING_KEY': os.environ.get('API_JWT_SIGNING_KEY') or SECRET_KEY,
    'AUTH_HEADER_TYPES': ('Bearer',),
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'API VICAF (app móvil)',
    'DESCRIPTION': 'API REST del LIMS para la app Flutter: autenticación y correo con las mismas funciones que el '
                   'correo web (leer, responder, redactar, buscar, carpetas, seguimiento, etiquetas, notas, tareas, '
                   'vínculos con el LIMS, plantillas, firmas y «+ Cotización»).',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'SCHEMA_PATH_PREFIX': r'/api/v1',
    'COMPONENT_SPLIT_REQUEST': True,
    'ENUM_NAME_OVERRIDES': {
        'ModoBorradorEnum': ['nuevo', 'responder', 'reenviar'],
        'TipoVencimientoEnum': ['correo', 'tarea'],
        'ModoRespuestaEnum': ['responder', 'responder_todos', 'reenviar'],
        'TipoVinculoEnum': ['cotizacion', 'proyecto', 'solicitud', 'informe'],
        'PrioridadActividadEnum': ['BAJA', 'MEDIA', 'ALTA', 'URGENTE'],
        'PrioridadCorreoEnum': ['alta', 'normal', 'baja'],
    },
}
