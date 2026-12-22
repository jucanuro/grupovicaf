"""Correo en la app móvil (VCF-APP, HU-APP-01 a 08; push en v1.1 aparte). Decisiones del Gerente del 2026-12-03.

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
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from correo.asignaciones import asignar_hilo, marcar_atendido
from correo.buscador import MAXIMO as MAXIMO_BUSQUEDA, buscar_mensajes
from correo.busqueda import indexar
from correo.cuentas import GESTIONA, exigir_cuenta, exigir_hilo, exigir_mensaje, permite, roles_de
from correo.enlaces import url_adjunto, url_correo, url_visor
from correo.directorio import sugerir
from correo.firma_bloque import envolver, separar
from correo.mensajeria import (
    actualizar_tiene_adjuntos, agregar_adjunto, crear_mensaje, nuevo_message_id, preparar_cuerpo,
)
from correo.models import Adjunto, Asignacion, Mensaje, PlantillaRespuesta
from correo.seguimiento import esta_vencido, plantilla_para
from correo.presentacion import abrir_hilo, cuerpo_para_mostrar, filas_de_hilos, nombre_usuario, panel_cuentas
from correo.respuestas import (
    MODOS, REENVIAR, NoSePuedeDeshacer, cita_html, copiar_adjuntos, cuentas_para_enviar, datos_respuesta,
    deshacer_envio, encolar_envio, firma_por_defecto, firmas_de, original_de, segundos_para_deshacer,
)
from correo.sanitizar import html_a_texto, texto_a_html, tiene_imagenes_remotas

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
    asignado_a = UsuarioCortoSerializer(allow_null=True, help_text='null = sin responsable (puede tener estado y plazo).')
    estado = serializers.ChoiceField(choices=['pendiente', 'en_proceso', 'esperando', 'resuelto', 'cerrado', 'atendido'])
    estado_nombre = serializers.CharField()
    prioridad = serializers.ChoiceField(choices=['alta', 'normal', 'baja'])
    vence_en = serializers.DateTimeField(allow_null=True, help_text='Responder antes de.')
    recordatorio_en = serializers.DateTimeField(allow_null=True)
    vencido = serializers.BooleanField(help_text='Abierta y con el plazo ya pasado (en rojo, como la web).')
    abierta = serializers.BooleanField(help_text='Pendiente, en proceso o esperando al cliente.')


class EstadoAsignacionSerializer(serializers.Serializer):
    asignacion = AsignacionSerializer(allow_null=True, help_text='null = sin asignar.')


class EtiquetaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    color = serializers.CharField(help_text='Hexadecimal, p. ej. #B91C1C.')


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
    mensaje_id = serializers.IntegerField(help_text='Último mensaje de la fila. En Borradores: el borrador a abrir en Redactar.')
    borrador = serializers.BooleanField(help_text='La fila es un borrador (se abre en Redactar, no como conversación).')
    fijado = serializers.BooleanField()
    vencido = serializers.BooleanField()
    etiquetas = EtiquetaSerializer(many=True)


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
                  'apuntan a un enlace firmado de 300 s. Pintar sin JavaScript (la app usa widgets nativos).')
    cuerpo_texto = serializers.CharField(allow_blank=True)
    imagenes_remotas_bloqueadas = serializers.BooleanField()
    adjuntos = AdjuntoSerializer(many=True)


class TareaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    titulo = serializers.CharField()
    responsable = UsuarioCortoSerializer(allow_null=True)
    vence_en = serializers.DateTimeField(allow_null=True)
    prioridad = serializers.CharField()
    hecha = serializers.BooleanField()
    vencida = serializers.BooleanField()


class VinculoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    tipo = serializers.ChoiceField(choices=['cotizacion', 'proyecto', 'solicitud', 'informe'])
    tipo_nombre = serializers.CharField()
    codigo = serializers.CharField()
    url = serializers.CharField(allow_blank=True, help_text='Abre el registro en el LIMS (pide sesión web).')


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
    fijado = serializers.BooleanField()
    etiquetas = EtiquetaSerializer(many=True)
    notas = inline_serializer('NotaInterna', {
        'id': serializers.IntegerField(), 'autor': serializers.CharField(), 'texto': serializers.CharField(),
        'creada_en': serializers.DateTimeField(), 'puede_borrar': serializers.BooleanField()}, many=True,
        help_text='Comentarios del equipo; nunca se envían al cliente.')
    tareas = TareaSerializer(many=True)
    vinculos = VinculoSerializer(many=True, help_text='Cotización, proyecto, solicitud o informe del LIMS.')
    requerimientos = inline_serializer('RequerimientoCorto', {
        'id': serializers.IntegerField(), 'codigo': serializers.CharField(), 'estado': serializers.CharField(),
        'proyecto': serializers.CharField(), 'tipo_ensayo': serializers.CharField(),
        'cantidad_probetas': serializers.IntegerField(allow_null=True), 'fecha_entrega': serializers.DateField(allow_null=True)},
        many=True, help_text='Requerimientos de ensayo registrados antes (solo lectura).')
    eventos = inline_serializer('EventoHilo', {
        'quien': serializers.CharField(), 'que': serializers.CharField(), 'tipo': serializers.CharField(),
        'cuando': serializers.DateTimeField(), 'detalle': serializers.CharField(allow_blank=True)}, many=True,
        help_text='Bitácora: quién hizo qué y cuándo (las 50 últimas, la más reciente primero).')
    plantillas_rapidas = inline_serializer('PlantillaRapida', {
        'id': serializers.IntegerField(), 'texto': serializers.CharField(), 'icono': serializers.CharField()}, many=True)
    carpetas = inline_serializer('CarpetaDestino', {
        'id': serializers.IntegerField(), 'tipo': serializers.CharField(), 'nombre': serializers.CharField()}, many=True,
        help_text='Carpetas de la cuenta (para «Mover a»).')
    puede_cotizar = serializers.BooleanField(help_text='Puede usar «+ Cotización» (gestiona y cotizaciones.crear).')
    plazo_cuenta_horas = serializers.IntegerField(help_text='Plazo de respuesta por defecto de la cuenta.')


# ------------------------------------------------------------------ entradas

class ResponderSerializer(serializers.Serializer):
    modo = serializers.ChoiceField(choices=list(MODOS), default='responder')
    mensaje_id = serializers.IntegerField(
        required=False, help_text='Mensaje del hilo al que se responde. Sin él: el último mensaje del hilo.')
    texto = serializers.CharField(required=False, allow_blank=True, help_text='Cuerpo en texto plano (lo normal en la app). Al reenviar puede ir vacío.')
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
        sin_texto = not (datos.get('texto') or '').strip() and not (datos.get('html') or '').strip()
        if sin_texto and datos.get('modo') != REENVIAR:  # reenviar sin comentario vale, como en la web
            raise serializers.ValidationError({'texto': ['Escribe la respuesta.']})
        return datos


class LeidoSerializer(serializers.Serializer):
    leido = serializers.BooleanField(default=True)


class AsignarSerializer(serializers.Serializer):
    usuario_id = serializers.IntegerField(allow_null=True, help_text='null = quitar la asignación.')


class AtendidoSerializer(serializers.Serializer):
    atendido = serializers.BooleanField(default=True)


# ------------------------------------------------------------------ armado

def _asignacion_datos(a):
    if a is None:
        return None
    return {
        'asignado_a': {'id': a.asignado_a_id, 'nombre': nombre_usuario(a.asignado_a)} if a.asignado_a_id else None,
        'estado': a.estado, 'estado_nombre': a.get_estado_display(), 'prioridad': a.prioridad,
        'vence_en': a.vence_en, 'recordatorio_en': a.recordatorio_en, 'vencido': esta_vencido(a), 'abierta': a.abierta,
    }


def _asignacion(hilo):
    return _asignacion_datos(Asignacion.objects.filter(hilo=hilo).select_related('asignado_a__trabajadorprofile').first())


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


def _etiqueta(e):
    return {'id': e.pk, 'nombre': e.nombre, 'color': e.color}


def _usuario_corto(u):
    return {'id': u.pk, 'nombre': nombre_usuario(u)} if u is not None else None


def _tarea(t):
    return {
        'id': t.pk, 'titulo': t.titulo, 'responsable': _usuario_corto(t.responsable), 'vence_en': t.vence_en,
        'prioridad': t.prioridad, 'hecha': t.hecha,
        'vencida': bool(not t.hecha and t.vence_en and t.vence_en <= timezone.now()),
    }


def _vinculo(v, url=''):
    return {'id': v.pk, 'tipo': v.tipo, 'tipo_nombre': v.get_tipo_display(), 'codigo': v.codigo, 'url': url}


def _nota(n, usuario, administra):
    return {'id': n.pk, 'autor': nombre_usuario(n.autor), 'texto': n.texto, 'creada_en': n.creada_en,
            'puede_borrar': n.autor_id == usuario.pk or administra}


def _hilo(request, hilo, lectura):
    administra = permite(roles_de(request.user).get(hilo.cuenta_id), 'administra')
    return {
        'id': hilo.pk, 'asunto': hilo.asunto,
        'cuenta': {'slug': hilo.cuenta.slug, 'direccion': hilo.cuenta.direccion, 'nombre': hilo.cuenta.nombre},
        'puede_gestionar': lectura['puede_gestionar'],
        'asignacion': _asignacion(hilo),
        'asignables': [{'id': pk, 'nombre': nombre} for pk, nombre in lectura['asignables']],
        'mensajes': [_mensaje(request, m) for m in lectura['mensajes']],
        'fijado': hilo.fijado,
        'etiquetas': [_etiqueta(e) for e in hilo.etiquetas.all()],
        'notas': [_nota(n, request.user, administra) for n in lectura['notas']],
        'tareas': [_tarea(t) for t in lectura['tareas']],
        'vinculos': [_vinculo(v['vinculo'], v['url']) for v in lectura['vinculos']],
        'requerimientos': [{
            'id': r.pk, 'codigo': r.codigo, 'estado': r.get_estado_display(), 'proyecto': r.proyecto,
            'tipo_ensayo': r.tipo_ensayo, 'cantidad_probetas': r.cantidad_probetas, 'fecha_entrega': r.fecha_entrega,
        } for r in lectura['requerimientos']],
        'eventos': [{
            'quien': e['quien'], 'que': e['que'], 'tipo': e['tipo'], 'cuando': e['cuando'],
            'detalle': str((e['detalle'] or {}).get('a', '')) if isinstance(e['detalle'], dict) else '',
        } for e in lectura['eventos']],
        'plantillas_rapidas': [{'id': pk, 'texto': texto, 'icono': icono} for pk, texto, icono in lectura['plantillas_rapidas']],
        'carpetas': [{'id': k.pk, 'tipo': k.tipo, 'nombre': k.nombre} for k in lectura['carpetas_destino']],
        'puede_cotizar': bool(lectura.get('puede_cotizar')),
        'plazo_cuenta_horas': lectura['plazo_cuenta_horas'],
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
                    f'que ya tiene (si entra correo nuevo, la lista se corre una fila). Las fijadas van primero. '
                    f'Filtros como los de la web (responsable, estado, prioridad, etiqueta, vencidos).',
        parameters=[
            OpenApiParameter('p', int, description='Página (desde 1). Si se pasa de la última, devuelve la última.'),
            OpenApiParameter('asignado', str, description='Filtro: yo, ninguno o el id de la persona.'),
            OpenApiParameter('estado', str, description='Filtro: pendiente, en_proceso, esperando, resuelto o cerrado.'),
            OpenApiParameter('prioridad', str, description='Filtro: alta, normal o baja.'),
            OpenApiParameter('etiqueta', int, description='Filtro: id de la etiqueta.'),
            OpenApiParameter('vencidos', str, description='1 = solo las abiertas con el plazo vencido.'),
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
                'asignacion': _asignacion_datos(a),
                'mensaje_id': m.pk, 'borrador': m.estado_envio == Mensaje.BORRADOR,
                'fijado': f['hilo'].fijado, 'vencido': f['vencido'],
                'etiquetas': [_etiqueta(e) for e in f['etiquetas']],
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
            'url_ver': serializers.URLField(help_text='Visor a pantalla completa (vista previa + Descargar), mismo vencimiento.'),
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
            'url_ver': url_correo(request, url_visor(adjunto)),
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
                'deshacer_segundos': serializers.IntegerField(),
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
            'para': _personas(b.para), 'cc': _personas(b.cc), 'deshacer_segundos': segundos_para_deshacer(),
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


# ================================================================ v1.1
# Redactar un correo nuevo con adjuntos, buscar y contactos (HU-APP-06 y 08).
# Mismas reglas que la web: el borrador vive en el servidor (carpeta Borradores
# de la cuenta) y lo puede editar quien gestiona esa cuenta.

MAX_BYTES = settings.CORREO_MAX_ADJUNTOS_BYTES


class BorradorEntradaSerializer(serializers.Serializer):
    cuenta = serializers.SlugField(required=False, help_text='Cuenta desde la que sale (slug). Solo al crear.')
    para = serializers.ListField(child=serializers.CharField(), required=False)
    cc = serializers.ListField(child=serializers.CharField(), required=False)
    cco = serializers.ListField(child=serializers.CharField(), required=False)
    asunto = serializers.CharField(required=False, allow_blank=True, max_length=500)
    texto = serializers.CharField(required=False, allow_blank=True, help_text='Cuerpo en texto plano.')
    html = serializers.CharField(required=False, allow_blank=True, help_text='Cuerpo en HTML; se sanitiza.')
    responder_a = serializers.IntegerField(
        required=False, help_text='Solo al crear: mensaje al que se responde o que se reenvía. La cuenta sale de él; '
                                  'destinatarios, asunto y adjuntos (al reenviar) los pone el servidor, como la web.')
    modo = serializers.ChoiceField(choices=list(MODOS), required=False, default='responder',
                                   help_text='Con `responder_a`: responder, responder_todos o reenviar.')
    plantilla = serializers.IntegerField(required=False, help_text='Con `responder_a`: plantilla de respuesta rellenada.')
    firma_id = serializers.IntegerField(
        required=False, allow_null=True,
        help_text='Al guardar: pone esa firma (de GET correo/firmas/) en lugar de la actual; null = sin firma.')

    def validate(self, datos):
        for campo in ('para', 'cc', 'cco'):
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
        return datos


class BorradorSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    cuenta = serializers.SlugField()
    de = serializers.EmailField()
    para = PersonaSerializer(many=True)
    cc = PersonaSerializer(many=True)
    cco = PersonaSerializer(many=True)
    asunto = serializers.CharField(allow_blank=True)
    cuerpo_texto = serializers.CharField(allow_blank=True, help_text='Lo escrito, sin la firma.')
    firma_html = serializers.CharField(allow_blank=True, help_text='Firma que se agrega al enviar (solo para mostrarla).')
    adjuntos = AdjuntoSerializer(many=True)
    total_adjuntos = serializers.IntegerField(help_text='Bytes.')
    max_adjuntos = serializers.IntegerField(help_text='Límite en bytes (25 MB).')
    actualizado = serializers.DateTimeField()
    modo = serializers.ChoiceField(choices=['nuevo', 'responder', 'reenviar'])
    original = inline_serializer('OriginalCitado', {
        'id': serializers.IntegerField(), 'hilo_id': serializers.IntegerField(), 'de': PersonaSerializer(),
        'fecha': serializers.DateTimeField(), 'asunto': serializers.CharField(), 'extracto': serializers.CharField()},
        allow_null=True, help_text='Mensaje que se cita al final al enviar (respuesta o reenvío).')


def _firma_bloque(user, cuenta, respuesta=False):
    """La firma va siempre como bloque aparte, así editar el texto nunca la toca (igual que la web)."""
    firma = firma_por_defecto(user, cuenta, respuesta=respuesta)
    return firma if (not firma or separar(firma)[1]) else envolver(firma)


def _borrador(b):
    texto, firma = separar(b.cuerpo_html)
    adjuntos = [a for a in b.adjuntos.all() if not a.incrustado]
    original = original_de(b)
    return {
        'modo': 'responder' if b.in_reply_to else ('reenviar' if b.references else 'nuevo'),
        'original': {
            'id': original.pk, 'hilo_id': original.hilo_id, 'de': {'nombre': original.de_nombre, 'correo': original.de},
            'fecha': original.fecha, 'asunto': original.asunto, 'extracto': original.vista_previa,
        } if original else None,
        'id': b.pk, 'cuenta': b.cuenta.slug, 'de': b.de,
        'para': _personas(b.para), 'cc': _personas(b.cc), 'cco': _personas(b.cco), 'asunto': b.asunto,
        'cuerpo_texto': html_a_texto(texto), 'firma_html': firma,
        'adjuntos': [{'id': a.pk, 'nombre': a.nombre, 'tipo_mime': a.tipo_mime, 'tamano': a.tamano} for a in adjuntos],
        'total_adjuntos': sum(a.tamano for a in b.adjuntos.all()), 'max_adjuntos': MAX_BYTES,
        'actualizado': b.actualizado_en,
    }


def _exigir_borrador(user, pk):
    b = exigir_mensaje(user, pk, GESTIONA)
    if b.estado_envio != Mensaje.BORRADOR:
        raise Http404('Ese mensaje ya no es un borrador.')
    return b


def _aplicar(b, d, usuario):
    for campo in ('para', 'cc', 'cco'):
        if campo in d:
            setattr(b, campo, d[campo])
    if 'asunto' in d:
        b.asunto = d['asunto']
    texto_actual, firma = separar(b.cuerpo_html)
    if 'firma_id' in d:
        firma = ''
        if d['firma_id'] is not None:
            elegida = firmas_de(usuario, cuentas_para_enviar(usuario)).filter(pk=d['firma_id']).first()
            if elegida is None:
                raise Http404('Firma no disponible.')
            firma = elegida.html
    if 'texto' in d or 'html' in d:
        cuerpo = d['html'] if d.get('html') else texto_a_html(d.get('texto', ''))
    else:
        cuerpo = texto_actual
    if 'texto' in d or 'html' in d or 'firma_id' in d:
        b.cuerpo_html, b.cuerpo_texto, b.vista_previa = preparar_cuerpo(html=cuerpo)
        b.cuerpo_html += envolver(firma)
    b.fecha = timezone.now()
    b.save()
    indexar(b)


class BorradoresView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_borrador_crear', summary='Correo nuevo, respuesta o reenvío como borrador (HU-APP-06)',
        description='Requiere rol «gestiona» en la cuenta. Queda en Borradores (también se ve en la web) con la firma '
                    'predeterminada aparte. Luego se agregan adjuntos y se envía. Con `responder_a` es una respuesta '
                    '(o reenvío) del mensaje: igual que «Responder» en la web, con cita del original al enviar.',
        request=BorradorEntradaSerializer,
        responses={201: BorradorSerializer, 400: OpenApiResponse(description='Errores por campo.'), **ERRORES},
    )
    def post(self, request):
        entrada = BorradorEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        if d.get('responder_a'):
            return self._respuesta(request, d)
        if not d.get('cuenta'):
            return Response({'cuenta': ['Elige la cuenta desde la que sale.']}, status=status.HTTP_400_BAD_REQUEST)
        cuenta = exigir_cuenta(request.user, d['cuenta'], GESTIONA)
        with transaction.atomic():
            b = crear_mensaje(
                cuenta, 'borradores', de=cuenta.direccion, de_nombre=cuenta.nombre, leido=True,
                html=_firma_bloque(request.user, cuenta), estado=Mensaje.BORRADOR, creado_por=request.user,
                message_id=nuevo_message_id(cuenta),
            )
            _aplicar(b, d, request.user)
        return Response(_borrador(b), status=status.HTTP_201_CREATED)


    def _respuesta(self, request, d):
        """Respuesta o reenvío como borrador (igual que «Responder» de la web): se puede adjuntar, cambiar la
        firma y los destinatarios antes de enviar; el original se cita al enviar."""
        original = exigir_mensaje(request.user, d['responder_a'], GESTIONA)
        if original.estado_envio == Mensaje.BORRADOR:
            raise Http404('Mensaje no disponible.')
        cuenta = original.cuenta
        sugerido = datos_respuesta(original, d['modo'], cuenta)
        cuerpo = ''
        if d.get('plantilla'):
            plantilla = PlantillaRespuesta.objects.filter(pk=d['plantilla'], activa=True).first()
            if plantilla is not None:
                cuerpo = plantilla_para(original.hilo, plantilla)['html']
        with transaction.atomic():
            b = crear_mensaje(
                cuenta, 'borradores', de=cuenta.direccion, de_nombre=cuenta.nombre, para=sugerido['para'],
                cc=sugerido['cc'], asunto=sugerido['asunto'],
                html=_firma_bloque(request.user, cuenta, respuesta=d['modo'] != REENVIAR),
                in_reply_to=sugerido['in_reply_to'], references=sugerido['references'], leido=True,
                estado=Mensaje.BORRADOR, creado_por=request.user, hilo=original.hilo,
                message_id=nuevo_message_id(cuenta),
            )
            copiar_adjuntos(b, sugerido['adjuntos'])
            cambios = {k: v for k, v in d.items() if k in ('para', 'cc', 'cco', 'texto', 'html')}
            if cuerpo and not ('texto' in cambios or 'html' in cambios):
                cambios['html'] = cuerpo
            _aplicar(b, cambios, request.user)
        return Response(_borrador(b), status=status.HTTP_201_CREATED)


class BorradorView(APIView):
    @extend_schema(tags=[TAG], operation_id='correo_borrador', summary='Ver un borrador',
                   responses={200: BorradorSerializer, **ERRORES})
    def get(self, request, pk):
        return Response(_borrador(_exigir_borrador(request.user, pk)))

    @extend_schema(
        tags=[TAG], operation_id='correo_borrador_guardar', summary='Guardar cambios del borrador',
        description='Solo cambia los campos enviados. La cuenta no se cambia aquí. La firma se conserva.',
        request=BorradorEntradaSerializer, responses={200: BorradorSerializer, 400: OpenApiResponse(), **ERRORES},
    )
    def patch(self, request, pk):
        b = _exigir_borrador(request.user, pk)
        entrada = BorradorEntradaSerializer(data=request.data, partial=True)
        entrada.is_valid(raise_exception=True)
        _aplicar(b, entrada.validated_data, request.user)
        return Response(_borrador(b))

    @extend_schema(tags=[TAG], operation_id='correo_borrador_descartar', summary='Descartar el borrador',
                   responses={204: OpenApiResponse(description='Descartado.'), **ERRORES})
    def delete(self, request, pk):
        _exigir_borrador(request.user, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdjuntosBorradorView(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(
        tags=[TAG], operation_id='correo_borrador_adjuntar', summary='Adjuntar un archivo o una foto',
        description='multipart/form-data con el campo `archivo`. Hasta 25 MB en total por correo.',
        request={'multipart/form-data': inline_serializer('SubirAdjunto', {'archivo': serializers.FileField()})},
        responses={201: BorradorSerializer, 400: OpenApiResponse(ErrorSerializer, description='Sin archivo o supera 25 MB.'),
                   **ERRORES},
    )
    def post(self, request, pk):
        b = _exigir_borrador(request.user, pk)
        archivo = request.FILES.get('archivo')
        if archivo is None:
            return Response({'detail': 'No llegó ningún archivo.'}, status=status.HTTP_400_BAD_REQUEST)
        total = sum(a.tamano for a in b.adjuntos.all())
        if total + archivo.size > MAX_BYTES:
            return Response({'detail': 'Supera el límite de 25 MB por correo.'}, status=status.HTTP_400_BAD_REQUEST)
        agregar_adjunto(b, archivo.name, archivo.content_type, archivo.read())
        return Response(_borrador(b), status=status.HTTP_201_CREATED)


class AdjuntoBorradorView(APIView):
    @extend_schema(tags=[TAG], operation_id='correo_borrador_quitar_adjunto', summary='Quitar un adjunto del borrador',
                   responses={200: BorradorSerializer, **ERRORES})
    def delete(self, request, pk, adjunto_id):
        b = _exigir_borrador(request.user, pk)
        if not b.adjuntos.filter(pk=adjunto_id).delete()[0]:
            raise Http404('Adjunto no disponible.')
        actualizar_tiene_adjuntos(b)
        return Response(_borrador(b))


class EnviarBorradorView(APIView):
    throttle_classes = [ResponderThrottle]

    @extend_schema(
        tags=[TAG], operation_id='correo_borrador_enviar', summary='Enviar el borrador',
        description='Pasa a la Bandeja de salida y la cola de Celery lo envía, igual que en la web.',
        request=None,
        responses={202: inline_serializer('BorradorEnCola', {
            'id': serializers.IntegerField(), 'hilo_id': serializers.IntegerField(), 'estado_envio': serializers.CharField(),
            'deshacer_segundos': serializers.IntegerField()}),
            400: OpenApiResponse(description='Sin destinatarios o adjuntos de más de 25 MB.'), **ERRORES},
    )
    def post(self, request, pk):
        b = _exigir_borrador(request.user, pk)
        if not (b.para or b.cc or b.cco):
            return Response({'para': ['Agrega al menos un destinatario.']}, status=status.HTTP_400_BAD_REQUEST)
        if sum(a.tamano for a in b.adjuntos.all()) > MAX_BYTES:
            return Response({'adjuntos': ['Los adjuntos superan los 25 MB.']}, status=status.HTTP_400_BAD_REQUEST)
        encolar_envio(b, request.user, cita_html(b, original_de(b)))
        return Response({'id': b.pk, 'hilo_id': b.hilo_id, 'estado_envio': Mensaje.EN_COLA,
                         'deshacer_segundos': segundos_para_deshacer()},
                        status=status.HTTP_202_ACCEPTED)


class DeshacerEnvioView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_deshacer_envio', summary='Deshacer el envío',
        description='Mientras el mensaje espera en la Bandeja de salida (`deshacer_segundos` de la respuesta de '
                    'enviar o responder), quien lo envió lo devuelve a Borradores con lo escrito y los adjuntos, '
                    'igual que «Deshacer» en la web (HU-LIMS-62). Devuelve el borrador para reabrirlo.',
        request=None,
        responses={200: BorradorSerializer,
                   409: OpenApiResponse(ErrorSerializer, description='Ya se envió o se está enviando.'), **ERRORES},
    )
    def post(self, request, pk):
        m = exigir_mensaje(request.user, pk, GESTIONA)
        try:
            b = deshacer_envio(m, request.user)
        except NoSePuedeDeshacer as e:
            return Response({'detail': str(e)}, status=status.HTTP_409_CONFLICT)
        return Response(_borrador(b))


class ContactosView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_contactos', summary='Sugerir destinatarios',
        description='Los mismos que la web: contactos recientes de mis cuentas, cuentas y equipo VICAF y, con '
                    'clientes.ver, el contacto de los clientes del LIMS. Sin `q`: los recientes.',
        parameters=[OpenApiParameter('q', str, description='Texto escrito (nombre, correo o empresa).')],
        responses={200: inline_serializer('Contacto', {
            'correo': serializers.EmailField(), 'nombre': serializers.CharField(),
            'detalle': serializers.CharField(), 'tipo': serializers.CharField()}, many=True), 401: ERRORES[401]},
    )
    def get(self, request):
        return Response(sugerir(request.user, request.query_params.get('q', '')[:100]))


class BuscarView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='correo_buscar', summary='Buscar correos (HU-APP-08)',
        description=f'La misma búsqueda que la web, solo en mis cuentas; sin borradores; Papelera y No deseado solo '
                    f'con `carpeta`. Sin ningún filtro devuelve la lista vacía. Hasta {MAXIMO_BUSQUEDA} resultados, '
                    f'de {POR_PAGINA} en {POR_PAGINA}.',
        parameters=[
            OpenApiParameter('q', str, description='Palabras (asunto, texto, remitente, nombre de adjunto).'),
            OpenApiParameter('cuenta', str, description='Slug de la cuenta.'),
            OpenApiParameter('carpeta', str, description='Tipo de carpeta: entrada, enviados, papelera…'),
            OpenApiParameter('de', str), OpenApiParameter('para', str),
            OpenApiParameter('desde', str, description='AAAA-MM-DD'), OpenApiParameter('hasta', str, description='AAAA-MM-DD'),
            OpenApiParameter('adjunto', str, description='1 = solo con adjuntos.'),
            OpenApiParameter('p', int, description='Página (desde 1).'),
        ],
        responses={200: inline_serializer('ResultadosBusqueda', {
            'total': serializers.IntegerField(), 'pagina': serializers.IntegerField(),
            'hay_mas': serializers.BooleanField(),
            'resultados': inline_serializer('ResultadoBusqueda', {
                'mensaje_id': serializers.IntegerField(), 'hilo_id': serializers.IntegerField(),
                'cuenta': serializers.SlugField(), 'carpeta': serializers.CharField(),
                'de': PersonaSerializer(), 'asunto': serializers.CharField(), 'extracto': serializers.CharField(),
                'fecha': serializers.DateTimeField(), 'leido': serializers.BooleanField(),
                'adjuntos': serializers.BooleanField()}, many=True),
        }), **ERRORES},
    )
    def get(self, request):
        consulta, _ = buscar_mensajes(request.user, request.query_params)
        todos = list(consulta[:MAXIMO_BUSQUEDA])
        try:
            pagina = max(int(request.query_params.get('p', 1)), 1)
        except ValueError:
            pagina = 1
        parte = todos[(pagina - 1) * POR_PAGINA: pagina * POR_PAGINA]
        return Response({
            'total': len(todos), 'pagina': pagina, 'hay_mas': pagina * POR_PAGINA < len(todos),
            'resultados': [{
                'mensaje_id': m.pk, 'hilo_id': m.hilo_id, 'cuenta': m.cuenta.slug, 'carpeta': m.carpeta.tipo,
                'de': {'nombre': m.de_nombre, 'correo': m.de}, 'asunto': m.asunto, 'extracto': m.vista_previa,
                'fecha': m.fecha, 'leido': m.leido, 'adjuntos': m.tiene_adjuntos,
            } for m in parte],
        })
