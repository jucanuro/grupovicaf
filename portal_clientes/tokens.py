"""Enlace de verificación del correo: vale 24 h y un solo uso (cambia al verificar)."""
from django.contrib.auth.tokens import PasswordResetTokenGenerator


class VerificacionCorreoToken(PasswordResetTokenGenerator):
    key_salt = 'portal_clientes.VerificacionCorreoToken'

    def _make_hash_value(self, user, timestamp):
        cuenta = getattr(user, 'cuenta_portal', None)
        verificado = cuenta.correo_verificado_en if cuenta else None
        return f"{user.pk}{user.email}{user.is_active}{verificado}{timestamp}"


token_verificacion = VerificacionCorreoToken()
