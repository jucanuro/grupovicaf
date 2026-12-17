"""Límite de intentos (login y similares) con el cache de Redis, por IP y por identidad.

La IP sale de la cabecera que pone nginx (X-Real-IP): gunicorn escucha en un socket unix y REMOTE_ADDR llega vacío,
así que usarlo juntaría a todo el mundo en una sola cuenta de intentos. Solo nginx llega al socket y pisa esa cabecera.
"""
from django.core.cache import cache

MAX_INTENTOS = 5
VENTANA_SEGUNDOS = 15 * 60


def ip_de(request):
    real = (request.META.get('HTTP_X_REAL_IP') or '').strip()
    if real:
        return real
    reenviada = (request.META.get('HTTP_X_FORWARDED_FOR') or '').split(',')[-1].strip()
    return reenviada or request.META.get('REMOTE_ADDR') or None


def _claves(prefijo, accion, request, identidad):
    claves = [f'{prefijo}:lim:{accion}:ip:{ip_de(request)}']
    if identidad:
        claves.append(f'{prefijo}:lim:{accion}:id:{identidad.strip().lower()}')
    return claves


def bloqueado(prefijo, accion, request, identidad=''):
    return any((cache.get(c) or 0) >= MAX_INTENTOS for c in _claves(prefijo, accion, request, identidad))


def sumar(prefijo, accion, request, identidad=''):
    for c in _claves(prefijo, accion, request, identidad):
        if cache.add(c, 1, VENTANA_SEGUNDOS):
            continue
        try:
            cache.incr(c)
        except ValueError:
            cache.set(c, 1, VENTANA_SEGUNDOS)


def limpiar(prefijo, accion, request, identidad=''):
    cache.delete_many(_claves(prefijo, accion, request, identidad))
