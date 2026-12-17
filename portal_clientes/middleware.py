"""Cabeceras de seguridad del host del portal: no se indexa (regla 15), no se incrusta y solo carga lo propio.

La CSP no admite scripts en línea ni de otros sitios (los .js son archivos propios); los estilos en línea sí, y las
tipografías de Google Fonts. `frame-ancestors 'none'` y `form-action 'self'` frenan el clickjacking y el robo de formularios.
"""

CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "img-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])
PERMISOS = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


class PortalCabecerasMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        respuesta = self.get_response(request)
        respuesta['X-Robots-Tag'] = 'noindex, nofollow'
        respuesta.setdefault('X-Frame-Options', 'DENY')
        respuesta.setdefault('X-Content-Type-Options', 'nosniff')
        respuesta.setdefault('Referrer-Policy', 'same-origin')
        respuesta.setdefault('Content-Security-Policy', CSP)
        respuesta.setdefault('Permissions-Policy', PERMISOS)
        respuesta.setdefault('Cross-Origin-Opener-Policy', 'same-origin')
        if not request.path.startswith('/static/'):
            respuesta.setdefault('Cache-Control', 'no-store')
        return respuesta
