"""Cabeceras del host del portal: nunca se indexa (regla 15) y no se incrusta."""


class PortalCabecerasMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        respuesta = self.get_response(request)
        respuesta['X-Robots-Tag'] = 'noindex, nofollow'
        respuesta.setdefault('X-Frame-Options', 'DENY')
        respuesta.setdefault('Referrer-Policy', 'same-origin')
        if not request.path.startswith('/static/'):
            respuesta.setdefault('Cache-Control', 'no-store')
        return respuesta
