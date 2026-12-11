"""Inicio (dashboard del LIMS) en la app móvil (HU-APP-10 a 14, VCF-APP_HU_CU_dashboard).

[Decisión Gerente 2026-12-09] Paridad con el dashboard web: las cifras salen de
`core.dashboard` (`resolver_periodo` + `construir_dashboard`), sin reglas propias; lo ve
todo usuario activo, como la web, y las vencidas del técnico se filtran a lo suyo
(REQ-LIMS-15). La respuesta es una lista blanca armada a mano: sin montos, RUC, código
confidencial ni nombres de clientes (reglas 2 y 3 de CLAUDE.md).
"""
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from core.dashboard import PERIODOS, construir_dashboard, resolver_periodo

TAG = 'LIMS'


def _serie(filas, *claves):
    return [{c: f[c] for c in claves} for f in filas]


def datos_dashboard(periodo, user, hoy):
    """Lo que la app dibuja, a partir del mismo cálculo de la web."""
    d = construir_dashboard(periodo, user, hoy)
    com, cli, lab, pro, inf = d['comercial'], d['clientes'], d['laboratorio'], d['proyectos'], d['informes']
    return {
        'periodo': {
            'clave': periodo.clave, 'desde': periodo.desde.isoformat(), 'hasta': periodo.hasta.isoformat(),
            'opciones': [{'clave': c, 'etiqueta': e} for c, e in PERIODOS],
        },
        'generado': timezone.now().isoformat(),
        'clientes': {
            'total': cli['total'], 'nuevos_periodo': cli['nuevos_periodo'],
            'nuevos_por_mes': [v['cantidad'] for v in cli['sparkline_valores']],
        },
        'comercial': {
            'tiene_datos': com['tiene_datos'],
            'emitidas': com['emitidas'], 'emitidas_anterior': com['emitidas_anterior'],
            'diferencia': com['diferencia'], 'tendencia': com['tendencia'],
            'pendientes': com['pendientes'], 'enviadas': com['enviadas'], 'en_gestion': com['en_gestion'],
            'aceptadas': com['aceptadas'], 'rechazadas': com['rechazadas'], 'anuladas': com['anuladas'],
            'decididas': com['decididas'],
            'tasa_aceptacion': com['tasa_aceptacion'], 'conversion_global': com['conversion_global'],
            'pct_enviadas': com['pct_enviadas'], 'pct_aceptadas_de_enviadas': com['pct_aceptadas_de_enviadas'],
            'emitidas_por_mes': com['emitidas_por_mes'],
            'tasa_por_mes': com['tasa_por_mes'],
            'por_mes': _serie(com['por_mes'], 'etiqueta', 'etiqueta_larga', 'aceptadas', 'en_gestion', 'perdidas',
                              'total'),
        },
        'laboratorio': {
            'tiene_datos': lab['tiene_datos'],
            'solicitudes_total': lab['solicitudes_total'],
            'segmentos': _serie(lab['segmentos'], 'clave', 'etiqueta', 'cantidad', 'porcentaje'),
            'vencidas_total': lab['vencidas_total'],
            'vencidas': _serie(lab['vencidas'], 'codigo', 'dias_atraso'),
            'ensayos_semana_total': lab['ensayos_semana_total'],
            'ensayos_semana': _serie(lab['ensayos_semana'], 'etiqueta', 'etiqueta_larga', 'cantidad'),
        },
        'proyectos': {
            'tiene_datos': pro['tiene_datos'], 'total': pro['total'],
            'etapas': _serie(pro['etapas'], 'clave', 'etiqueta', 'cantidad'),
        },
        'informes': {
            'por_enviar': inf['por_enviar'], 'emitidos_periodo': inf['emitidos_periodo'],
            'emitidos_por_mes': inf['emitidos_por_mes'],
        },
    }


class DashboardView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='lims_dashboard', summary='Dashboard del laboratorio (pestaña Inicio)',
        description=('Mismas cifras que /dashboard/ del LIMS web. `periodo`: mes, 6m (por defecto), 12m o rango '
                     '(con `desde` y `hasta` ISO; invertidas se ordenan, inválidas caen a 6m). Las vencidas no '
                     'dependen del periodo y, para quien no ve todos los ensayos, solo cuentan las suyas. '
                     '`tasa_aceptacion` es null si nada se decidió.'),
        parameters=[OpenApiParameter('periodo', str, enum=[c for c, _ in PERIODOS]),
                    OpenApiParameter('desde', str), OpenApiParameter('hasta', str)],
        responses={200: inline_serializer('Dashboard', {
            'periodo': serializers.DictField(), 'generado': serializers.DateTimeField(),
            'clientes': serializers.DictField(), 'comercial': serializers.DictField(),
            'laboratorio': serializers.DictField(), 'proyectos': serializers.DictField(),
            'informes': serializers.DictField(),
        })},
    )
    def get(self, request):
        hoy = timezone.localdate()
        return Response(datos_dashboard(resolver_periodo(request.query_params, hoy), request.user, hoy))
