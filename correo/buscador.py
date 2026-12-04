"""Filtros de la búsqueda de correo (pantalla «Buscar» de la web y API de la app).

Siempre parte de `mensajes_visibles(user)`: nunca busca fuera de las cuentas
del usuario. Sin borradores; Papelera y No deseado solo si se piden.
"""
from django.db.models import Q
from django.utils.dateparse import parse_date

from . import busqueda
from .cuentas import mensajes_visibles
from .models import Mensaje

FILTROS = ('q', 'cuenta', 'carpeta', 'de', 'para', 'desde', 'hasta', 'adjunto', 'participante')
MAXIMO = 100


def buscar_mensajes(user, g):
    """(queryset ordenado, hay_filtros) para los parámetros `g` (dict o QueryDict).

    Sin ningún filtro devuelve (queryset vacío, False): no se lista todo el correo.
    """
    resultados = mensajes_visibles(user).exclude(estado_envio=Mensaje.BORRADOR) \
        .select_related('cuenta', 'carpeta', 'hilo')
    if g.get('cuenta'):
        resultados = resultados.filter(cuenta__slug=g['cuenta'])
    if g.get('carpeta'):
        resultados = resultados.filter(carpeta__tipo=g['carpeta'])
    else:
        resultados = resultados.exclude(carpeta__tipo__in=['papelera', 'spam'])
    if g.get('de'):
        resultados = resultados.filter(Q(de__icontains=g['de']) | Q(de_nombre__icontains=g['de']))
    if g.get('para'):
        resultados = busqueda.filtrar_direccion(resultados, 'para', g['para'])
    if parse_date(g.get('desde') or ''):
        resultados = resultados.filter(fecha__date__gte=parse_date(g['desde']))
    if parse_date(g.get('hasta') or ''):
        resultados = resultados.filter(fecha__date__lte=parse_date(g['hasta']))
    if g.get('adjunto') == '1':
        resultados = resultados.filter(tiene_adjuntos=True)
    if (g.get('participante') or '').isdigit():
        resultados = resultados.filter(
            Q(hilo__eventos__usuario_id=int(g['participante'])) | Q(creado_por_id=int(g['participante']))
        ).distinct()
    hay_filtros = any(g.get(k) for k in FILTROS)
    if not hay_filtros:
        return resultados.none(), False
    resultados = busqueda.buscar(resultados, g.get('q')) if g.get('q') else resultados.order_by('-fecha')
    return resultados, True
