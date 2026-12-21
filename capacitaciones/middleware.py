"""Enrutamiento por host: el proceso 'lab' también sirve capacitaciones.<dominio> (DP-LIMS-80).

Igual que el correo: en CAPACITACIONES_HOST se usa urls_capacitaciones.py (sin admin ni rutas del LIMS) y las
respuestas llevan cabeceras propias: no se indexa (regla 15), no se incrusta, solo carga lo propio.
"""
from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http.request import split_domain_port

URLCONF = 'grupovicaf.urls_capacitaciones'

CSP = '; '.join((
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data: blob:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
))


def es_host_capacitaciones(request):
    try:
        host, _ = split_domain_port(request.get_host())
    except DisallowedHost:
        return False
    return host.lower() == settings.CAPACITACIONES_HOST.lower()


class CapacitacionesHostMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.es_host_capacitaciones = settings.SITE_ROLE == 'lab' and es_host_capacitaciones(request)
        if request.es_host_capacitaciones:
            request.urlconf = URLCONF
        respuesta = self.get_response(request)
        if request.es_host_capacitaciones:
            respuesta['X-Robots-Tag'] = 'noindex, nofollow'
            respuesta.setdefault('Content-Security-Policy', CSP)
            respuesta.setdefault('Referrer-Policy', 'same-origin')
            respuesta.setdefault('X-Content-Type-Options', 'nosniff')
            respuesta.setdefault('Permissions-Policy', 'microphone=(), geolocation=(), payment=(), usb=()')
            if not request.path.startswith('/static/'):
                respuesta.setdefault('Cache-Control', 'no-store')
        return respuesta
