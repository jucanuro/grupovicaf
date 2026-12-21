"""Acceso directo desde el LIMS a capacitaciones.<dominio> (icono de la barra superior, como el correo)."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.urls import reverse

from . import acceso
from .enlaces import crear_enlace, url_capacitaciones
from .middleware import URLCONF


@login_required
def abrir(request):
    """Con perfil activo: enlace firmado de un solo uso que abre su sesión. Sin perfil: pantalla de ingreso."""
    if acceso.perfil_de(request.user) is None:
        return redirect(url_capacitaciones(request, reverse('ingresar', urlconf=URLCONF)))
    token = crear_enlace(request.user, reverse('portal', urlconf=URLCONF))
    return redirect(url_capacitaciones(request, reverse('entrar', urlconf=URLCONF), t=token))
