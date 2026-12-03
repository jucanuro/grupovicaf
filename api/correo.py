"""Correo en la app móvil (VCF-APP, HU-APP-01 a 05 y 07). Decisiones del Gerente del 2026-12-03.

No hay lógica propia de correo aquí: todo acceso pasa por `correo.cuentas`
(404 si la cuenta no es del usuario, 403 si su rol no alcanza), la lista y la
lectura por `correo.presentacion`, el HTML por `correo.sanitizar` (ya limpio al
guardarlo; al mostrarlo sin imágenes remotas), las respuestas por
`correo.respuestas` y el envío por la tarea Celery `enviar_mensaje` (cola
`correo`). La app nunca recibe credenciales SMTP ni el .eml crudo.
"""
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from correo.asignaciones import asignar_hilo, marcar_atendido
from correo.cuentas import GESTIONA, exigir_cuenta, exigir_hilo, exigir_mensaje
from correo.enlaces import url_adjunto, url_correo
from correo.mensajeria import crear_mensaje, nuevo_message_id
from correo.models import Adjunto, Asignacion, Mensaje
from correo.presentacion import abrir_hilo, cuerpo_para_mostrar, filas_de_hilos, nombre_usuario, panel_cuentas
from correo.respuestas import (
    MODOS, REENVIAR, cita_html, copiar_adjuntos, datos_respuesta, encolar_envio, firma_por_defecto,
)
from correo.sanitizar import texto_a_html, tiene_imagenes_remotas

from .serializers import ErrorSerializer

TAG = 'Correo'
POR_PAGINA = 20       # [Decisión Gerente 2026-12-03]: 20 por página, «Cargar más», hasta 50
MAX_POR_PAGINA = 50
ERRORES = {
    401: OpenApiResponse(ErrorSerializer, description='Sin token o token vencido.'),
    403: OpenApiResponse(ErrorSerializer, description='Clave temporal o rol insuficiente en la cuenta.'),
    404: OpenApiResponse(ErrorSerializer, description='No existe o no es de tus cuentas.'),
}


class ResponderThrottle(UserRateThrottle):
    scope = 'correo_responder'


# ------------------------------------------------------------------ salidas

class PersonaSerializer(serializers.Serializer):
    nombre = serializers.CharField(allow_blank=True)
    correo = serializers.EmailField()


class CarpetaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    tipo = serializers.CharField(help_text='entrada, salida, enviados, borradores, archivados, spam, papelera o personal.')
    nombre = serializers.CharField()
    no_leidos = serializers.IntegerField()
    total = serializers.IntegerField()
    contador = serializers.IntegerField(help_text='Número a mostrar: total en salida y borradores; no leídos en las demás.')


class CuentaSerializer(serializers.Serializer):
    slug = serializers.CharField()
    direccion = serializers.EmailField()
    nombre = serializers.CharField()
    personal = serializers.BooleanField(help_text='Buzón de una sola persona (se muestra arriba).')
    rol = serializers.ChoiceField(choices=['lectura', 'gestiona', 'administra'])
    puede_gestionar = serializers.BooleanField(help_text='Puede responder, marcar, asignar y marcar atendido.')
    no_leidos = serializers.IntegerField(help_text='No leídos en la bandeja de entrada.')
    carpetas = CarpetaSerializer(many=True)


class UsuarioCortoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()


class AsignacionSerializer(serializers.Serializer):
    asignado_a = UsuarioCortoSerializer()
    estado = serializers.ChoiceField(choices=['pendiente', 'atendido'])


class EstadoAsignacionSerializer(serializers.Serializer):
    asignacion = AsignacionSerializer(allow_null=True, help_text='null = sin asignar.')


class FilaHiloSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    asunto = serializers.CharField(allow_blank=True)
    de = PersonaSerializer(help_text='Remitente del último mensaje (en Enviados: la propia cuenta).')
    para = PersonaSerializer(many=True)
    extracto = serializers.CharField(allow_blank=True, help_text='Texto plano, sin HTML.')
    fecha = serializers.DateTimeField()
    mensajes = serializers.IntegerField(help_text='Mensajes del hilo en esta carpeta.')
    no_leido = serializers.BooleanField()
    adjuntos = serializers.BooleanField()
    tipos_adjunto = serializers.ListField(child=serializers.CharField(), help_text='Hasta 3 etiquetas: PDF, Excel…')
    enviado = serializers.BooleanField(help_text='El último mensaje salió de VICAF.')
    estado_envio = serializers.CharField()
    asignacion = AsignacionSerializer(allow_null=True)


class PaginaHilosSerializer(serializers.Serializer):
    pagina = serializers.IntegerField()
    paginas = serializers.IntegerField()
    por_pagina = serializers.IntegerField()
    total = serializers.IntegerField(help_text='Conversaciones en la carpeta.')
    desde = serializers.IntegerField(help_text='Posición de la primera fila de esta página (desde 1; 0 si está vacía).')
    hasta = serializers.IntegerField(help_text='Posición de la última fila: «Mostrando 1–20 de 143» = desde/hasta (acumulado)/total.')
    hay_mas = serializers.BooleanField(help_text='Mostrar «Cargar más».')
    resultados = FilaHiloSerializer(many=True)


class AdjuntoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    tipo_mime = serializers.CharField()
    tamano = serializers.IntegerField(help_text='Bytes.')


class MensajeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    de = PersonaSerializer()
    para = PersonaSerializer(many=True)
    cc = PersonaSerializer(many=True)
    asunto = serializers.CharField(allow_blank=True)
    fecha = serializers.DateTimeField()
    nuevo = serializers.BooleanField(help_text='No estaba leído antes de abrir el hilo (abrirlo lo marca leído).')
    enviado = serializers.BooleanField()
    estado_envio = serializers.ChoiceField(
        choices=['recibido', 'en_cola', 'enviado', 'fallido'], help_text='«fallido» = Falló el envío (rebote).')
    sin_verificar = serializers.BooleanField(
        help_text='Remitente externo sin firma DKIM: mostrar el aviso de posible suplantación, igual que la web.')
    cuerpo_html = serializers.CharField(
        allow_blank=True,
        help_text='HTML ya sanitizado (nh3), sin scripts y sin imágenes remotas. Las imágenes del cuerpo (cid:) '
                  'apuntan a un enlace firmado de 300 s. Pintar en un WebView sin JavaScript.')
    cuerpo_texto = serializers.CharField(allow_blank=True)
    imagenes_remotas_bloqueadas = serializers.BooleanField()
    adjuntos = AdjuntoSerializer(many=True)


class HiloSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    asunto = serializers.CharField(allow_blank=True)
    cuenta = inline_serializer('CuentaCorta', {
        'slug': serializers.CharField(), 'direccion': serializers.EmailField(), 'nombre': serializers.CharField(),
    })
    puede_gestionar = serializers.BooleanField()
    asignacion = AsignacionSerializer(allow_null=True)
    asignables = UsuarioCortoSerializer(many=True, help_text='A quién se puede asignar (gestionan la cuenta).')
    mensajes = MensajeSerializer(many=True, help_text='Del más antiguo al más reciente; sin borradores.')


# ------------------------------------------------------------------ entradas

class ResponderSerializer(serializers.Serializer):
    modo = serializers.ChoiceField(choices=list(MODOS), default='responder')
    mensaje_id = serializers.IntegerField(
        required=False, help_text='Mensaje del hilo al que se responde. Sin él: el último mensaje del hilo.')
    texto = serializers.CharField(required=False, allow_blank=True, help_text='Cuerpo en texto plano (lo normal en la app).')
    html = serializers.CharField(required=False, allow_blank=True, help_text='Cuerpo en HTML; se sanitiza en el servidor.')
    para = serializers.ListField(
        child=serializers.CharField(), required=False,
        help_text='Reemplaza los destinatarios sugeridos. Obligatorio al reenviar.')
    cc = serializers.ListField(child=serializers.CharField(), required=False, help_text='Reemplaza la copia sugerida.')
    clave = serializers.CharField(
        required=False, max_length=64,
        help_text='Identificador único que genera la app (p. ej. UUID). Si la app reintenta con la misma clave, '
                  'no se envía dos veces: devuelve el mismo mensaje.')

    def validate(self, datos):
        for campo in ('para', 'cc'):
            if campo in datos:
                lista = []
                for valor in datos[campo]:
                    valor = (valor or '').strip()
                    try:
                        validate_email(valor)
                    except ValidationError:
                        raise serializers.ValidationError({campo: [f'«{valor}» no es un correo válido.']})
                    lista.append({'nombre': '', 'correo': valor.lower()})
                datos[campo] = lista
        if not (datos.get('texto') or '').strip() and not (datos.get('html') or '').strip():
            raise serializers.ValidationError({'texto': ['Escribe la respuesta.']})
        return datos


class LeidoSerializer(serializers.Serializer):
    leido = serializers.BooleanField(default=True)


class AsignarSerializer(serializers.Serializer):
    usuario_id = serializers.IntegerField(allow_null=True, help_text='null = quitar la asignación.')


class AtendidoSerializer(serializers.Serializer):
    atendido = serializers.BooleanField(default=True)


# ------------------------------------------------------------------ armado

def _asignacion(hilo):
    a = Asignacion.objects.filter(hilo=hilo).select_related('asignado_a__trabajadorprofile').first()
    if a is None:
        return None
    return {'asignado_a': {'id': a.asignado_a_id, 'nombre': nombre_usuario(a.asignado_a)}, 'estado': a.estado}


def _personas(lista):
    return [{'nombre': p.get('nombre') or '', 'correo': p.get('correo') or ''} for p in lista or []]


def _url_adjunto_absoluta(request):
    # El enlace firmado vive en el host del correo y no usa sesión: sirve en la app.
    return lambda adjunto: url_correo(request, url_adjunto(adjunto))


def _mensaje(request, m):
    return {
        'id': m.pk,
        'de': {'nombre': m.de_nombre, 'correo': m.de},
        'para': _personas(m.para), 'cc': _personas(m.cc),
        'asunto': m.asunto, 'fecha': m.fecha, 'nuevo': not m.leido,
        'enviado': m.estado_envio != Mensaje.RECIBIDO,
        'estado_envio': m.estado_envio,
        'sin_verificar': m.sin_verificar,
        'cuerpo_html': cuerpo_para_mostrar(m, imagenes=False, url=_url_adjunto_absoluta(request)),
        'cuerpo_texto': m.cuerpo_texto,
        'imagenes_remotas_bloqueadas': tiene_imagenes_remotas(m.cuerpo_html),
        'adjuntos': [
            {'id': a.pk, 'nombre': a.nombre, 'tipo_mime': a.tipo_mime, 'tamano': a.tamano}
            for a in m.adjuntos.all() if not a.incrustado
        ],
    }


def _hilo(request, hilo, lectura):
    return {
        'id': hilo.pk, 'asunto': hilo.asunto,
        'cuenta': {'slug': hilo.cuenta.slug, 'direccion': hilo.cuenta.direccion, 'nombre': hilo.cuenta.nombre},
        'puede_gestionar': lectura['puede_gestionar'],
        'asignacion': _asignacion(hilo),
        'asignables': [{'id': pk, 'nombre': nombre} for pk, nombre in lectura['asignables']],
        'mensajes': [_mensaje(request, m) for m in lectura['mensajes']],
    }


# ------------------------------------------------------------------ vistas

class CuentasView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_cuentas', summary='Mis cuentas de correo y sus carpetas (HU-APP-01)',
        description='Solo las cuentas activas a las que el usuario tiene acceso, buzones personales primero. '
                    'Lista vacía si no tiene ninguna (o no tiene el permiso correo.ver).',
        responses={200: CuentaSerializer(many=True), 401: ERRORES[401], 403: ERRORES[403]},
    )
    def get(self, request):
        datos = []
        for c in panel_cuentas(request.user):
            datos.append({
                'slug': c.slug, 'direccion': c.direccion, 'nombre': c.nombre, 'personal': c.personal,
                'rol': c.rol, 'puede_gestionar': c.puede_gestionar, 'no_leidos': c.no_leidos,
                'carpetas': [
                    {'id': k.pk, 'tipo': k.tipo, 'nombre': k.nombre, 'no_leidos': k.no_leidos,
                     'total': k.total, 'contador': k.contador}
                    for k in c.lista_carpetas
                ],
            })
        return Response(datos)


class HilosView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_hilos', summary='Conversaciones de una carpeta (HU-APP-02)',
        description=f'Una fila por conversación con su último mensaje en la carpeta, de la más reciente a la más '
                    f'antigua, de {POR_PAGINA} en {POR_PAGINA} (hasta {MAX_POR_PAGINA} con `por_pagina`). La misma lista '
                    f'que la web. La app pide la página siguiente con «Cargar más» y descarta las filas con un `id` '
                    f'que ya tiene (si entra correo nuevo, la lista se corre una fila).',
        parameters=[
            OpenApiParameter('p', int, description='Página (desde 1). Si se pasa de la última, devuelve la última.'),
            OpenApiParameter('por_pagina', int, description=f'Filas por página, de 1 a {MAX_POR_PAGINA} (por defecto {POR_PAGINA}).'),
        ],
        responses={200: PaginaHilosSerializer, **ERRORES},
    )
    def get(self, request, slug, carpeta_id):
        cuenta = exigir_cuenta(request.user, slug)
        carpeta = cuenta.carpetas.filter(pk=carpeta_id).first()
        if carpeta is None:
            raise Http404('Carpeta no disponible.')
        try:
            por_pagina = min(max(int(request.query_params.get('por_pagina', POR_PAGINA)), 1), MAX_POR_PAGINA)
        except ValueError:
            por_pagina = POR_PAGINA
        filas, pagina = filas_de_hilos(request, {'carpeta': carpeta}, '', por_pagina=por_pagina)
        resultados = []
        for f in filas:
            m, a = f['mensaje'], f['asignacion']
            resultados.append({
                'id': f['hilo'].pk, 'asunto': m.asunto or f['hilo'].asunto,
                'de': {'nombre': m.de_nombre, 'correo': m.de}, 'para': _personas(m.para),
                'extracto': m.vista_previa, 'fecha': m.fecha, 'mensajes': f['n'],
                'no_leido': f['no_leido'], 'adjuntos': f['adjunto'],
                'tipos_adjunto': [t['etiqueta'] for t in f['tipos']],
                'enviado': f['enviado'], 'estado_envio': m.estado_envio,
                'asignacion': {'asignado_a': {'id': a.asignado_a_id, 'nombre': nombre_usuario(a.asignado_a)},
                               'estado': a.estado} if a else None,
            })
        return Response({
            'pagina': pagina.number, 'paginas': pagina.paginator.num_pages, 'por_pagina': por_pagina,
            'total': pagina.paginator.count, 'desde': pagina.start_index(), 'hasta': pagina.end_index(),
            'hay_mas': pagina.has_next(), 'resultados': resultados,
        })


class HiloView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_hilo', summary='Leer una conversación (HU-APP-03)',
        description='Devuelve los mensajes con el HTML limpio y sin imágenes remotas, y los marca como leídos '
                    '(como al abrirlo en la web; queda «abrió» en la bitácora). Los mensajes en Papelera o No deseado '
                    'solo salen si se pasa esa carpeta.',
        parameters=[OpenApiParameter('carpeta', int, description='Carpeta desde la que se abre (para ver Papelera o No deseado).')],
        responses={200: HiloSerializer, **ERRORES},
    )
    def get(self, request, pk):
        hilo = exigir_hilo(request.user, pk)
        carpeta_id = request.query_params.get('carpeta', '')
        carpeta = hilo.cuenta.carpetas.filter(pk=carpeta_id).first() if carpeta_id.isdigit() else None
        lectura = abrir_hilo(request, hilo, carpeta)
        if lectura is None:
            raise Http404('Conversación sin mensajes.')
        return Response(_hilo(request, hilo, lectura))


class LeidoView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_hilo_leido', summary='Marcar una conversación como leída o no leída',
        description='Requiere rol «gestiona» o más en la cuenta (igual que la web).',
        request=LeidoSerializer,
        responses={200: inline_serializer('LeidoRespuesta', {
            'leido': serializers.BooleanField(), 'mensajes': serializers.IntegerField()}), 400: OpenApiResponse(), **ERRORES},
    )
    def post(self, request, pk):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        entrada = LeidoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        leido = entrada.validated_data['leido']
        n = hilo.mensajes.exclude(estado_envio=Mensaje.BORRADOR).update(leido=leido)
        return Response({'leido': leido, 'mensajes': n})


class EnlaceAdjuntoView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_adjunto_enlace', summary='Enlace de descarga de un adjunto (HU-APP-04)',
        description='Enlace firmado que vence a los 300 s (en producción redirige a una URL prefirmada de R2). '
                    'Se pide justo antes de descargar; no necesita el token para abrirse.',
        responses={200: inline_serializer('EnlaceAdjunto', {
            'url': serializers.URLField(), 'expira_en': serializers.IntegerField(help_text='Segundos.'),
            'nombre': serializers.CharField(), 'tipo_mime': serializers.CharField(), 'tamano': serializers.IntegerField(),
        }), **ERRORES},
    )
    def get(self, request, pk):
        adjunto = Adjunto.objects.filter(pk=pk).only('pk', 'mensaje_id', 'nombre', 'tipo_mime', 'tamano').first()
        if adjunto is None:
            raise Http404('Adjunto no disponible.')
        exigir_mensaje(request.user, adjunto.mensaje_id)  # 404 si la cuenta no es suya
        return Response({
            'url': _url_adjunto_absoluta(request)(adjunto), 'expira_en': settings.CORREO_URL_FIRMADA_SEGUNDOS,
            'nombre': adjunto.nombre, 'tipo_mime': adjunto.tipo_mime, 'tamano': adjunto.tamano,
        })


class ResponderView(APIView):
    throttle_classes = [ResponderThrottle]

    @extend_schema(
        tags=[TAG], operation_id='correo_hilo_responder', summary='Responder, responder a todos o reenviar (HU-APP-05)',
        description=(
            'Requiere rol «gestiona» o más. Sale de la misma cuenta del hilo con su firma predeterminada y la cita '
            'del original, igual que la web; queda en la Bandeja de salida y la cola de Celery lo envía. '
            'Si rebota, el mensaje pasa a estado «fallido» (se ve al volver a abrir el hilo). '
            'Reenviar conserva los adjuntos del original. Sin `para` se usan los destinatarios de la web.'
        ),
        request=ResponderSerializer,
        responses={
            202: inline_serializer('RespuestaEnCola', {
                'id': serializers.IntegerField(), 'hilo_id': serializers.IntegerField(),
                'estado_envio': serializers.CharField(), 'asunto': serializers.CharField(),
                'para': PersonaSerializer(many=True), 'cc': PersonaSerializer(many=True),
            }),
            400: OpenApiResponse(description='Errores por campo: {"para": [...], "texto": [...]}.'),
            429: OpenApiResponse(ErrorSerializer, description='Demasiados envíos seguidos.'),
            **ERRORES,
        },
    )
    def post(self, request, pk):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        entrada = ResponderSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data

        llave = f'api:correo:responder:{request.user.pk}:{d["clave"]}' if d.get('clave') else None
        if llave and (previo := cache.get(llave)):
            return Response(previo, status=status.HTTP_202_ACCEPTED)

        candidatos = hilo.mensajes.exclude(estado_envio=Mensaje.BORRADOR)
        if d.get('mensaje_id'):
            candidatos = candidatos.filter(pk=d['mensaje_id'])
        else:
            candidatos = candidatos.exclude(carpeta__tipo__in=['papelera', 'spam'])
        original = candidatos.order_by('-fecha').first()
        if original is None:
            raise Http404('Mensaje no disponible.')
        original = exigir_mensaje(request.user, original.pk, GESTIONA)

        sugerido = datos_respuesta(original, d['modo'])
        para = d['para'] if 'para' in d else sugerido['para']
        cc = d['cc'] if 'cc' in d else sugerido['cc']
        if d['modo'] == REENVIAR and not d.get('para'):
            return Response({'para': ['Indica a quién reenviar.']}, status=status.HTTP_400_BAD_REQUEST)
        if not (para or cc):
            return Response({'para': ['Agrega al menos un destinatario.']}, status=status.HTTP_400_BAD_REQUEST)
        total = sum(a.tamano for a in sugerido['adjuntos'])
        if total > settings.CORREO_MAX_ADJUNTOS_BYTES:
            return Response({'adjuntos': ['Los adjuntos superan los 25 MB.']}, status=status.HTTP_400_BAD_REQUEST)

        cuenta = original.cuenta
        cuerpo = d.get('html') or texto_a_html(d.get('texto', ''))
        with transaction.atomic():
            b = crear_mensaje(
                cuenta, 'borradores', de=cuenta.direccion, de_nombre=cuenta.nombre, para=para, cc=cc,
                asunto=sugerido['asunto'], html=cuerpo + firma_por_defecto(request.user, cuenta, respuesta=True),
                in_reply_to=sugerido['in_reply_to'], references=sugerido['references'], leido=True,
                estado=Mensaje.BORRADOR, creado_por=request.user, hilo=original.hilo,
                message_id=nuevo_message_id(cuenta),
            )
            copiar_adjuntos(b, sugerido['adjuntos'])
            encolar_envio(b, request.user, cita_html(b, original))
        datos = {
            'id': b.pk, 'hilo_id': b.hilo_id, 'estado_envio': Mensaje.EN_COLA, 'asunto': b.asunto,
            'para': _personas(b.para), 'cc': _personas(b.cc),
        }
        if llave:
            cache.set(llave, datos, timeout=60 * 60)
        return Response(datos, status=status.HTTP_202_ACCEPTED)


class AsignarView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_hilo_asignar', summary='Asignar la conversación (HU-APP-07)',
        description='Requiere rol «gestiona» o más. Solo a quien gestiona esa cuenta (ver `asignables` del hilo). '
                    'Queda en la bitácora.',
        request=AsignarSerializer,
        responses={200: EstadoAsignacionSerializer, 400: OpenApiResponse(), **ERRORES},
    )
    def post(self, request, pk):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        entrada = AsignarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            asignar_hilo(hilo, request.user, entrada.validated_data['usuario_id'])
        except ValueError as exc:
            return Response({'usuario_id': [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'asignacion': _asignacion(hilo)})


class AtendidoView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_hilo_atendido', summary='Marcar la conversación atendida o pendiente (HU-APP-07)',
        description='Requiere rol «gestiona» o más. Sin asignación previa, queda asignada a quien la marca (como la web).',
        request=AtendidoSerializer,
        responses={200: EstadoAsignacionSerializer, 400: OpenApiResponse(), **ERRORES},
    )
    def post(self, request, pk):
        hilo = exigir_hilo(request.user, pk, GESTIONA)
        entrada = AtendidoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        marcar_atendido(hilo, request.user, entrada.validated_data['atendido'])
        return Response({'asignacion': _asignacion(hilo)})
