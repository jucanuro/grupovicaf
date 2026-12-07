"""Límite de intentos para el login y la renovación de tokens de la API.

Dos contadores independientes para el login: por IP (frena a quien prueba
muchos usuarios) y por nombre de usuario o correo (frena a quien prueba muchas
contraseñas de una misma persona desde varias IP). Las tasas salen de
``REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']`` y se cambian por ``.env``.
"""
import hashlib

from rest_framework.throttling import SimpleRateThrottle


class LoginIPThrottle(SimpleRateThrottle):
    scope = 'login_ip'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class LoginUsuarioThrottle(SimpleRateThrottle):
    scope = 'login_usuario'

    def get_cache_key(self, request, view):
        usuario = ''
        if isinstance(request.data, dict):
            usuario = str(request.data.get('username') or '').strip().lower()
        if not usuario:
            return None
        # El usuario no va en claro a la clave del cache.
        ident = hashlib.sha256(usuario.encode('utf-8')).hexdigest()[:32]
        return self.cache_format % {'scope': self.scope, 'ident': ident}


class RefreshThrottle(SimpleRateThrottle):
    scope = 'refresh'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class CambiarClaveThrottle(SimpleRateThrottle):
    """Por usuario autenticado: frena adivinar la clave actual con un access robado."""
    scope = 'cambiar_clave'

    def get_cache_key(self, request, view):
        if not request.user.is_authenticated:
            return None
        return self.cache_format % {'scope': self.scope, 'ident': request.user.pk}
