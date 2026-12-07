"""Correo en la app móvil: lo que faltaba para igualar el correo de escritorio.

[Decisión Gerente 2026-12-05] la app tiene todas las funciones del correo web (amplía D-VCF-005,
que dejaba la v1 en leer y responder). Igual que api/correo.py, aquí no hay reglas propias:
acciones en bloque (`correo.acciones`), seguimiento, etiquetas, notas, tareas y vínculos
(`correo.gestion`), plantillas y vencimientos (`correo.seguimiento`), «+ Cotización»
(`correo.cotizacion`), firmas y cuentas para enviar (`correo.respuestas`). Todo acceso pasa
por `correo.cuentas` (404 si la cuenta no es del usuario, 403 si su rol no alcanza).
"""
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from correo import acciones as acciones_correo
from correo import cotizacion as cot
from correo import gestion
from correo import seguimiento as seg
from correo.cuentas import GESTIONA, cuentas_de, exigir_cuenta, exigir_hilo, exigir_mensaje, mensajes_visibles
from correo.enlaces import url_lab
from correo.mensajeria import carpeta as carpeta_de, mover
from correo.models import (
    Carpeta, Contacto, Etiqueta, Mensaje, NotaInterna, PlantillaRespuesta, TareaCorreo, VinculoHilo,
)
from correo.presentacion import nombre_usuario
from correo.respuestas import cuentas_para_enviar, firmas_de
from correo.sanitizar import html_a_texto
from trabajadores.permissions import trabajador_tiene_permiso

from .correo import (
    ERRORES, TAG, AsignacionSerializer, EtiquetaSerializer, PersonaSerializer, TareaSerializer, VinculoSerializer,
    _asignacion_datos, _etiqueta, _nota, _tarea, _vinculo,
)
from .serializers import ErrorSerializer

URLCONF_LAB = 'grupovicaf.urls_lab'
ERROR_400 = OpenApiResponse(ErrorSerializer, description='Pedido no válido; el mensaje se muestra tal cual.')


def _error(texto, campo='detail'):
    return Response({campo: texto if campo == 'detail' else [texto]}, status=status.HTTP_400_BAD_REQUEST)


# ------------------------------------------------------------------ acciones en bloque

class AccionSerializer(serializers.Serializer):
    accion = serializers.ChoiceField(choices=sorted(acciones_correo.ACCIONES))
    hilos = serializers.ListField(child=serializers.IntegerField(), required=False, default=list)
    mensajes = serializers.ListField(child=serializers.IntegerField(), required=False, default=list)
    origen = serializers.IntegerField(
        required=False, allow_null=True,
        help_text='Carpeta desde la que se actúa: con `hilos`, solo se tocan sus mensajes de esa carpeta (como la web).')
    destino = serializers.IntegerField(required=False, allow_null=True, help_text='Carpeta destino de «mover» (misma cuenta).')


class AccionesView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_acciones',
        summary='Leído/no leído, archivar, eliminar, spam, mover, fijar (varias a la vez)',
        description='Las mismas reglas que la barra de comandos de la web: rol «gestiona» en cada cuenta; '
                    '«eliminar» manda a la Papelera y, desde la Papelera, borra definitivamente; «no_spam» devuelve a la '
                    'bandeja. Queda en la bitácora.',
        request=AccionSerializer,
        responses={200: inline_serializer('AccionHecha', {'detail': serializers.CharField()}), 400: ERROR_400, **ERRORES},
    )
    def post(self, request):
        entrada = AccionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        try:
            texto = acciones_correo.aplicar(
                request.user, d['accion'], d['hilos'], d['mensajes'], d.get('origen') or '', d.get('destino'))
        except acciones_correo.AccionInvalida as exc:
            return _error(str(exc))
        return Response({'detail': texto})


# ------------------------------------------------------------------ carpetas personales

class CarpetaNuevaSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=80)


class CarpetasView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_carpeta_crear', summary='Crear una carpeta personal en la cuenta',
        request=CarpetaNuevaSerializer,
        responses={201: inline_serializer('CarpetaCreada', {
            'id': serializers.IntegerField(), 'tipo': serializers.CharField(), 'nombre': serializers.CharField()}),
            400: ERROR_400, **ERRORES},
    )
    def post(self, request, slug):
        cuenta = exigir_cuenta(request.user, slug, GESTIONA)
        entrada = CarpetaNuevaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        nombre = entrada.validated_data['nombre'].strip()
        if not nombre:
            return _error('Escribe un nombre para la carpeta.', 'nombre')
        try:
            with transaction.atomic():
                k = Carpeta.objects.create(cuenta=cuenta, tipo=Carpeta.PERSONAL, nombre=nombre, orden=200)
        except IntegrityError:
            return _error('Ya existe una carpeta con ese nombre.', 'nombre')
        return Response({'id': k.pk, 'tipo': k.tipo, 'nombre': k.nombre}, status=status.HTTP_201_CREATED)


class CarpetaView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_carpeta_eliminar', summary='Eliminar una carpeta personal',
        description='Sus correos vuelven a la bandeja de entrada (como la web). Las carpetas del sistema no se borran.',
        responses={204: OpenApiResponse(description='Eliminada.'), **ERRORES},
    )
    def delete(self, request, slug, carpeta_id):
        cuenta = exigir_cuenta(request.user, slug, GESTIONA)
        k = get_object_or_404(Carpeta, pk=carpeta_id, cuenta=cuenta, tipo=Carpeta.PERSONAL)
        mensajes = list(k.mensajes.select_related('hilo', 'cuenta'))
        if mensajes:
            mover(mensajes, carpeta_de(cuenta, 'entrada'), request.user)
        k.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ seguimiento

class SeguimientoSerializer(serializers.Serializer):
    usuario_id = serializers.IntegerField(required=False, allow_null=True, help_text='Responsable; null = nadie.')
    estado = serializers.ChoiceField(choices=['pendiente', 'en_proceso', 'esperando', 'resuelto', 'cerrado'], required=False)
    prioridad = serializers.ChoiceField(choices=['alta', 'normal', 'baja'], required=False)
    vence_en = serializers.DateTimeField(required=False, allow_null=True, help_text='Responder antes de; null = sin fecha.')
    plazo = serializers.ChoiceField(choices=['cuenta'], required=False, help_text='«cuenta» = el plazo por defecto de la cuenta.')
    recordatorio_en = serializers.DateTimeField(required=False, allow_null=True)


class SeguimientoView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_hilo_seguimiento',
        summary='Responsable, estado, prioridad, plazo y recordatorio de la conversación',
        description='Solo cambia lo que se envía. Igual que el panel «Seguimiento» de la web: al tomar un correo o '
                    'subirlo a prioridad alta sin fecha se le pone el plazo de la cuenta. Queda en la bitácora.',
        request=SeguimientoSerializer,
        responses={200: inline_serializer('SeguimientoHecho', {'asignacion': AsignacionSerializer()}), 400: ERROR_400,
                   **ERRORES},
    )
    def post(self, request, pk):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        entrada = SeguimientoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = dict(entrada.validated_data)
        datos = {}
        if 'usuario_id' in d:
            datos['usuario'] = d['usuario_id'] or ''
        for campo in ('estado', 'prioridad', 'plazo'):
            if d.get(campo):
                datos[campo] = d[campo]
        for campo in ('vence_en', 'recordatorio_en'):
            if campo in d:
                datos[campo] = d[campo].isoformat() if d[campo] else ''
        try:
            a = gestion.actualizar_seguimiento(hilo, request.user, datos)
        except ValueError as exc:
            return _error(str(exc), 'usuario_id')
        return Response({'asignacion': _asignacion_datos(a)})


# ------------------------------------------------------------------ etiquetas

class EtiquetasView(APIView):
    @extend_schema(tags=[TAG], operation_id='correo_etiquetas', summary='Etiquetas disponibles',
                   responses={200: EtiquetaSerializer(many=True), 401: ERRORES[401]})
    def get(self, request):
        return Response([_etiqueta(e) for e in Etiqueta.objects.all()])


class EtiquetasHiloSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), required=False, default=list)
    nueva = serializers.CharField(required=False, allow_blank=True, max_length=40,
                                  help_text='Nombre de una etiqueta nueva (se crea si no existe).')


class EtiquetasHiloView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_hilo_etiquetas', summary='Poner las etiquetas de la conversación',
        description='Reemplaza las etiquetas por `ids` (+ `nueva`). Queda en la bitácora.',
        request=EtiquetasHiloSerializer, responses={200: EtiquetaSerializer(many=True), **ERRORES},
    )
    def put(self, request, pk):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        entrada = EtiquetasHiloSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        elegidas = gestion.poner_etiquetas(hilo, request.user, d['ids'], d.get('nueva', ''))
        return Response([_etiqueta(e) for e in elegidas])


# ------------------------------------------------------------------ notas internas

class NotaSerializer(serializers.Serializer):
    texto = serializers.CharField(max_length=2000)


class NotasView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_hilo_nota_crear', summary='Nota interna (solo el equipo la ve)',
        request=NotaSerializer,
        responses={201: inline_serializer('NotaCreada', {
            'id': serializers.IntegerField(), 'autor': serializers.CharField(), 'texto': serializers.CharField(),
            'creada_en': serializers.DateTimeField(), 'puede_borrar': serializers.BooleanField()}), 400: ERROR_400,
            **ERRORES},
    )
    def post(self, request, pk):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        entrada = NotaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        nota = gestion.crear_nota(hilo, request.user, entrada.validated_data['texto'])
        if nota is None:
            return _error('Escribe la nota.', 'texto')
        return Response(_nota(nota, request.user, False) | {'puede_borrar': True}, status=status.HTTP_201_CREATED)


class NotaView(APIView):
    @extend_schema(tags=[TAG], operation_id='correo_hilo_nota_borrar', summary='Borrar una nota interna',
                   description='Solo quien la escribió o quien administra la cuenta (403 si no).',
                   responses={204: OpenApiResponse(description='Borrada.'), **ERRORES})
    def delete(self, request, pk, nota_id):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        gestion.borrar_nota(hilo, request.user, get_object_or_404(NotaInterna, pk=nota_id, hilo=hilo))
        return Response(status=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ tareas

class TareaNuevaSerializer(serializers.Serializer):
    titulo = serializers.CharField(required=False, allow_blank=True, max_length=200,
                                   help_text='Vacío = el asunto del correo.')
    responsable_id = serializers.IntegerField(required=False, allow_null=True, help_text='Vacío = quien la crea.')
    vence_en = serializers.DateTimeField(required=False, allow_null=True)
    prioridad = serializers.ChoiceField(choices=['alta', 'normal', 'baja'], required=False, default='normal')
    aviso_horas = serializers.IntegerField(required=False, default=24, min_value=0, max_value=720)


class TareasView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_hilo_tarea_crear', summary='Crear una tarea desde el correo',
        description='Con responsable, fecha límite, prioridad y aviso (horas antes). Responsable: alguien que '
                    'gestiona la cuenta (ver `asignables`); si no, quien la crea.',
        request=TareaNuevaSerializer, responses={201: TareaSerializer, **ERRORES},
    )
    def post(self, request, pk):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        entrada = TareaNuevaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        tarea = gestion.crear_tarea(
            hilo, request.user, d.get('titulo', ''), d.get('responsable_id'),
            d['vence_en'].isoformat() if d.get('vence_en') else '', d['aviso_horas'], d['prioridad'])
        return Response(_tarea(tarea), status=status.HTTP_201_CREATED)


class TareaHechaSerializer(serializers.Serializer):
    hecha = serializers.BooleanField()


class TareaView(APIView):
    @extend_schema(tags=[TAG], operation_id='correo_hilo_tarea_hecha', summary='Marcar una tarea hecha o pendiente',
                   request=TareaHechaSerializer, responses={200: TareaSerializer, **ERRORES})
    def post(self, request, pk, tarea_id):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        entrada = TareaHechaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        tarea = gestion.marcar_tarea(get_object_or_404(TareaCorreo, pk=tarea_id, hilo=hilo), entrada.validated_data['hecha'])
        return Response(_tarea(tarea))


# ------------------------------------------------------------------ vínculos con el LIMS

class VincularSerializer(serializers.Serializer):
    tipo = serializers.ChoiceField(choices=[t for t, _ in VinculoHilo.TIPOS])
    codigo = serializers.CharField(max_length=60, help_text='Código del LIMS: COT-…, PRY-…, SOL-…, INF-…')


def _url_vinculo(request, v):
    nombre, args = seg.ruta_vinculo(v)
    return url_lab(request, reverse(nombre, urlconf=URLCONF_LAB, args=args)) if nombre else ''


class VinculosView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_hilo_vincular', summary='Vincular la conversación a un registro del LIMS',
        description='Cotización, proyecto, orden de servicio (solicitud) o informe, por su código exacto.',
        request=VincularSerializer, responses={201: VinculoSerializer, 400: ERROR_400, **ERRORES},
    )
    def post(self, request, pk):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        entrada = VincularSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            v = gestion.vincular(hilo, request.user, entrada.validated_data['tipo'], entrada.validated_data['codigo'])
        except ValueError as exc:
            return _error(str(exc), 'codigo')
        return Response(_vinculo(v, _url_vinculo(request, v)), status=status.HTTP_201_CREATED)


class VinculoView(APIView):
    @extend_schema(tags=[TAG], operation_id='correo_hilo_vinculo_quitar', summary='Quitar un vínculo',
                   responses={204: OpenApiResponse(description='Quitado.'), **ERRORES})
    def delete(self, request, pk, vinculo_id):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        get_object_or_404(VinculoHilo, pk=vinculo_id, hilo=hilo).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ plantillas y firmas

class PlantillasView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_plantillas', summary='Plantillas de respuesta',
        description='Con `hilo`, el texto ya viene rellenado con los datos de esa conversación (cliente, contacto, '
                    'proyecto, fechas), como en la web.',
        parameters=[OpenApiParameter('hilo', int)],
        responses={200: inline_serializer('Plantilla', {
            'id': serializers.IntegerField(), 'nombre': serializers.CharField(), 'asunto': serializers.CharField(),
            'texto': serializers.CharField(), 'html': serializers.CharField()}, many=True), **ERRORES},
    )
    def get(self, request):
        hilo_id = request.query_params.get('hilo', '')
        hilo = exigir_hilo(request.user, int(hilo_id)) if hilo_id.isdigit() else None
        salida = []
        for p in PlantillaRespuesta.objects.filter(activa=True):
            datos = seg.plantilla_para(hilo, p) if hilo else {'asunto': p.asunto, 'html': p.cuerpo}
            salida.append({'id': p.pk, 'nombre': p.nombre, 'asunto': datos['asunto'],
                           'texto': html_a_texto(datos['html']), 'html': datos['html']})
        return Response(salida)


class FirmasView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_firmas', summary='Firmas que puedo usar',
        description='Personales y las compartidas de las cuentas que gestiono. Se crean y editan en la web.',
        responses={200: inline_serializer('FirmaCorta', {
            'id': serializers.IntegerField(), 'nombre': serializers.CharField(),
            'cuenta': serializers.CharField(allow_null=True, help_text='Slug si es de una cuenta compartida.'),
            'para_nuevos': serializers.BooleanField(), 'para_respuestas': serializers.BooleanField(),
            'texto': serializers.CharField(help_text='Vista en texto plano.')}, many=True), 401: ERRORES[401]},
    )
    def get(self, request):
        return Response([{
            'id': f.pk, 'nombre': f.nombre, 'cuenta': f.cuenta.slug if f.cuenta_id else None,
            'para_nuevos': f.para_nuevos, 'para_respuestas': f.para_respuestas, 'texto': html_a_texto(f.html)[:600],
        } for f in firmas_de(request.user, cuentas_para_enviar(request.user))])


# ------------------------------------------------------------------ reintentar y vencimientos

class ReintentarView(APIView):
    @extend_schema(tags=[TAG], operation_id='correo_mensaje_reintentar', summary='Reintentar un envío que falló',
                   request=None,
                   responses={202: inline_serializer('Reintento', {'id': serializers.IntegerField(),
                                                                   'estado_envio': serializers.CharField()}),
                              400: ERROR_400, **ERRORES})
    def post(self, request, pk):
        from correo.tasks import enviar_mensaje
        m = exigir_mensaje(request.user, pk, GESTIONA)
        if m.estado_envio != Mensaje.FALLIDO:
            return _error('Ese mensaje no está pendiente de reintento.')
        Mensaje.objects.filter(pk=m.pk).update(estado_envio=Mensaje.EN_COLA, ultimo_error='')
        transaction.on_commit(lambda: enviar_mensaje.delay(m.pk))
        return Response({'id': m.pk, 'estado_envio': Mensaje.EN_COLA}, status=status.HTTP_202_ACCEPTED)


class VencimientosView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_vencimientos', summary='Pendientes: correos con plazo y tareas',
        description='Lo mismo que «Vencimientos» en la web, ordenado por fecha (lo vencido primero).',
        parameters=[OpenApiParameter('mios', str, description='1 = solo lo mío.')],
        responses={200: inline_serializer('Vencimiento', {
            'tipo': serializers.ChoiceField(choices=['correo', 'tarea']), 'titulo': serializers.CharField(),
            'hilo_id': serializers.IntegerField(), 'cuenta': serializers.CharField(),
            'tarea_id': serializers.IntegerField(allow_null=True), 'vence_en': serializers.DateTimeField(),
            'vencido': serializers.BooleanField(), 'prioridad': serializers.CharField(),
            'estado': serializers.CharField(), 'responsable': serializers.CharField(allow_null=True)}, many=True),
            401: ERRORES[401]},
    )
    def get(self, request):
        filas = seg.vencimientos(cuentas_de(request.user), request.user, request.query_params.get('mios') == '1')
        return Response([{
            'tipo': f['tipo'], 'titulo': f['titulo'], 'hilo_id': f['hilo'].pk, 'cuenta': f['hilo'].cuenta.direccion,
            'tarea_id': f['tarea'].pk if f.get('tarea') else None, 'vence_en': f['vence_en'], 'vencido': f['vencido'],
            'prioridad': f['prioridad'], 'estado': f['estado'],
            'responsable': nombre_usuario(f['responsable']) if f['responsable'] else None,
        } for f in filas])


# ------------------------------------------------------------------ «+ Cotización» desde el correo

def _puede_cotizar(user):
    return trabajador_tiene_permiso(user, 'cotizaciones.crear')


class CotizacionEntradaSerializer(serializers.Serializer):
    cliente_id = serializers.IntegerField(required=False, allow_null=True)
    persona_contacto = serializers.CharField(required=False, allow_blank=True, max_length=150)
    correo_contacto = serializers.CharField(required=False, allow_blank=True, max_length=150)
    telefono_contacto = serializers.CharField(required=False, allow_blank=True, max_length=30)
    asunto_servicio = serializers.CharField(required=False, allow_blank=True, max_length=200)
    proyecto_asociado = serializers.CharField(required=False, allow_blank=True, max_length=200)
    referencia = serializers.CharField(required=False, allow_blank=True, max_length=40)
    items = serializers.ListField(
        child=inline_serializer('ItemCotizacion', {
            'servicio_id': serializers.IntegerField(), 'cantidad': serializers.IntegerField(min_value=1)}),
        required=False, default=list)
    encontrados = serializers.ListField(child=serializers.CharField(), required=False, default=list,
                                        help_text='Campos que el sistema leyó (verde en la pantalla del LIMS).')


class CotizacionView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_hilo_cotizacion_propuesta', summary='«+ Cotización»: lo que se leyó del correo',
        description='Cliente, contacto, teléfono, proyecto, referencia SOL y ensayos del catálogo con cantidad. '
                    '`por_revisar` = lo que falta o es dudoso (ámbar en la web). Requiere rol «gestiona» y '
                    'cotizaciones.crear.',
        responses={200: inline_serializer('PropuestaCotizacion', {
            'cliente': inline_serializer('ClienteCorto', {'id': serializers.IntegerField(),
                                                          'razon_social': serializers.CharField()}, allow_null=True),
            'cliente_como': serializers.CharField(allow_blank=True),
            'candidatos': inline_serializer('ClienteCandidato', {'id': serializers.IntegerField(),
                                                                 'razon_social': serializers.CharField()}, many=True),
            'persona_contacto': serializers.CharField(), 'correo_contacto': serializers.CharField(),
            'telefono_contacto': serializers.CharField(), 'asunto_servicio': serializers.CharField(),
            'proyecto_asociado': serializers.CharField(), 'referencia': serializers.CharField(),
            'items': inline_serializer('ItemPropuesto', {
                'servicio_id': serializers.IntegerField(), 'codigo': serializers.CharField(),
                'nombre': serializers.CharField(), 'cantidad': serializers.IntegerField(),
                'dudoso': serializers.BooleanField()}, many=True),
            'por_revisar': serializers.ListField(child=serializers.CharField()),
        }), **ERRORES},
    )
    def get(self, request, pk):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        if not _puede_cotizar(request.user):
            raise PermissionDenied('No tienes permiso para crear cotizaciones.')
        p = cot.proponer_cotizacion(hilo)
        corto = (lambda c: {'id': c.pk, 'razon_social': c.razon_social})
        return Response({
            'cliente': corto(p['cliente']) if p['cliente'] else None, 'cliente_como': p.get('cliente_como') or '',
            'candidatos': [corto(c) for c in p.get('candidatos') or []],
            **{k: p.get(k) or '' for k in ('persona_contacto', 'correo_contacto', 'telefono_contacto',
                                           'asunto_servicio', 'proyecto_asociado', 'referencia')},
            'items': [{'servicio_id': i['servicio_id'], 'codigo': i['codigo'] or '', 'nombre': i['nombre'],
                       'cantidad': i['cantidad'], 'dudoso': bool(i.get('dudoso'))} for i in p['items']],
            'por_revisar': p['por_revisar'],
        })

    @extend_schema(
        tags=[TAG], operation_id='correo_hilo_cotizacion_continuar', summary='«+ Cotización»: continuar en el LIMS',
        description='Firma lo revisado (2 h, atado al usuario) y devuelve el enlace a «Nueva cotización» del LIMS con '
                    'esos datos puestos. Aquí no se guarda nada: el número de oferta se asigna al guardar en el LIMS '
                    '(pide la sesión web).',
        request=CotizacionEntradaSerializer,
        responses={200: inline_serializer('CotizacionEnlace', {'url': serializers.URLField()}), **ERRORES},
    )
    def post(self, request, pk):
        from clientes.models import Cliente
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        if not _puede_cotizar(request.user):
            raise PermissionDenied('No tienes permiso para crear cotizaciones.')
        entrada = CotizacionEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        cliente_id = d.get('cliente_id')
        datos = {
            'cliente_id': cliente_id if cliente_id and Cliente.objects.filter(pk=cliente_id).exists() else None,
            **{k: (d.get(k) or '').strip() for k in ('persona_contacto', 'correo_contacto', 'telefono_contacto',
                                                     'asunto_servicio', 'proyecto_asociado')},
            'referencia': (d.get('referencia') or '').strip().upper(),
            'items': [(i['servicio_id'], i['cantidad']) for i in d['items']],
            'encontrados': [c for c in d['encontrados'] if c.isidentifier()],
        }
        token = cot.token_cotizacion(request.user, hilo, datos)
        ruta = reverse('servicios:crear_cotizacion', urlconf=URLCONF_LAB)
        return Response({'url': url_lab(request, ruta, desde_correo=token)})


class ClientesView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_clientes', summary='Buscar cliente (para «+ Cotización»)',
        description='Solo con cotizaciones.crear. Hasta 20, por razón social o RUC.',
        parameters=[OpenApiParameter('q', str)],
        responses={200: inline_serializer('ClienteBuscado', {
            'id': serializers.IntegerField(), 'razon_social': serializers.CharField(), 'ruc': serializers.CharField()},
            many=True), **ERRORES},
    )
    def get(self, request):
        from clientes.models import Cliente
        if not _puede_cotizar(request.user):
            raise PermissionDenied('No tienes permiso para crear cotizaciones.')
        q = (request.query_params.get('q') or '').strip()[:100]
        clientes = Cliente.objects.all()
        if q:
            clientes = clientes.filter(Q(razon_social__icontains=q) | Q(ruc__icontains=q))
        return Response(list(clientes.order_by('razon_social').values('id', 'razon_social', 'ruc')[:20]))


# ------------------------------------------------------------------ adjuntar la cotización PDF a un borrador

class CotizacionesView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_cotizaciones', summary='Cotizaciones para adjuntar su PDF',
        description='Solo con cotizaciones.ver. Las 15 más recientes que coinciden.',
        parameters=[OpenApiParameter('q', str, description='Número, cliente o asunto.')],
        responses={200: inline_serializer('CotizacionCorta', {
            'id': serializers.IntegerField(), 'numero': serializers.CharField(), 'cliente': serializers.CharField(),
            'asunto': serializers.CharField(), 'fecha': serializers.DateField(), 'estado': serializers.CharField()},
            many=True), **ERRORES},
    )
    def get(self, request):
        from servicios.models import Cotizacion
        if not trabajador_tiene_permiso(request.user, 'cotizaciones.ver'):
            raise PermissionDenied
        q = (request.query_params.get('q') or '').strip()[:100]
        cotizaciones = Cotizacion.objects.filter(es_plantilla=False).select_related('cliente')
        if q:
            cotizaciones = cotizaciones.filter(
                Q(numero_oferta__icontains=q) | Q(cliente__razon_social__icontains=q) | Q(asunto_servicio__icontains=q))
        return Response([{
            'id': c.pk, 'numero': c.numero_oferta or f'#{c.pk}', 'cliente': c.cliente.razon_social if c.cliente_id else '',
            'asunto': c.asunto_servicio or '', 'fecha': c.fecha_generacion, 'estado': c.estado,
        } for c in cotizaciones.order_by('-fecha_generacion', '-pk')[:15]])


class AdjuntarCotizacionSerializer(serializers.Serializer):
    cotizacion_id = serializers.IntegerField()


class AdjuntarCotizacionView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_borrador_adjuntar_cotizacion', summary='Adjuntar el PDF de una cotización',
        description='El PDF se genera en segundo plano (Celery) y aparece en los adjuntos del borrador en unos '
                    'segundos (volver a pedir el borrador).',
        request=AdjuntarCotizacionSerializer,
        responses={202: inline_serializer('CotizacionPendiente', {'pendiente': serializers.BooleanField()}),
                   400: ERROR_400, **ERRORES},
    )
    def post(self, request, pk):
        from correo.tasks import adjuntar_cotizacion
        from servicios.models import Cotizacion
        b = exigir_mensaje(request.user, pk, GESTIONA)
        if b.estado_envio != Mensaje.BORRADOR:
            raise Http404('Ese mensaje ya no es un borrador.')
        if not trabajador_tiene_permiso(request.user, 'cotizaciones.ver'):
            raise PermissionDenied
        entrada = AdjuntarCotizacionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        cot_id = entrada.validated_data['cotizacion_id']
        if not Cotizacion.objects.filter(pk=cot_id, es_plantilla=False).exists():
            return _error('Cotización no encontrada.', 'cotizacion_id')
        usuario_id = request.user.pk
        transaction.on_commit(lambda: adjuntar_cotizacion.delay(b.pk, cot_id, usuario_id))
        return Response({'pendiente': True}, status=status.HTTP_202_ACCEPTED)


# ------------------------------------------------------------------ ficha de un contacto

class ContactoView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_contacto', summary='Historial con un contacto (o su empresa)',
        description='Correos con esa persona en mis cuentas (hasta 100), su cliente del LIMS si coincide y, con '
                    'cotizaciones.ver, sus 5 cotizaciones más recientes. Como «Historial» en la web.',
        parameters=[OpenApiParameter('correo', str, required=True),
                    OpenApiParameter('empresa', str, description='1 = todo el dominio de la empresa.')],
        responses={200: inline_serializer('FichaContacto', {
            'correo': serializers.EmailField(), 'nombre': serializers.CharField(allow_blank=True),
            'cliente': serializers.CharField(allow_null=True, help_text='Razón social del cliente del LIMS.'),
            'total': serializers.IntegerField(),
            'cotizaciones': inline_serializer('CotizacionDeContacto', {
                'id': serializers.IntegerField(), 'numero': serializers.CharField(), 'estado': serializers.CharField(),
                'url': serializers.URLField()}, many=True),
            'historial': inline_serializer('MensajeDeContacto', {
                'mensaje_id': serializers.IntegerField(), 'hilo_id': serializers.IntegerField(),
                'cuenta': serializers.CharField(), 'carpeta': serializers.CharField(), 'de': PersonaSerializer(),
                'asunto': serializers.CharField(), 'fecha': serializers.DateTimeField(),
                'enviado': serializers.BooleanField()}, many=True),
        }), **ERRORES},
    )
    def get(self, request):
        from clientes.models import Cliente
        from servicios.models import Cotizacion
        correo = (request.query_params.get('correo') or '').strip().lower()
        if '@' not in correo:
            raise Http404('Correo no válido.')
        dominio = correo.split('@', 1)[1]
        visibles = mensajes_visibles(request.user).exclude(estado_envio=Mensaje.BORRADOR).select_related('cuenta', 'carpeta')
        if request.query_params.get('empresa') == '1':
            historial = visibles.filter(Q(de__iendswith='@' + dominio) | Q(hilo__participantes__correo__iendswith='@' + dominio))
        else:
            historial = visibles.filter(Q(de=correo) | Q(hilo__participantes__correo=correo))
        historial = list(historial.distinct().order_by('-fecha')[:100])
        ficha = Contacto.objects.filter(correo=correo).select_related('cliente').first()
        cliente = ficha.cliente if ficha and ficha.cliente_id else Cliente.objects.filter(correo_contacto__iexact=correo).first()
        cotizaciones = []
        if cliente and trabajador_tiene_permiso(request.user, 'cotizaciones.ver'):
            for c in (Cotizacion.objects.filter(cliente=cliente, es_plantilla=False)
                      .only('pk', 'numero_oferta', 'estado').order_by('-fecha_generacion', '-pk')[:5]):
                cotizaciones.append({
                    'id': c.pk, 'numero': c.numero_oferta or f'#{c.pk}', 'estado': c.estado,
                    'url': url_lab(request, reverse('servicios:ver_pdf_cotizacion', urlconf=URLCONF_LAB, args=[c.pk])),
                })
        nombre = (ficha.nombre if ficha else '') or next((m.de_nombre for m in historial if m.de == correo and m.de_nombre), '')
        return Response({
            'correo': correo, 'nombre': nombre, 'cliente': cliente.razon_social if cliente else None,
            'total': len(historial), 'cotizaciones': cotizaciones,
            'historial': [{
                'mensaje_id': m.pk, 'hilo_id': m.hilo_id, 'cuenta': m.cuenta.slug, 'carpeta': m.carpeta.tipo,
                'de': {'nombre': m.de_nombre, 'correo': m.de}, 'asunto': m.asunto, 'fecha': m.fecha,
                'enviado': m.estado_envio != Mensaje.RECIBIDO,
            } for m in historial],
        })
