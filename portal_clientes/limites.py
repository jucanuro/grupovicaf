"""Límite de intentos (login, registro, recuperar clave) con el cache de Redis."""
from django.core.cache import cache

MAX_INTENTOS = 5
VENTANA_SEGUNDOS = 15 * 60


def ip_de(request):
    return request.META.get('REMOTE_ADDR') or None


def _claves(accion, request, identidad):
    claves = [f'portal:lim:{accion}:ip:{ip_de(request)}']
    if identidad:
        claves.append(f'portal:lim:{accion}:id:{identidad.strip().lower()}')
    return claves


def bloqueado(accion, request, identidad=''):
    return any((cache.get(c) or 0) >= MAX_INTENTOS for c in _claves(accion, request, identidad))


def sumar(accion, request, identidad=''):
    for c in _claves(accion, request, identidad):
        if cache.add(c, 1, VENTANA_SEGUNDOS):
            continue
        try:
            cache.incr(c)
        except ValueError:
            cache.set(c, 1, VENTANA_SEGUNDOS)


def limpiar(accion, request, identidad=''):
    cache.delete_many(_claves(accion, request, identidad))
