"""Límite de intentos del portal (login, registro, recuperar clave, invitación): ver core/limites.py."""
from core import limites as _l

MAX_INTENTOS = _l.MAX_INTENTOS
VENTANA_SEGUNDOS = _l.VENTANA_SEGUNDOS


def ip_de(request):
    return _l.ip_de(request)


def bloqueado(accion, request, identidad=''):
    return _l.bloqueado('portal', accion, request, identidad)


def sumar(accion, request, identidad=''):
    _l.sumar('portal', accion, request, identidad)


def limpiar(accion, request, identidad=''):
    _l.limpiar('portal', accion, request, identidad)
