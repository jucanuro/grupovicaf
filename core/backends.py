"""Inicio de sesión con nombre de usuario o con correo."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


def es_cuenta_portal(user):
    """Persona externa del portal de clientes (portal_clientes.CuentaPortal)."""
    return hasattr(user, 'cuenta_portal')


def es_personal(user):
    from trabajadores.models import TrabajadorProfile
    return user.is_staff or user.is_superuser or TrabajadorProfile.objects.filter(user=user).exists()


def es_vista_laboratorio(user):
    """Superusuario del LIMS que entra al portal para ver lo que ve un cliente (solo lectura)."""
    return bool(user and user.is_authenticated and user.is_active and user.is_superuser
                and not es_cuenta_portal(user))


def puede_entrar_en_este_sitio(user):
    """Separa internos y externos: el portal solo admite cuentas del portal sin perfil de
    personal (y, en solo lectura, al superusuario); el LIMS, el correo, el admin y la API
    rechazan las cuentas del portal."""
    if settings.SITE_ROLE == 'clientes':
        return (es_cuenta_portal(user) and not es_personal(user)) or user.is_superuser
    return not es_cuenta_portal(user)


class UsuarioOCorreoBackend(ModelBackend):
    """Acepta el nombre de usuario (como siempre) o el correo de la ficha.

    El correo solo sirve si identifica a UN usuario activo (sin mayúsculas ni
    espacios de por medio); si dos usuarios lo comparten, no entra por correo
    y debe usar su nombre de usuario. La contraseña se valida igual que siempre.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        user = self._autenticar(request, username, password, **kwargs)
        if user is not None and not puede_entrar_en_este_sitio(user):
            return None
        return user

    def _autenticar(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        username = str(username).strip()
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is not None or '@' not in username:
            return user
        candidatos = list(get_user_model().objects.filter(email__iexact=username, is_active=True)[:2])
        if len(candidatos) != 1:
            return None
        return super().authenticate(request, username=candidatos[0].get_username(), password=password, **kwargs)
