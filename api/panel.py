"""Panel de proyectos en la app móvil (HU-APP-20 a 22, VCF-APP_HU_CU_flujo-lims).

[Decisión Gerente 2026-12-09] Laboratorio abre en el mismo panel de escritorio
(`/proyectos/pendientes/`): el proyecto nace de una cotización aprobada y de él cuelgan las
muestras, los ensayos, los resultados y los informes. Las cifras salen de `proyectos/avance.py`
(avance por muestra, acción más urgente, pestañas y filtro de movimiento): un cambio ahí vale
para la web y la app. Lista blanca: sin montos, voucher, RUC ni código confidencial.
"""
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from proyectos.avance import (
    PERIODOS, calcular_avance, con_movimiento, contar_pestanas, filtro_fechas_panel, pestana_de,
    pestana_del_proyecto,
)
from proyectos.models import Proyecto
from trabajadores.permissions import trabajador_tiene_permiso

TAG = 'LIMS · Proyectos'
POR_PAGINA = 20
MAX_POR_PAGINA = 50

# Acciones que la app ya resuelve; el resto se muestra pero se hace en escritorio (por ahora).
ACCIONES_EN_APP = {'registrar', 'solicitud'}


def _exigir(user, codigo, texto):
    if not trabajador_tiene_permiso(user, codigo):
        raise PermissionDenied(texto)


def _consulta():
    return Proyecto.objects.select_related('cliente', 'cotizacion').filter(~Q(estado__in=['FINALIZADO', 'CANCELADO']))


def _avance(p):
    av = p.avance
    if av['sin_cotizacion']:
        return {'sin_cotizacion': True, 'porcentaje': 0, 'total': 0, 'registradas': 0, 'completo': False,
                'etapas': [], 'accion': None}
    accion = av['accion']
    return {
        'sin_cotizacion': False, 'porcentaje': av['porcentaje'], 'total': av['total'],
        'registradas': av['registradas'], 'completo': av['completo'],
        'etapas': [{'clave': e['clave'], 'etiqueta': e['etiqueta'], 'cantidad': e['cantidad'],
                    'permitido': e['url'] is not None} for e in av['etapas']],
        'accion': {
            'tipo': accion['tipo'], 'texto': accion['texto'], 'permitido': bool(accion['permiso']),
            'en_app': accion['tipo'] in ACCIONES_EN_APP,
        },
    }


def _datos(p):
    c = p.cotizacion
    return {
        'id': p.pk, 'codigo': p.codigo_proyecto, 'nombre': p.nombre_proyecto,
        'cliente': p.cliente.razon_social if p.cliente_id else '',
        'estado': p.estado, 'estado_visible': p.get_estado_display(),
        'fecha_inicio': p.fecha_inicio,
        'cotizacion': ({'id': c.pk, 'numero': c.numero_oferta, 'estado': c.estado, 'estado_visible': c.get_estado_display()}
                       if c else None),
        'pestana': pestana_del_proyecto(p),
        'avance': _avance(p),
    }


class PanelProyectosView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='lims_panel_proyectos', summary='Panel de proyectos (HU-APP-20)',
        description=(f'Proyectos abiertos con avance por muestra y su acción más urgente, de {POR_PAGINA} en {POR_PAGINA}. '
                     '`tab`: todos, muestras, ensayo, informes o completos. `periodo`: hoy (por defecto, movimiento del '
                     'día), todas o rango (con `desde` y `hasta`, AAAA-MM-DD). `q` busca en código, nombre y cliente. '
                     'Cada proyecto trae su cotización: el proyecto nace de una cotización aprobada.'),
        parameters=[OpenApiParameter('q', str), OpenApiParameter('tab', str), OpenApiParameter('periodo', str),
                    OpenApiParameter('desde', str), OpenApiParameter('hasta', str),
                    OpenApiParameter('pagina', int), OpenApiParameter('por_pagina', int)],
        responses={200: inline_serializer('PanelProyectos', {
            'pagina': serializers.IntegerField(), 'paginas': serializers.IntegerField(),
            'total': serializers.IntegerField(), 'hay_mas': serializers.BooleanField(),
            'periodo': serializers.DictField(), 'pestanas': serializers.ListField(child=serializers.DictField()),
            'resultados': serializers.ListField(child=serializers.DictField()),
        })},
    )
    def get(self, request):
        _exigir(request.user, 'proyectos.ver', 'No tienes permiso para ver proyectos.')
        q = (request.query_params.get('q') or '').strip()
        consulta = _consulta()
        if q:
            consulta = consulta.filter(Q(nombre_proyecto__icontains=q) | Q(codigo_proyecto__icontains=q)
                                       | Q(cliente__razon_social__icontains=q) | Q(cotizacion__numero_oferta__icontains=q))
        fechas = filtro_fechas_panel(request.query_params)
        consulta = con_movimiento(consulta, fechas['desde'], fechas['hasta'])
        proyectos = calcular_avance(consulta.order_by('-creado_en'), request.user)
        tab = pestana_de(request.query_params.get('tab'))
        pestanas = contar_pestanas(proyectos, tab)
        if tab != 'todos':
            proyectos = [p for p in proyectos if pestana_del_proyecto(p) == tab]
        try:
            por_pagina = min(max(int(request.query_params.get('por_pagina', POR_PAGINA)), 1), MAX_POR_PAGINA)
        except ValueError:
            por_pagina = POR_PAGINA
        pagina = Paginator(proyectos, por_pagina).get_page(request.query_params.get('pagina'))
        return Response({
            'pagina': pagina.number, 'paginas': pagina.paginator.num_pages, 'por_pagina': por_pagina,
            'total': pagina.paginator.count, 'hay_mas': pagina.has_next(),
            'periodo': {
                'clave': fechas['periodo'], 'desde': fechas['desde'], 'hasta': fechas['hasta'],
                'opciones': [{'clave': c, 'etiqueta': e} for c, e in PERIODOS],
            },
            'pestanas': [{'clave': t['clave'], 'etiqueta': t['etiqueta'], 'cantidad': t['cantidad']} for t in pestanas],
            'resultados': [_datos(p) for p in pagina.object_list],
        })


class MuestrasPrevistasSerializer(serializers.Serializer):
    muestras_previstas = serializers.IntegerField(min_value=0, max_value=100000)


class PanelProyectoView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='lims_panel_proyecto', summary='Detalle de un proyecto (HU-APP-21)',
        description='La cadena del proyecto: cotización → muestras → ensayos → informes, con el conteo de cada etapa y la '
                    'acción más urgente. Sin montos, voucher ni código confidencial.',
        responses={200: inline_serializer('PanelProyecto', {
            'id': serializers.IntegerField(), 'codigo': serializers.CharField(), 'nombre': serializers.CharField(),
            'cliente': serializers.CharField(), 'cotizacion': serializers.DictField(allow_null=True),
            'avance': serializers.DictField(),
        })},
    )
    def get(self, request, pk):
        _exigir(request.user, 'proyectos.ver', 'No tienes permiso para ver proyectos.')
        proyecto = get_object_or_404(Proyecto.objects.select_related('cliente', 'cotizacion'), pk=pk)
        calcular_avance([proyecto], request.user)
        return Response({
            **_datos(proyecto),
            'descripcion': proyecto.descripcion_proyecto or '',
            'puede_registrar_muestras': trabajador_tiene_permiso(request.user, 'muestras.crear'),
            'puede_ver_muestras': trabajador_tiene_permiso(request.user, 'muestras.ver'),
            'puede_autorizar_muestras': trabajador_tiene_permiso(request.user, 'muestras.exceder'),
            'puede_ver_ensayos': trabajador_tiene_permiso(request.user, 'ensayos.ver'),
            'puede_asignar_ensayos': trabajador_tiene_permiso(request.user, 'ensayos.crear'),
            'muestras_previstas': proyecto.numero_muestras or 0,
        })

    @extend_schema(
        tags=[TAG], operation_id='lims_panel_proyecto_muestras_previstas',
        summary='Corregir las muestras previstas del proyecto [Decisión Gerente 2026-12-10]',
        description='Al aprobar la cotización el proyecto prevé la suma de cantidades de sus ítems, que cuentan ensayos y '
                    'no muestras. Lo corrige quien tiene el permiso `muestras.exceder` (autoriza muestras adicionales); queda en la bitácora.',
        request=MuestrasPrevistasSerializer,
        responses={200: inline_serializer('PanelProyectoActualizado', {
            'id': serializers.IntegerField(), 'codigo': serializers.CharField(), 'nombre': serializers.CharField(),
            'cliente': serializers.CharField(), 'cotizacion': serializers.DictField(allow_null=True),
            'avance': serializers.DictField(), 'muestras_previstas': serializers.IntegerField(),
        })},
    )
    def patch(self, request, pk):
        _exigir(request.user, 'muestras.exceder', 'Cambiar las muestras previstas requiere el permiso «Autorizar muestras adicionales».')
        entrada = MuestrasPrevistasSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        nuevo = entrada.validated_data['muestras_previstas']
        with transaction.atomic():
            proyecto = get_object_or_404(Proyecto.objects.select_for_update(of=('self',)), pk=pk)
            antes = proyecto.numero_muestras or 0
            if nuevo != antes:
                proyecto.numero_muestras = nuevo
                proyecto.save(update_fields=['numero_muestras'])
                LogEntry.objects.log_action(
                    user_id=request.user.pk, content_type_id=ContentType.objects.get_for_model(Proyecto).pk,
                    object_id=proyecto.pk, object_repr=str(proyecto)[:200], action_flag=CHANGE,
                    change_message=f'App: muestras previstas {antes} → {nuevo}',
                )
        return self.get(request, pk)
