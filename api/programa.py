"""Programa del día, «Medir y pesar todas» y Mis ensayos en la app (HU-APP-30 a 32, Entrega A).

[Decisión Gerente 2026-12-10] La app hace exactamente lo de escritorio: el programa sale de
`proyectos/programa.py` (fecha prevista = moldeo + edad, si no la programada de la recepción; atrasadas
solo en el programa de hoy; una hoja por cliente), las medidas de `proyectos/medidas_lote.py` (mismos
rangos, fecha mínima, sin resultados vacíos, trazabilidad) y Mis ensayos de `proyectos/mis_ensayos.py`.
Permisos: `ensayos.ver` (programa y hoja) y `ensayos.registrar` (medidas y Mis ensayos), como la web.
El técnico que no ve todos los ensayos ve el código confidencial del cliente, no su nombre. El registro de
cada probeta (sesión, fotos, carga, rotura) es la Entrega B: por ahora se hace en escritorio.
"""
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.utils import timezone
from django.utils.datastructures import MultiValueDict
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from proyectos import medidas_lote, mis_ensayos, programa
from proyectos.models import InformeFinal, SesionEnsayo
from trabajadores.models import TrabajadorProfile
from trabajadores.permissions import trabajador_tiene_permiso, ve_todos_los_ensayos

from .serializers import ErrorSerializer

TAG = 'LIMS · Programa del día'
ERROR_400 = OpenApiResponse(ErrorSerializer, description='Pedido no válido; el mensaje se muestra tal cual.')
PERMISO_REGISTRAR = 'ensayos.registrar'


def _exigir(user, codigo, texto):
    if not trabajador_tiene_permiso(user, codigo):
        raise PermissionDenied(texto)


def _iso(d):
    return d.isoformat() if d else None


def _perfil(user):
    try:
        return user.trabajadorprofile
    except TrabajadorProfile.DoesNotExist:
        return None


def _ejecutor(user, detalle):
    """Como `views_compresion._ejecutor`: quien ve todo registra a nombre del técnico asignado."""
    propio = _perfil(user)
    asignado = detalle.tecnico_asignado
    if asignado and asignado.user_id != user.pk and ve_todos_los_ensayos(user):
        return asignado
    return propio


def _sesion(s):
    if s is None:
        return None
    return {
        'fecha': _iso(s.fecha),
        'temperatura_inicial': str(s.temperatura_inicial) if s.temperatura_inicial is not None else None,
        'humedad_inicial': str(s.humedad_inicial) if s.humedad_inicial is not None else None,
        'terminadas': s.ensayos.count(),
        'equipos': [e.codigo for e in (s.prensa, s.balanza, s.vernier, s.termohigrometro, s.cuna, s.escuadra) if e],
    }


def _fecha_url(texto):
    fecha = programa.leer_fecha(texto, None)
    if fecha is None:
        raise Http404('Fecha no válida.')
    return fecha


class ProgramaDiaView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='lims_programa_dia', summary='Programa de ensayos del día (HU-APP-30)',
        description='Como `/proyectos/programa/`: una hoja por cliente con las probetas de compresión que tocan ese día '
                    '(hoy suma las atrasadas), con probetas, rotas, atrasadas y las pendientes sin fecha. `fecha` AAAA-MM-DD; '
                    'sin ella, hoy.',
        parameters=[OpenApiParameter('fecha', str)],
        responses={200: OpenApiResponse(description='Programa del día.')},
    )
    def get(self, request):
        _exigir(request.user, 'ensayos.ver', 'No tienes permiso para ver ensayos.')
        hoy = timezone.localdate()
        fecha = programa.leer_fecha(request.query_params.get('fecha'), hoy)
        ve_todos = ve_todos_los_ensayos(request.user)
        del_dia, atrasadas, sin_fecha = programa.lineas_del_dia(request.user, fecha, hoy)
        grupos = programa.agrupar_por_cliente(atrasadas + del_dia, ve_nombre=ve_todos)
        return Response({
            'fecha': _iso(fecha), 'hoy': _iso(hoy), 'es_hoy': fecha == hoy,
            'anterior': _iso(fecha - timedelta(days=1)), 'siguiente': _iso(fecha + timedelta(days=1)),
            'total': sum(g['total'] for g in grupos), 'rotas': sum(g['rotas'] for g in grupos),
            'atrasadas': len(atrasadas),
            'grupos': [{
                'cliente_id': g['cliente_id'], 'nombre': g['nombre'],
                'solicitudes': [s.codigo_solicitud for s in g['solicitudes']],
                'total': g['total'], 'rotas': g['rotas'], 'medidas': g['medidas'], 'atrasadas': g['atrasadas'],
                'edades': g['edades'], 'porcentaje': g['porcentaje'],
            } for g in grupos],
            'sin_fecha': [{'muestra': d.muestra.codigo_laboratorio, 'solicitud': d.solicitud.codigo_solicitud}
                          for d in sin_fecha[:50]],
            'sin_fecha_total': len(sin_fecha),
            'puede_registrar': trabajador_tiene_permiso(request.user, PERMISO_REGISTRAR),
        })


class HojaClienteView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='lims_programa_cliente', summary='Hoja del día de un cliente (HU-APP-31)',
        description='Como `/proyectos/programa/<fecha>/cliente/<id>/`: las probetas (atrasadas primero) con código, ID '
                    'cliente, elemento, f\'c, moldeo, edad, solicitud, técnico y estado; la sesión de cada técnico y, para '
                    'quien ve todos los ensayos, la revisión por solicitud. 404 si no tiene probetas tuyas ese día.',
        responses={200: OpenApiResponse(description='Hoja del cliente.')},
    )
    def get(self, request, fecha, cliente_id):
        _exigir(request.user, 'ensayos.ver', 'No tienes permiso para ver ensayos.')
        fecha = _fecha_url(fecha)
        lineas = programa.hoja_cliente(request.user, fecha, cliente_id, timezone.localdate())
        if not lineas:
            raise Http404('Ese cliente no tiene probetas tuyas en el programa de ese día.')
        ve_todos = ve_todos_los_ensayos(request.user)
        grupo = programa.agrupar_por_cliente(lineas, ve_nombre=ve_todos)[0]
        propio = _perfil(request.user)
        tecnicos = {}
        for d in lineas:
            if d.estado != programa.ESTADO_TERMINADA:
                ejecutor = _ejecutor(request.user, d)
                if ejecutor is not None:
                    tecnicos[ejecutor.pk] = ejecutor
        informes = dict(InformeFinal.objects.filter(solicitud__in=grupo['solicitudes'])
                        .values_list('solicitud_id', 'codigo_informe'))
        pendientes = [d for d in lineas if d.estado != programa.ESTADO_TERMINADA]
        return Response({
            'fecha': _iso(fecha), 'hoy': _iso(timezone.localdate()),
            'cliente_id': grupo['cliente_id'], 'nombre': grupo['nombre'],
            'total': grupo['total'], 'rotas': grupo['rotas'],
            'solicitudes': [s.codigo_solicitud for s in grupo['solicitudes']],
            'pendientes': len(pendientes),
            'por_medir': sum(1 for d in lineas if d.estado == programa.ESTADO_POR_MEDIR),
            'lineas': [{
                'id': d.pk,
                'codigo': d.muestra.codigo_laboratorio,
                'codigo_cliente': d.muestra.codigo_cliente or '',
                'elemento': d.muestra.elemento_estructural or '',
                'fc_diseno': f'{d.muestra.fc_diseno:.0f}' if d.muestra.fc_diseno is not None else None,
                'moldeo': _iso(d.muestra.fecha_fabricacion),
                'edad_dias': d.muestra.edad_ensayo_dias,
                'atrasada': d.atrasada, 'prevista': _iso(d.prevista),
                'solicitud': d.solicitud.codigo_solicitud,
                'tecnico': d.tecnico_asignado.nombre_completo if d.tecnico_asignado_id else '',
                'estado': d.estado, 'estado_texto': d.estado_texto,
            } for d in lineas],
            'sesiones': [{
                'tecnico': t.nombre_completo, 'propia': t == propio, 'sesion': _sesion(SesionEnsayo.abierta_de(t)),
            } for t in tecnicos.values()],
            'revision': [{
                'codigo': s.codigo_solicitud, 'estado': s.estado, 'estado_visible': s.get_estado_display().capitalize(),
                'informe': informes.get(s.pk),
            } for s in grupo['solicitudes']] if ve_todos else [],
            'puede_registrar': trabajador_tiene_permiso(request.user, PERMISO_REGISTRAR),
            've_todos': ve_todos,
        })


def _lineas_medidas(request, fecha):
    """Las probetas por medir de la hoja (sin las terminadas), con su ensayo anotado, como `programa_medidas`."""
    lineas = [d for d in programa.hoja_cliente(request.user, fecha['programa'], fecha['cliente'], timezone.localdate())
              if d.estado != programa.ESTADO_TERMINADA]
    if not lineas:
        raise Http404('No quedan probetas por medir en esta hoja.')
    return lineas


class MedidasSerializer(serializers.Serializer):
    autoguardar = serializers.BooleanField(required=False, default=False,
                                           help_text='true: guarda en silencio lo válido y avisa lo omitido (al salir de cada '
                                                     'campo); false: «Guardar medidas», valida todo o nada.')
    fecha_ensayo = serializers.CharField(required=False, allow_blank=True, default='')
    valores = serializers.DictField(
        child=serializers.DictField(child=serializers.CharField(allow_blank=True, allow_null=True)), required=False,
        default=dict, help_text='{detalle_id: {masa_g, d1, d2, l1, l2, l3}} como texto (acepta coma decimal).')


class MedidasView(APIView):
    def _origen(self, request, **kw):
        """(líneas, título, fecha inicial) de la hoja del día; la solicitud lo cambia (MedidasSolicitudView)."""
        fecha_programa = _fecha_url(kw['fecha'])
        lineas = _lineas_medidas(request, {'programa': fecha_programa, 'cliente': kw['cliente_id']})
        return lineas, f'Programa del {fecha_programa:%d/%m/%Y}', min(fecha_programa, timezone.localdate())

    @extend_schema(
        tags=[TAG], operation_id='lims_programa_medidas', summary='«Medir y pesar todas» de la hoja (HU-APP-32)',
        description='Masa (g), D1-D2 y L1-L3 (mm) de las probetas no terminadas de la hoja del día, con la fecha de ensayo.',
        responses={200: OpenApiResponse(description='Filas y fecha.')},
    )
    def get(self, request, **kw):
        _exigir(request.user, PERMISO_REGISTRAR, 'No tienes permiso para registrar ensayos.')
        lineas, titulo, inicial = self._origen(request, **kw)
        nombres = medidas_lote.etiquetas()
        hoy = timezone.localdate()
        return Response({
            'titulo': titulo,
            'fecha_ensayo': _iso(medidas_lote.fecha_actual(lineas, inicial)),
            'hoy': _iso(hoy),
            'campos': [{'campo': c, 'etiqueta': nombres[c].split(' (')[0]} for c in medidas_lote.CAMPOS_MEDIDAS_LOTE],
            'filas': [{
                'id': d.pk, 'codigo': d.muestra.codigo_laboratorio,
                'terminado': bool(d.ensayo and d.ensayo.terminado),
                'valores': {c: (None if d.ensayo is None or getattr(d.ensayo, c) is None else str(getattr(d.ensayo, c)))
                            for c in medidas_lote.CAMPOS_MEDIDAS_LOTE},
            } for d in lineas],
        })

    @extend_schema(
        tags=[TAG], operation_id='lims_programa_medidas_guardar', summary='Guardar medidas (autoguardado o «Guardar»)',
        description='La misma regla de escritorio (`proyectos/medidas_lote.py`): rangos, fecha no futura ni anterior a la '
                    'recepción, sin resultados vacíos, lo terminado no se toca y cada corrección queda en la trazabilidad.',
        request=MedidasSerializer,
        responses={200: inline_serializer('MedidasGuardadas', {
            'ok': serializers.BooleanField(), 'hora': serializers.CharField(), 'guardadas': serializers.IntegerField(),
            'omitidos': serializers.ListField(child=serializers.CharField()),
            'errores': serializers.ListField(child=serializers.CharField())}), 400: ERROR_400},
    )
    def post(self, request, **kw):
        _exigir(request.user, PERMISO_REGISTRAR, 'No tienes permiso para registrar ensayos.')
        lineas = self._origen(request, **kw)[0]
        entrada = MedidasSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        datos = MultiValueDict()
        datos['fecha_ensayo'] = d['fecha_ensayo'] or ''
        for detalle_id, campos in d['valores'].items():
            for campo, valor in campos.items():
                if campo in medidas_lote.CAMPOS_MEDIDAS_LOTE:
                    datos[f'{campo}-{detalle_id}'] = '' if valor is None else str(valor)
        hora = timezone.localtime().strftime('%H:%M')
        if d['autoguardar']:
            omitidos = medidas_lote.autoguardar(request.user, lineas, datos)
            return Response({'ok': True, 'hora': hora, 'guardadas': 0, 'omitidos': omitidos, 'errores': []})
        guardadas, errores = medidas_lote.guardar(request.user, lineas, datos)
        status = 400 if errores else 200
        return Response({'ok': not errores, 'hora': hora, 'guardadas': guardadas, 'omitidos': [], 'errores': errores,
                         **({'detail': errores[0]} if errores else {})}, status=status)


class MedidasSolicitudView(MedidasView):
    """«Medir y pesar todas primero» de la solicitud (`/proyectos/resultados/solicitud/<id>/medidas/`), misma regla."""

    def _origen(self, request, **kw):
        from proyectos.models import SolicitudEnsayo
        from proyectos.views_compresion import lineas_medidas_solicitud
        solicitud = SolicitudEnsayo.objects.filter(pk=kw['pk']).first()
        lineas = lineas_medidas_solicitud(request.user, solicitud) if solicitud else []
        if not lineas:
            raise Http404('Esta solicitud no tiene probetas de compresión tuyas para medir.')
        return lineas, solicitud.codigo_solicitud, None

    @extend_schema(tags=[TAG], operation_id='lims_solicitud_medidas', summary='«Medir y pesar todas» de la solicitud',
                   responses={200: OpenApiResponse(description='Filas y fecha.')})
    def get(self, request, **kw):
        return super().get(request, **kw)

    @extend_schema(tags=[TAG], operation_id='lims_solicitud_medidas_guardar', summary='Guardar medidas de la solicitud',
                   request=MedidasSerializer, responses={200: OpenApiResponse(description='Resultado.'), 400: ERROR_400})
    def post(self, request, **kw):
        return super().post(request, **kw)


class MisEnsayosView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='lims_mis_ensayos', summary='Mis ensayos: pendientes y terminados (HU-APP-30)',
        description='Como «Resultados de ensayo» (`/proyectos/resultados/`): `vista` pendientes (por fecha de entrega) o '
                    'terminados (por día en que se terminaron, más recientes primero), hasta 200; `recepcion` filtra. '
                    'Cada fila trae su estado como la web (Por revisar, Aprobado, Terminado, Devuelta, En curso · Continuar, '
                    'Atrasado, Pendiente) y la sesión abierta del usuario.',
        parameters=[OpenApiParameter('vista', str, enum=['pendientes', 'terminados']), OpenApiParameter('recepcion', int)],
        responses={200: OpenApiResponse(description='Lista de Mis ensayos.')},
    )
    def get(self, request):
        _exigir(request.user, PERMISO_REGISTRAR, 'No tienes permiso para registrar ensayos.')
        datos = mis_ensayos.listar(request.user, request.query_params.get('vista', 'pendientes'),
                                   request.query_params.get('recepcion', ''))
        hoy = timezone.localdate()
        filas = []
        for d in datos['detalles']:
            estado, texto = mis_ensayos.estado_visible(d, hoy)
            filas.append({
                'id': d.pk, 'codigo': d.muestra.codigo_laboratorio, 'plantilla': d.plantilla,
                'ensayo': 'Compresión de probeta' if d.plantilla == 'compresion' else (d.descripcion_ensayo or d.norma),
                'solicitud': d.solicitud.codigo_solicitud, 'norma': d.norma or '',
                'entrega': _iso(d.fecha_entrega_programada), 'grupo': _iso(d.fecha_grupo),
                'fotos': d.n_fotos, 'fotos_total': d.total_fotos,
                'estado': estado, 'estado_texto': texto, 'en_curso': d.en_curso, 'por_revisar': d.por_revisar,
            })
        perfil = _perfil(request.user)
        return Response({
            'vista': datos['vista'], 'hoy': _iso(hoy),
            'n_pendientes': datos['n_pendientes'], 'n_terminados': datos['n_terminados'], 'n_en_curso': datos['n_en_curso'],
            'resultados': filas,
            'sesion': _sesion(SesionEnsayo.abierta_de(perfil)),
            'puede_abrir_sesion': perfil is not None,
        })
