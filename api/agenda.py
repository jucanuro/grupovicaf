"""Agenda en la app móvil: el calendario del LIMS (HU-LIMS-21) sin reglas propias.

[Decisión Gerente 2026-12-05] «el calendario es importante» para la app. Quién ve qué sale de
`actividades.visibilidad` (calendarios de equipo y personales, actividades con participantes) y los
permisos son los mismos `calendario.ver/crear/editar/eliminar` de la web. Una actividad que el
usuario no ve responde 404 (no confirma que existe). v1: ver, crear, editar, completar/cancelar y
eliminar; sin cliente ni aviso al cliente (eso sigue en la web).
"""
import re
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from actividades.models import CalendarioActividad as Actividad
from actividades.models import CalendarioParticipante, CalendarioRecordatorio
from actividades.visibilidad import actividades_visibles, calendarios_visibles, puede_crear_en
from trabajadores.models import TrabajadorProfile
from trabajadores.permissions import trabajador_tiene_permiso

from .serializers import ErrorSerializer

TAG = 'Agenda'
ACTIVIDAD_INTERNA = 'Actividad interna'
MAX_DIAS = 62  # una consulta no trae más de dos meses
ERROR_400 = OpenApiResponse(ErrorSerializer, description='Pedido no válido; el mensaje se muestra tal cual.')


def _exigir(user, codigo, texto):
    if not trabajador_tiene_permiso(user, codigo):
        raise PermissionDenied(texto)


def _calendario(c):
    return {'id': c.pk, 'nombre': c.nombre, 'color': c.color, 'tipo': c.tipo} if c else None


def _datos(a, user):
    return {
        'id': a.pk, 'titulo': a.titulo, 'descripcion': a.descripcion or '',
        'clase': a.clase, 'clase_visible': a.get_clase_display(),
        'estado': a.estado, 'estado_visible': a.get_estado_display(),
        'prioridad': a.prioridad, 'prioridad_visible': a.get_prioridad_display(),
        'calendario': _calendario(a.categoria), 'inicio': a.fecha_inicio, 'fin': a.fecha_fin,
        'todo_el_dia': a.todo_el_dia, 'ubicacion': a.ubicacion or '', 'enlace': a.enlace_externo or '',
        'automatica': a.es_automatica,
        'participantes': [{'trabajador_id': p.trabajador_id, 'nombre': str(p.trabajador), 'rol': p.rol,
                           'confirmado': p.confirmado} for p in a.participantes.all()],
        'recordatorios': [r.minutos_antes for r in a.recordatorios.all()],
        'puede_editar': _puede_editar(user, a),
    }


def _puede_editar(user, a):
    if a.es_automatica and not a.permite_edicion_manual:
        return False
    return trabajador_tiene_permiso(user, 'calendario.editar') and puede_crear_en(user, a.categoria)


def _consulta(user):
    return (actividades_visibles(user).filter(es_visible=True).select_related('categoria')
            .prefetch_related('participantes__trabajador', 'recordatorios'))


class CalendarioSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    color = serializers.CharField()
    tipo = serializers.CharField()
    puede_crear = serializers.BooleanField()


class ParticipanteSerializer(serializers.Serializer):
    trabajador_id = serializers.IntegerField()
    nombre = serializers.CharField()
    rol = serializers.CharField()
    confirmado = serializers.BooleanField()


class ActividadSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    titulo = serializers.CharField()
    descripcion = serializers.CharField()
    clase = serializers.CharField()
    clase_visible = serializers.CharField()
    estado = serializers.CharField()
    estado_visible = serializers.CharField()
    prioridad = serializers.CharField()
    prioridad_visible = serializers.CharField()
    calendario = serializers.DictField(allow_null=True)
    inicio = serializers.DateTimeField()
    fin = serializers.DateTimeField()
    todo_el_dia = serializers.BooleanField()
    ubicacion = serializers.CharField()
    enlace = serializers.CharField()
    automatica = serializers.BooleanField()
    participantes = ParticipanteSerializer(many=True)
    recordatorios = serializers.ListField(child=serializers.IntegerField())
    puede_editar = serializers.BooleanField()


class EntradaSerializer(serializers.Serializer):
    titulo = serializers.CharField(min_length=2, max_length=200)
    descripcion = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    inicio = serializers.DateTimeField()
    fin = serializers.DateTimeField()
    todo_el_dia = serializers.BooleanField(required=False, default=False)
    calendario_id = serializers.IntegerField(required=False, allow_null=True)
    clase = serializers.ChoiceField(choices=[c for c in Actividad.CLASE_ACTIVIDAD if c[0] != 'ENSAYO'], required=False,
                                    default='OTRO')
    prioridad = serializers.ChoiceField(choices=Actividad.PRIORIDAD, required=False, default='MEDIA')
    estado = serializers.ChoiceField(choices=Actividad.ESTADO_ACTIVIDAD, required=False, default='PROGRAMADA')
    ubicacion = serializers.CharField(required=False, allow_blank=True, max_length=255)
    enlace = serializers.URLField(required=False, allow_blank=True)
    participantes = serializers.ListField(child=serializers.IntegerField(), required=False, default=list,
                                          help_text='Ids de trabajador. Con participantes, solo ellos y tú la ven.')
    recordatorios = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=60 * 24 * 30),
                                          required=False, default=list, help_text='Minutos antes del inicio.')

    def validate_titulo(self, v):
        v = v.strip()
        if re.search(r'[<>]', v):
            raise serializers.ValidationError('Caracteres no permitidos en el título.')
        return v

    def validate_descripcion(self, v):
        if re.search(r'[<>]', v):
            raise serializers.ValidationError('Caracteres no permitidos en la descripción.')
        return v.strip()

    def validate(self, d):
        if 'fin' in d and 'inicio' in d and d['fin'] < d['inicio']:
            raise serializers.ValidationError({'fin': ['La fecha de fin no puede ser anterior a la de inicio.']})
        return d


def _guardar(request, a, d, parcial):
    user = request.user
    calendario = a.categoria
    if 'calendario_id' in d or not parcial:
        calendario = None
        if d.get('calendario_id'):
            calendario = calendarios_visibles(user).filter(pk=d['calendario_id']).first()
            if calendario is None:
                raise serializers.ValidationError({'calendario_id': ['Calendario no válido.']})
        if not puede_crear_en(user, calendario):
            raise PermissionDenied('No puedes crear eventos en ese calendario.')
    ids = d.get('participantes')
    if ids:
        validos = set(TrabajadorProfile.objects.filter(pk__in=ids, user__is_active=True).values_list('pk', flat=True))
        if set(ids) - validos:
            raise serializers.ValidationError({'participantes': ['Hay participantes que no existen.']})
    for campo, atributo in [('titulo', 'titulo'), ('descripcion', 'descripcion'), ('inicio', 'fecha_inicio'),
                            ('fin', 'fecha_fin'), ('todo_el_dia', 'todo_el_dia'), ('clase', 'clase'),
                            ('prioridad', 'prioridad'), ('estado', 'estado'), ('ubicacion', 'ubicacion'),
                            ('enlace', 'enlace_externo')]:
        if campo in d:
            setattr(a, atributo, d[campo])
    if a.fecha_fin < a.fecha_inicio:
        raise serializers.ValidationError({'fin': ['La fecha de fin no puede ser anterior a la de inicio.']})
    a.categoria = calendario
    a.actualizado_por = user
    if not a.pk:
        a.creado_por, a.tipo, a.es_automatica = user, 'MANUAL', False
        a.cliente_nombre_manual = ACTIVIDAD_INTERNA
    with transaction.atomic():
        a.save()
        if ids is not None and ('participantes' in d):
            a.participantes.all().delete()
            CalendarioParticipante.objects.bulk_create(
                [CalendarioParticipante(actividad=a, trabajador_id=i, rol='RESPONSABLE') for i in dict.fromkeys(ids)])
        if 'recordatorios' in d:
            a.recordatorios.all().delete()
            CalendarioRecordatorio.objects.bulk_create(
                [CalendarioRecordatorio(actividad=a, minutos_antes=m, tipo='APP') for m in dict.fromkeys(d['recordatorios'])])
    return a


class CalendariosView(APIView):
    @extend_schema(tags=[TAG], operation_id='agenda_calendarios', summary='Calendarios que el usuario ve',
                   description='De equipo y personales. `puede_crear` dice si puede poner eventos en él.',
                   responses={200: CalendarioSerializer(many=True)})
    def get(self, request):
        _exigir(request.user, 'calendario.ver', 'No tienes acceso al calendario.')
        puede = trabajador_tiene_permiso(request.user, 'calendario.crear')
        return Response([{**_calendario(c), 'puede_crear': puede and puede_crear_en(request.user, c)}
                         for c in calendarios_visibles(request.user)])


class PersonasView(APIView):
    @extend_schema(tags=[TAG], operation_id='agenda_personas', summary='Personas que se pueden invitar',
                   responses={200: ParticipanteSerializer(many=True)})
    def get(self, request):
        _exigir(request.user, 'calendario.ver', 'No tienes acceso al calendario.')
        filas = TrabajadorProfile.objects.filter(user__is_active=True).select_related('user').order_by('nombre_completo')
        return Response([{'trabajador_id': t.pk, 'nombre': t.nombre_completo or t.user.get_username(), 'rol': '',
                          'confirmado': False} for t in filas])


class ActividadesView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='agenda_actividades', summary='Actividades de un rango de fechas',
        description='Con `desde` y `hasta` (ISO, máx. 62 días). Sin ellos: desde hoy 00:00 por 31 días. Ordenadas por inicio.',
        parameters=[OpenApiParameter('desde', str), OpenApiParameter('hasta', str),
                    OpenApiParameter('calendario', int, description='Solo ese calendario.')],
        responses={200: ActividadSerializer(many=True), 400: ERROR_400})
    def get(self, request):
        _exigir(request.user, 'calendario.ver', 'No tienes acceso al calendario.')
        campo = serializers.DateTimeField()
        try:
            desde = campo.to_internal_value(request.query_params['desde']) if 'desde' in request.query_params else None
            hasta = campo.to_internal_value(request.query_params['hasta']) if 'hasta' in request.query_params else None
        except serializers.ValidationError:
            return Response({'detail': 'Fechas no válidas.'}, status=status.HTTP_400_BAD_REQUEST)
        if desde is None:
            desde = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        if hasta is None:
            hasta = desde + timedelta(days=31)
        if hasta < desde or hasta - desde > timedelta(days=MAX_DIAS):
            return Response({'detail': f'El rango debe ser de hasta {MAX_DIAS} días.'}, status=status.HTTP_400_BAD_REQUEST)
        q = _consulta(request.user).filter(fecha_fin__gte=desde, fecha_inicio__lte=hasta)
        if request.query_params.get('calendario', '').isdigit():
            q = q.filter(categoria_id=int(request.query_params['calendario']))
        return Response([_datos(a, request.user) for a in q.distinct().order_by('fecha_inicio')])

    @extend_schema(tags=[TAG], operation_id='agenda_crear', summary='Crear una actividad',
                   request=EntradaSerializer, responses={201: ActividadSerializer, 400: ERROR_400})
    def post(self, request):
        _exigir(request.user, 'calendario.crear', 'No tienes permiso para crear actividades.')
        s = EntradaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        a = _guardar(request, Actividad(), s.validated_data, parcial=False)
        return Response(_datos(_consulta(request.user).get(pk=a.pk), request.user), status=status.HTTP_201_CREATED)


class ActividadView(APIView):
    def _actividad(self, request, pk):
        _exigir(request.user, 'calendario.ver', 'No tienes acceso al calendario.')
        return get_object_or_404(_consulta(request.user), pk=pk)

    @extend_schema(tags=[TAG], operation_id='agenda_actividad', summary='Detalle de una actividad',
                   responses={200: ActividadSerializer})
    def get(self, request, pk):
        return Response(_datos(self._actividad(request, pk), request.user))

    @extend_schema(tags=[TAG], operation_id='agenda_editar', summary='Editar una actividad (solo lo enviado)',
                   request=EntradaSerializer(partial=True), responses={200: ActividadSerializer, 400: ERROR_400})
    def patch(self, request, pk):
        a = self._actividad(request, pk)
        if not _puede_editar(request.user, a):
            raise PermissionDenied('No puedes editar esta actividad.')
        s = EntradaSerializer(data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        a = _guardar(request, a, s.validated_data, parcial=True)
        return Response(_datos(_consulta(request.user).get(pk=a.pk), request.user))

    @extend_schema(tags=[TAG], operation_id='agenda_eliminar', summary='Eliminar una actividad',
                   responses={204: None})
    def delete(self, request, pk):
        a = self._actividad(request, pk)
        _exigir(request.user, 'calendario.eliminar', 'No tienes permiso para eliminar actividades.')
        if not puede_crear_en(request.user, a.categoria) or (a.es_automatica and not a.permite_edicion_manual):
            raise PermissionDenied('No puedes eliminar esta actividad.')
        a.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
