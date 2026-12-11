"""Ensayos del proyecto en la app móvil: solicitud de ensayo (HU-APP-23 a 26).

[Decisión Gerente 2026-12-10] Como en escritorio, los ensayos cuelgan del proyecto: sus muestras
se asignan a una solicitud de ensayo (una fila por ensayo de la cotización, varias muestras a la
vez, técnico y entrega), se corrige lo ya asignado, se registran incidencias y se inicia. Las reglas
salen de `proyectos/solicitudes.py` (también las usa `gestionar_solicitud_ensayo`) y los permisos son
los mismos `ensayos.ver/crear/editar` y «ver todos los ensayos». Lista blanca: sin montos, RUC ni
código confidencial (el técnico que no ve todos los ensayos ve el código confidencial en lugar del nombre,
como la web).
"""
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.datastructures import MultiValueDict
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from proyectos.avance import filtrar_por_proyecto
from proyectos.models import MuestraDetalle, Proyecto, ResultadoEnsayo, SolicitudEnsayo
from proyectos.solicitudes import (
    ETAPAS_SOLICITUD, ORDEN_ETAPAS_LISTA, SEGUNDOS_PDF, SolicitudInvalida, estado_asignacion, etapa_solicitud,
    guardar_solicitud, iniciar_solicitud, puede_ver_solicitud, resumen_solicitud, token_pdf,
)
from servicios.models import Servicio
from trabajadores.models import TrabajadorProfile
from trabajadores.permissions import nombre_cliente_visible, trabajador_tiene_permiso, ve_todos_los_ensayos

from .serializers import ErrorSerializer

TAG = 'LIMS · Ensayos'
CLAVE_SEGUNDOS = 24 * 3600
ERROR_400 = OpenApiResponse(ErrorSerializer, description='Pedido no válido; el mensaje se muestra tal cual.')
ESTADOS_VISIBLES = {'pendiente': 'Pendiente', 'proceso': 'En proceso', 'finalizado': 'Finalizado'}


def _exigir(user, codigo, texto):
    if not trabajador_tiene_permiso(user, codigo):
        raise PermissionDenied(texto)


def _fecha(d):
    return d.isoformat() if d else None


def _consulta_solicitudes():
    return SolicitudEnsayo.objects.select_related('cotizacion__cliente').annotate(
        n_ensayos=Count('detalles', distinct=True),
        n_terminados=Count(
            'detalles__resultado',
            filter=Q(detalles__resultado__estado__in=ResultadoEnsayo.ESTADOS_CERRADOS),
            distinct=True,
        ),
    )


def _fila(s, user, ve_todos):
    etapa = etapa_solicitud(s)
    return {
        'id': s.pk, 'codigo': s.codigo_solicitud,
        'estado': s.estado, 'estado_visible': ESTADOS_VISIBLES.get(s.estado, s.estado),
        'etapa': etapa, 'etapa_visible': dict(ETAPAS_SOLICITUD)[etapa],
        'cliente': nombre_cliente_visible(user, s.cotizacion.cliente if s.cotizacion_id else None, ve_todos),
        'cotizacion': s.cotizacion.numero_oferta if s.cotizacion_id else '',
        'fecha_solicitud': _fecha(s.fecha_solicitud), 'fecha_entrega': _fecha(s.fecha_entrega_programada),
        'ensayos': s.n_ensayos, 'terminados': s.n_terminados,
        'avance': round(s.n_terminados * 100 / s.n_ensayos) if s.n_ensayos else 0,
        'puede_iniciar': s.estado == 'pendiente' and s.n_ensayos > 0 and trabajador_tiene_permiso(user, 'ensayos.editar'),
    }


def _detalle(s, user):
    """Cabecera, líneas agrupadas por ensayo e incidencias."""
    ve_todos = ve_todos_los_ensayos(user)
    s = _consulta_solicitudes().get(pk=s.pk)
    lineas = s.detalles.select_related('muestra__tipo_muestra', 'tecnico_asignado', 'resultado').order_by('id')
    if not ve_todos:
        lineas = lineas.filter(tecnico_asignado__user=user)
    grupos, orden = {}, []
    for d in lineas:
        clave = d.servicio_cotizado_id
        if clave not in grupos:
            grupos[clave] = {'ensayo': d.descripcion_ensayo, 'norma': d.norma or '', 'metodo': d.metodo or '', 'lineas': []}
            orden.append(clave)
        resultado = getattr(d, 'resultado', None)
        grupos[clave]['lineas'].append({
            'id': d.pk,
            'muestra': d.muestra.codigo_laboratorio if d.muestra_id else '',
            'tipo_muestra': d.muestra.tipo_muestra.nombre if d.muestra_id else '',
            'tecnico': d.tecnico_asignado.nombre_completo if d.tecnico_asignado_id else '',
            'fecha_entrega': _fecha(d.fecha_entrega_programada),
            'resultado': resultado.estado if resultado else None,
            'terminado': bool(resultado and resultado.estado in ResultadoEnsayo.ESTADOS_CERRADOS),
        })
    incidencias = [{
        'detalle': i.detalle_incidencia,
        'fecha': timezone.localtime(i.fecha_ocurrencia).isoformat() if i.fecha_ocurrencia else None,
        'cliente': i.representante_cliente or '',
        'responsable': i.representante_laboratorio.nombre_completo if i.representante_laboratorio_id else '',
        'autorizada': i.esta_autorizada,
    } for i in s.incidencias.select_related('representante_laboratorio').order_by('fecha_ocurrencia')]
    proyecto = Proyecto.objects.filter(cotizacion_id=s.cotizacion_id).only('id', 'codigo_proyecto').first()
    return {
        **_fila(s, user, ve_todos),
        'proyecto': {'id': proyecto.pk, 'codigo': proyecto.codigo_proyecto} if proyecto else None,
        'elaborado_por': s.elaborado_por.nombre_completo if s.elaborado_por_id else '',
        'grupos': [grupos[k] for k in orden],
        'incidencias': incidencias,
        'puede_asignar': trabajador_tiene_permiso(user, 'ensayos.crear'),
    }


def _proyecto(pk):
    return get_object_or_404(Proyecto.objects.select_related('cotizacion__cliente'), pk=pk)


class SolicitudesProyectoView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='lims_proyecto_solicitudes', summary='Solicitudes de ensayo del proyecto (HU-APP-23)',
        description='Las mismas etapas y orden de la lista de escritorio: por registrar → en proceso → por iniciar → '
                    'terminados. Quien no ve todos los ensayos solo ve las solicitudes donde tiene alguno asignado.',
        responses={200: inline_serializer('SolicitudesProyecto', {
            'etapas': serializers.ListField(child=serializers.DictField()),
            'resultados': serializers.ListField(child=serializers.DictField()),
            'puede_asignar': serializers.BooleanField(), 'muestras_sin_ensayo': serializers.IntegerField(),
        })},
    )
    def get(self, request, pk):
        _exigir(request.user, 'ensayos.ver', 'No tienes permiso para ver solicitudes de ensayo.')
        proyecto = _proyecto(pk)
        ve_todos = ve_todos_los_ensayos(request.user)
        consulta = filtrar_por_proyecto(_consulta_solicitudes(), proyecto)
        if not ve_todos:
            consulta = consulta.filter(detalles__tecnico_asignado__user=request.user).distinct()
        lista = sorted(consulta.order_by('fecha_entrega_programada', '-id'),
                       key=lambda s: ORDEN_ETAPAS_LISTA[etapa_solicitud(s)])
        filas = [_fila(s, request.user, ve_todos) for s in lista]
        sin_ensayo = 0
        if proyecto.cotizacion_id:
            sin_ensayo = MuestraDetalle.objects.filter(recepcion__cotizacion_id=proyecto.cotizacion_id,
                                                      detallesolicitudensayo__isnull=True).count()
        return Response({
            'etapas': [{'clave': c, 'etiqueta': e, 'cantidad': sum(1 for f in filas if f['etapa'] == c)}
                       for c, e in ETAPAS_SOLICITUD],
            'resultados': filas,
            'puede_asignar': bool(proyecto.cotizacion_id) and trabajador_tiene_permiso(request.user, 'ensayos.crear'),
            'muestras_sin_ensayo': sin_ensayo,
        })


class LineaSerializer(serializers.Serializer):
    muestra_id = serializers.IntegerField()
    servicio = serializers.CharField(max_length=20, help_text='Id de la línea de la cotización, o «x<id del servicio>» '
                                                              'para un ensayo adicional del catálogo (ensayos.editar).')
    norma = serializers.CharField(max_length=255, allow_blank=True, required=False, default='')
    metodo = serializers.CharField(max_length=100, allow_blank=True, required=False, default='')
    tecnico_id = serializers.IntegerField()
    entrega = serializers.DateField()


class EdicionSerializer(serializers.Serializer):
    detalle_id = serializers.IntegerField()
    tecnico_id = serializers.IntegerField()
    entrega = serializers.DateField()


class IncidenciaSerializer(serializers.Serializer):
    detalle = serializers.CharField(max_length=4000)
    fecha = serializers.DateTimeField(required=False, allow_null=True)
    cliente = serializers.CharField(max_length=255, allow_blank=True, required=False, default='')
    responsable_id = serializers.IntegerField(required=False, allow_null=True)
    autorizada = serializers.BooleanField(required=False, default=False)


class AsignacionSerializer(serializers.Serializer):
    fecha_solicitud = serializers.DateField(required=False, allow_null=True)
    fecha_entrega = serializers.DateField(error_messages={
        'required': 'Indica la entrega programada (o el plazo en días).',
        'null': 'Indica la entrega programada (o el plazo en días).'})
    lineas = LineaSerializer(many=True, required=False, default=list, max_length=2000)
    ediciones = EdicionSerializer(many=True, required=False, default=list, max_length=2000)
    quitar = serializers.ListField(child=serializers.IntegerField(), required=False, default=list, max_length=2000)
    incidencias = IncidenciaSerializer(many=True, required=False, default=list, max_length=50)
    clave = serializers.CharField(max_length=64, required=False, allow_blank=True,
                                  help_text='UUID de la app: si reintenta con la misma clave, no se guarda dos veces.')


def _como_formulario(proyecto, d):
    """Los mismos arreglos que manda el formulario web (`solicitud_ensayo.js`)."""
    datos = MultiValueDict()
    datos['cotizacion'] = str(proyecto.cotizacion_id)
    datos['fecha_solicitud'] = d['fecha_solicitud'].isoformat() if d.get('fecha_solicitud') else ''
    datos['fecha_entrega_programada'] = d['fecha_entrega'].isoformat()
    for clave, valores in (
        ('muestra_id[]', [str(x['muestra_id']) for x in d['lineas']]),
        ('servicio_id[]', [x['servicio'] for x in d['lineas']]),
        ('norma[]', [x.get('norma', '') for x in d['lineas']]),
        ('metodo[]', [x.get('metodo', '') for x in d['lineas']]),
        ('tecnico_id[]', [str(x['tecnico_id']) for x in d['lineas']]),
        ('entrega_detalle[]', [x['entrega'].isoformat() for x in d['lineas']]),
        ('edit_detalle_id[]', [str(x['detalle_id']) for x in d['ediciones']]),
        ('edit_tecnico_id[]', [str(x['tecnico_id']) for x in d['ediciones']]),
        ('edit_entrega[]', [x['entrega'].isoformat() for x in d['ediciones']]),
        ('quitar_detalle_id[]', [str(x) for x in d['quitar']]),
        ('incidencia_detalle[]', [x['detalle'] for x in d['incidencias']]),
        ('incidencia_fecha[]', [timezone.localtime(x['fecha']).strftime('%Y-%m-%dT%H:%M') if x.get('fecha') else ''
                                for x in d['incidencias']]),
        ('incidencia_cliente[]', [x.get('cliente', '') for x in d['incidencias']]),
        ('incidencia_responsable_id[]', [str(x['responsable_id']) if x.get('responsable_id') else ''
                                         for x in d['incidencias']]),
        ('incidencia_autorizado[]', ['true' if x.get('autorizada') else 'false' for x in d['incidencias']]),
    ):
        datos.setlist(clave, valores)
    return datos


class AsignacionView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='lims_proyecto_asignacion', summary='Lo que hace falta para «Asignar ensayos» (HU-APP-24)',
        description='Como la pantalla de escritorio: la solicitud del proyecto (si ya existe), los ensayos pendientes de la '
                    'cotización, lo ya asignado (bloqueado si tiene resultado), las muestras, los técnicos y las incidencias.',
        responses={200: OpenApiResponse(description='Estado de la asignación.')},
    )
    def get(self, request, pk):
        _exigir(request.user, 'ensayos.crear', 'No tienes permiso para crear solicitudes de ensayo.')
        proyecto = _proyecto(pk)
        if not proyecto.cotizacion_id:
            return Response({'detail': 'El proyecto no tiene cotización vinculada.'}, status=status.HTTP_400_BAD_REQUEST)
        e = estado_asignacion(proyecto.cotizacion)
        s = e['solicitud']
        return Response({
            'proyecto': {'id': proyecto.pk, 'codigo': proyecto.codigo_proyecto, 'nombre': proyecto.nombre_proyecto,
                         'cliente': proyecto.cliente.razon_social if proyecto.cliente_id else '',
                         'cotizacion': proyecto.cotizacion.numero_oferta},
            'solicitud': {
                'id': s.pk, 'codigo': s.codigo_solicitud, 'estado': s.estado,
                'fecha_solicitud': _fecha(s.fecha_solicitud), 'fecha_entrega': _fecha(s.fecha_entrega_programada),
            } if s else None,
            'pendientes': [{
                'id': p['cotizacion_detalle_id'], 'nombre': p['nombre_servicio'], 'norma': p['norma'], 'metodo': p['metodo'],
                'cantidad': p['cantidad'], 'cotizadas': p['cotizadas'], 'tipos_muestra': p['tipos_muestra'],
                'muestras_asignadas': p['muestras_asignadas'],
            } for p in e['servicios_pendientes']],
            'asignados': [{
                'detalle_id': a['detalle_id'], 'servicio_id': a['servicio_cotizado_id'], 'nombre': a['nombre_servicio'],
                'norma': a['norma'], 'muestra_id': a['muestra_id'], 'muestra': a['muestra_codigo'], 'cotizadas': a['cotizadas'],
                'tecnico_id': a['tecnico_id'] or None, 'tecnico': a['tecnico_nombre'],
                'fecha_entrega': a['fecha_entrega'] or None, 'bloqueado': a['bloqueado'],
            } for a in e['detalles_asignados']],
            'muestras': [{
                'id': m['id'], 'codigo': m['codigo_laboratorio'], 'descripcion': m['descripcion'] or '',
                'tipo': m['tipo_muestra__nombre'] or '', 'sigla': m['tipo_muestra__sigla'] or '',
                'codigo_cliente': m['codigo_cliente'] or '', 'elemento': m['elemento_estructural'] or '',
            } for m in e['muestras']],
            'tecnicos': [{'id': t.pk, 'nombre': t.nombre_completo}
                         for t in TrabajadorProfile.objects.order_by('nombre_completo').only('id', 'nombre_completo')],
            'incidencias': _detalle(s, request.user)['incidencias'] if s else [],
            'puede_editar': trabajador_tiene_permiso(request.user, 'ensayos.editar'),
        })

    @extend_schema(
        tags=[TAG], operation_id='lims_proyecto_asignar', summary='Guardar la asignación de ensayos (HU-APP-24)',
        description='Las mismas reglas que escritorio (`proyectos/solicitudes.py`): crea la solicitud si no existe '
                    '(SOL-<oferta>-<año>-NNN), una línea por muestra y ensayo, corrige o quita lo asignado sin resultado '
                    '(ensayos.editar) y agrega incidencias. Devuelve la solicitud y cuántas filas se saltaron.',
        request=AsignacionSerializer,
        responses={200: OpenApiResponse(description='La solicitud, con `bloqueadas` y `omitidas`.'), 400: ERROR_400},
    )
    def post(self, request, pk):
        _exigir(request.user, 'ensayos.crear', 'No tienes permiso para crear solicitudes de ensayo.')
        proyecto = _proyecto(pk)
        if not proyecto.cotizacion_id:
            return Response({'detail': 'El proyecto no tiene cotización vinculada.'}, status=status.HTTP_400_BAD_REQUEST)
        entrada = AsignacionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        llave = f'api:ensayos:asignar:{request.user.pk}:{d["clave"]}' if d.get('clave') else None
        if llave and (previo := cache.get(llave)):
            solicitud = SolicitudEnsayo.objects.get(pk=previo['id'])
            return Response({**_detalle(solicitud, request.user), 'resumen': resumen_solicitud(solicitud),
                             'bloqueadas': previo['bloqueadas'],
                             'omitidas': previo['omitidas']})
        try:
            solicitud, bloqueadas, omitidas = guardar_solicitud(request.user, _como_formulario(proyecto, d))
        except SolicitudInvalida as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        if llave:
            cache.set(llave, {'id': solicitud.pk, 'bloqueadas': bloqueadas, 'omitidas': omitidas}, CLAVE_SEGUNDOS)
        # Resumen de lo asignado (el mismo de escritorio al guardar): la app lo muestra en vez de volver sin más.
        return Response({**_detalle(solicitud, request.user), 'resumen': resumen_solicitud(solicitud),
                         'bloqueadas': bloqueadas, 'omitidas': omitidas})


def _solicitud_visible(request, pk):
    _exigir(request.user, 'ensayos.ver', 'No tienes permiso para ver solicitudes de ensayo.')
    solicitud = get_object_or_404(SolicitudEnsayo.objects.select_related('cotizacion__cliente', 'elaborado_por'), pk=pk)
    if not puede_ver_solicitud(request.user, solicitud):
        raise PermissionDenied('No tienes asignado ningún ensayo de esta solicitud.')
    return solicitud


class SolicitudView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_solicitud', summary='Detalle de una solicitud de ensayo (HU-APP-25)',
                   responses={200: OpenApiResponse(description='Cabecera, líneas por ensayo e incidencias.')})
    def get(self, request, pk):
        return Response(_detalle(_solicitud_visible(request, pk), request.user))


class IniciarSolicitudView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_solicitud_iniciar', summary='Iniciar la solicitud (HU-APP-26)',
                   description='▶ de la lista de escritorio: pendiente → en proceso (ensayos.editar). Después el estado lo '
                               'ponen los resultados; no se finaliza a mano.',
                   request=None, responses={200: OpenApiResponse(description='La solicitud.'), 400: ERROR_400})
    def post(self, request, pk):
        _exigir(request.user, 'ensayos.editar', 'No tienes permiso para iniciar solicitudes de ensayo.')
        solicitud = _solicitud_visible(request, pk)
        try:
            iniciar_solicitud(solicitud)
        except SolicitudInvalida as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(_detalle(solicitud, request.user))


class PdfSolicitudView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_solicitud_pdf', summary='Enlace al PDF de la solicitud (FOR-089)',
                   description=f'Enlace firmado de {SEGUNDOS_PDF} s al mismo PDF de la web; se abre sin sesión.',
                   request=None, responses={200: inline_serializer('EnlacePdfSolicitud', {
                       'url': serializers.URLField(), 'expira_en': serializers.IntegerField()})})
    def post(self, request, pk):
        solicitud = _solicitud_visible(request, pk)
        url = request.build_absolute_uri(reverse('proyectos:pdf_solicitud_firmado', args=[token_pdf(solicitud, request.user)]))
        return Response({'url': url, 'expira_en': SEGUNDOS_PDF})


class CatalogoServiciosView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_catalogo_servicios', summary='Catálogo para «Añadir ensayo»',
                   description='El mismo buscador de la web (`api_buscar_servicios`): nombre, código, norma o método; '
                               'sin texto, el catálogo en orden alfabético (hasta 60).',
                   parameters=[OpenApiParameter('q', str)],
                   responses={200: inline_serializer('CatalogoServicios', {
                       'resultados': serializers.ListField(child=serializers.DictField())})})
    def get(self, request):
        _exigir(request.user, 'ensayos.ver', 'No tienes permiso para ver solicitudes de ensayo.')
        q = (request.query_params.get('q') or '').strip()
        filtro = Q()
        for palabra in q.split()[:5]:
            filtro &= (Q(nombre__icontains=palabra) | Q(codigo_facturacion__icontains=palabra)
                       | Q(norma__codigo__icontains=palabra) | Q(metodo__codigo__icontains=palabra))
        servicios = Servicio.objects.filter(filtro).select_related('norma', 'metodo').order_by('nombre')[:60]
        return Response({'resultados': [
            {'id': sv.pk, 'nombre': sv.nombre, 'codigo': sv.codigo_facturacion,
             'norma': sv.norma.codigo if sv.norma_id else '', 'metodo': sv.metodo.codigo if sv.metodo_id else '',
             'acreditado': bool(sv.esta_acreditado)}
            for sv in servicios
        ]})
