"""Permisos comunes de la API."""
from rest_framework.permissions import BasePermission

from trabajadores.models import TrabajadorProfile


class SinClaveTemporal(BasePermission):
    """Igual que ``core.middleware.ClaveTemporalMiddleware`` en el LIMS web:
    con contraseña temporal solo se puede ver «quién soy» y cambiar la clave.
    Es parte de los permisos por defecto, así que todo endpoint nuevo lo hereda.
    """
    message = 'Debes cambiar tu contraseña temporal antes de continuar.'
    code = 'debe_cambiar_clave'

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return True  # IsAuthenticated responde antes
        return not TrabajadorProfile.objects.filter(user=user, debe_cambiar_clave=True).exists()
