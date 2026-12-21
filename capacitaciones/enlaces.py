"""Acceso directo desde el LIMS (laboratorio.<dominio>) a capacitaciones.<dominio>, como el correo.

Las cookies no se comparten entre hosts (CLAUDE.md regla 5). Quien ya tiene sesión en el LIMS y está en el
personal de capacitaciones recibe un enlace firmado de un solo uso (60 s, nonce en el cache) que abre su sesión
en capacitaciones sin pedir el código. Quien no usa el LIMS sigue entrando con el código por correo.
"""
import secrets
from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.core.cache import cache

from correo.enlaces import _base, destino_seguro

SALT = 'capacitaciones.enlace-sesion'
VIGENCIA = 60


def crear_enlace(user, destino='/'):
    return signing.dumps({'u': user.pk, 'n': secrets.token_urlsafe(16), 'd': destino_seguro(destino)}, salt=SALT)


def consumir_enlace(token):
    """Datos del enlace si es válido, vigente y no usado; si no, None."""
    try:
        datos = signing.loads(token or '', salt=SALT, max_age=VIGENCIA)
    except signing.BadSignature:  # incluye SignatureExpired
        return None
    if not cache.add(f'capacitaciones:enlace:{datos["n"]}', 1, timeout=VIGENCIA * 2):
        return None
    datos['d'] = destino_seguro(datos.get('d'))
    return datos


def url_capacitaciones(request, ruta='/', **query):
    url = _base(request, settings.CAPACITACIONES_BASE_URL, settings.CAPACITACIONES_HOST) + ruta
    return url + ('?' + urlencode(query) if query else '')
