"""Muestras (recepciones) en la app móvil (HU-APP-15 a 19, VCF-APP_HU_CU_muestras).

[Decisión Gerente 2026-12-09] Ver y registrar recepciones desde el celular con las reglas
de la web: el guardado sale de `proyectos/recepciones.py` (también lo usa
`gestionar_recepcion_muestra`) y los permisos son los mismos `muestras.ver/crear/editar`.
Lista blanca de campos: sin RUC, montos, vouchers ni código confidencial.
"""
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from proyectos.models import (
    DetalleSolicitudEnsayo, MuestraDetalle, Proyecto, RecepcionMuestra, TipoMuestra, UnidadMedida,
)
from proyectos.recepciones import (
    ESTADOS_MUESTRA, ExcedeMuestras, controlar_tope, SEGUNDOS_PDF, TipoMuestraInvalido, agregar_muestras, crear_recepcion, crear_tipo_muestra,
    enlace_whatsapp, estado_de_muestra, estado_de_recepcion, proyectos_para_recepcion, siguiente_numero_codigo,
    token_pdf,
)
from trabajadores.permissions import trabajador_tiene_permiso

from .serializers import ErrorSerializer

TAG = 'LIMS · Muestras'
POR_PAGINA = 20
MAX_POR_PAGINA = 50
MAX_MUESTRAS = 100
CLAVE_SEGUNDOS = 24 * 3600
FILTROS = ('hoy', 'semana', 'sin_solicitud')
ERROR_400 = OpenApiResponse(ErrorSerializer, description='Pedido no válido; el mensaje se muestra tal cual.')


def _exigir(user, codigo, texto):
    if not trabajador_tiene_permiso(user, codigo):
        raise PermissionDenied(texto)


def _estados_por_muestra(muestra_ids):
    """{muestra_id: [estado de cada solicitud donde está]} en una consulta."""
    estados = {}
    filas = DetalleSolicitudEnsayo.objects.filter(muestra_id__in=muestra_ids).values_list('muestra_id', 'solicitud__estado')
    for muestra_id, estado in filas:
        estados.setdefault(muestra_id, []).append(estado)
    return estados


def _proyecto_de(cotizacion_ids):
    """{cotizacion_id: proyecto} (la recepción cuelga de la cotización del proyecto).

    Con el orden por defecto de Proyecto, como `Proyecto.objects.filter(cotizacion=...).first()` en la web.
    """
    proyectos = {}
    for p in Proyecto.objects.filter(cotizacion_id__in=cotizacion_ids).only('id', 'codigo_proyecto', 'nombre_proyecto',
                                                                              'cotizacion_id', 'fecha_inicio'):
        proyectos.setdefault(p.cotizacion_id, p)
    return proyectos


def _proyecto(p):
    return {'id': p.pk, 'codigo': p.codigo_proyecto, 'nombre': p.nombre_proyecto} if p else None


def _cabecera(r, proyecto):
    return {
        'id': r.pk,
        'numero': f'{r.pk:05d}',
        'fecha_recepcion': r.fecha_recepcion,
        'cliente': r.cotizacion.cliente.razon_social if r.cotizacion.cliente_id else '',
        'cotizacion': r.cotizacion.numero_oferta,
        'proyecto': _proyecto(proyecto),
        'procedencia': r.procedencia,
        'responsable_cliente': r.responsable_cliente,
    }


def _consulta_recepciones():
    return RecepcionMuestra.objects.select_related('cotizacion__cliente').only(
        'id', 'fecha_recepcion', 'procedencia', 'responsable_cliente', 'cotizacion__id',
        'cotizacion__numero_oferta', 'cotizacion__cliente__id', 'cotizacion__cliente__razon_social',
    )


def _datos_recepcion(r, user):
    """Detalle con sus muestras (HU-APP-16)."""
    proyecto = _proyecto_de([r.cotizacion_id]).get(r.cotizacion_id)
    muestras = list(r.muestras.select_related('tipo_muestra', 'unidad_medida').order_by('nro_item', 'id'))
    estados = _estados_por_muestra([m.pk for m in muestras])
    filas = []
    for m in muestras:
        estado = estado_de_muestra(estados.get(m.pk, []))
        filas.append({
            'id': m.pk, 'item': m.nro_item, 'codigo_laboratorio': m.codigo_laboratorio,
            'tipo': {'id': m.tipo_muestra_id, 'nombre': m.tipo_muestra.nombre, 'sigla': m.tipo_muestra.sigla},
            'cantidad': m.cantidad,
            'unidad': {'id': m.unidad_medida_id, 'codigo': m.unidad_medida.codigo} if m.unidad_medida_id else None,
            'masa': str(m.masa_aprox), 'descripcion': m.descripcion, 'observaciones': m.observaciones or '',
            'estado': estado, 'estado_visible': ESTADOS_MUESTRA[estado],
        })
    resumen = estado_de_recepcion({f['estado'] for f in filas})
    responsable = r.responsable_recepcion
    return {
        **_cabecera(r, proyecto),
        'telefono': r.telefono,
        'fecha_muestreo': r.fecha_muestreo,
        'responsable_recepcion': (responsable.get_full_name() or responsable.get_username()) if responsable else '',
        'estado': resumen, 'estado_visible': ESTADOS_MUESTRA[resumen],
        'muestras': filas,
        'puede_editar': trabajador_tiene_permiso(user, 'muestras.editar'),
    }


class FilaMuestraSerializer(serializers.Serializer):
    tipo_muestra_id = serializers.PrimaryKeyRelatedField(queryset=TipoMuestra.objects.all())
    cantidad = serializers.IntegerField(min_value=1, max_value=10000)
    unidad_medida_id = serializers.PrimaryKeyRelatedField(queryset=UnidadMedida.objects.filter(activo=True),
                                                          required=False, allow_null=True)
    masa = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0'))
    descripcion = serializers.CharField(max_length=255, allow_blank=True, required=False, default='')
    observaciones = serializers.CharField(max_length=2000, allow_blank=True, required=False, default='')


class MuestrasSerializer(serializers.Serializer):
    muestras = FilaMuestraSerializer(many=True, allow_empty=False, max_length=MAX_MUESTRAS,
                                     error_messages={'empty': 'Agrega al menos una muestra.'})
    clave = serializers.CharField(max_length=64, required=False, allow_blank=True,
                                  help_text='Identificador que genera la app (UUID). Si reintenta con la misma clave, '
                                            'no se registra dos veces.')
    motivo_exceso = serializers.CharField(max_length=500, required=False, allow_blank=True, default='',
                                          help_text='Motivo para pasar de las muestras previstas en la cotización '
                                                    '(solo con el permiso muestras.exceder).')


class NuevaRecepcionSerializer(MuestrasSerializer):
    proyecto_id = serializers.IntegerField()
    # Como en el formulario de escritorio: procedencia y responsable de entrega son obligatorios (mínimo 2 letras).
    responsable_cliente = serializers.CharField(max_length=255, min_length=2, error_messages={
        'blank': 'Escribe quién entrega las muestras.', 'required': 'Escribe quién entrega las muestras.',
        'min_length': 'Responsable de entrega debe tener al menos 2 caracteres.'})
    telefono = serializers.CharField(max_length=20, allow_blank=True, required=False, default='')
    procedencia = serializers.CharField(max_length=255, min_length=2, error_messages={
        'blank': 'Escribe la procedencia o la obra.', 'required': 'Escribe la procedencia o la obra.',
        'min_length': 'Procedencia debe tener al menos 2 caracteres.'})
    fecha_recepcion = serializers.DateTimeField(required=False, allow_null=True)
    fecha_muestreo = serializers.DateField(required=False, allow_null=True)


def _filas(validadas):
    return [{
        'tipo_muestra_id': f['tipo_muestra_id'].pk, 'cantidad': f['cantidad'],
        'unidad_medida_id': f['unidad_medida_id'].pk if f.get('unidad_medida_id') else None,
        'masa': f['masa'], 'descripcion': f.get('descripcion', ''), 'observaciones': f.get('observaciones', ''),
    } for f in validadas]


def _excede(e):
    """409: se pasa del número de muestras previsto. `codigo` dice si quien registra puede autorizarlo."""
    return Response({
        'detail': str(e), 'codigo': 'excede_autorizable' if e.puede_autorizar else 'excede_bloqueado',
        'previstas': e.previstas, 'registradas': e.registradas, 'nuevas': e.nuevas,
    }, status=status.HTTP_409_CONFLICT)


def _con_clave(request, nombre, clave, hacer):
    """Evita registrar dos veces si la app reintenta (sin señal o doble toque)."""
    llave = f'api:muestras:{nombre}:{request.user.pk}:{clave}' if clave else None
    if llave and (previo := cache.get(llave)):
        return previo
    resultado = hacer()
    if llave:
        cache.set(llave, resultado, CLAVE_SEGUNDOS)
    return resultado


class RecepcionesView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='lims_recepciones', summary='Recepciones de muestras (HU-APP-15)',
        description=(f'De la más reciente a la más antigua, de {POR_PAGINA} en {POR_PAGINA} (hasta {MAX_POR_PAGINA}). '
                     '`q` busca en cliente, procedencia, quien entregó, N° de recepción y código de laboratorio. '
                     '`filtro`: hoy, semana (desde el lunes) o sin_solicitud (alguna muestra sin ensayo asignado).'),
        parameters=[OpenApiParameter('q', str), OpenApiParameter('filtro', str, enum=list(FILTROS)),
                    OpenApiParameter('proyecto_id', int), OpenApiParameter('pagina', int), OpenApiParameter('por_pagina', int)],
        responses={200: inline_serializer('PaginaRecepciones', {
            'pagina': serializers.IntegerField(), 'paginas': serializers.IntegerField(),
            'total': serializers.IntegerField(), 'hay_mas': serializers.BooleanField(),
            'puede_crear': serializers.BooleanField(), 'resultados': serializers.ListField(child=serializers.DictField()),
        })},
    )
    def get(self, request):
        _exigir(request.user, 'muestras.ver', 'No tienes permiso para ver recepciones de muestras.')
        consulta = _consulta_recepciones().annotate(n_muestras=Count('muestras')).order_by('-fecha_recepcion', '-id')
        q = (request.query_params.get('q') or '').strip()
        if q:
            filtro_q = (Q(cotizacion__cliente__razon_social__icontains=q) | Q(procedencia__icontains=q)
                        | Q(responsable_cliente__icontains=q) | Q(cotizacion__numero_oferta__icontains=q)
                        | Q(muestras__codigo_laboratorio__icontains=q))
            if q.lstrip('#').isdigit():
                filtro_q |= Q(pk=int(q.lstrip('#')))
            consulta = consulta.filter(pk__in=RecepcionMuestra.objects.filter(filtro_q).values('pk'))
        proyecto_id = (request.query_params.get('proyecto_id') or '').strip()
        if proyecto_id.isdigit():
            # Las recepciones del proyecto = las de su cotización (como `?proyecto=` en la web).
            consulta = consulta.filter(cotizacion__in=Proyecto.objects.filter(pk=int(proyecto_id)).values('cotizacion_id'))
        filtro = request.query_params.get('filtro')
        hoy = timezone.localdate()
        if filtro == 'hoy':
            consulta = consulta.filter(fecha_recepcion__date=hoy)
        elif filtro == 'semana':
            consulta = consulta.filter(fecha_recepcion__date__gte=hoy - timedelta(days=hoy.weekday()))
        elif filtro == 'sin_solicitud':
            sin_linea = MuestraDetalle.objects.filter(recepcion=OuterRef('pk')).exclude(
                Exists(DetalleSolicitudEnsayo.objects.filter(muestra=OuterRef('pk'))))
            consulta = consulta.filter(Exists(sin_linea))
        try:
            por_pagina = min(max(int(request.query_params.get('por_pagina', POR_PAGINA)), 1), MAX_POR_PAGINA)
        except ValueError:
            por_pagina = POR_PAGINA
        pagina = Paginator(consulta, por_pagina).get_page(request.query_params.get('pagina'))
        recepciones = list(pagina.object_list)
        proyectos = _proyecto_de({r.cotizacion_id for r in recepciones})
        muestras = MuestraDetalle.objects.filter(recepcion__in=recepciones).values_list('id', 'recepcion_id')
        estados = _estados_por_muestra([m for m, _ in muestras])
        por_recepcion = {}
        for muestra_id, recepcion_id in muestras:
            por_recepcion.setdefault(recepcion_id, set()).add(estado_de_muestra(estados.get(muestra_id, [])))
        resultados = []
        for r in recepciones:
            estado = estado_de_recepcion(por_recepcion.get(r.pk, set()))
            resultados.append({**_cabecera(r, proyectos.get(r.cotizacion_id)), 'muestras': r.n_muestras,
                               'estado': estado, 'estado_visible': ESTADOS_MUESTRA[estado]})
        return Response({
            'pagina': pagina.number, 'paginas': pagina.paginator.num_pages, 'por_pagina': por_pagina,
            'total': pagina.paginator.count, 'hay_mas': pagina.has_next(),
            'puede_crear': trabajador_tiene_permiso(request.user, 'muestras.crear'), 'resultados': resultados,
        })

    @extend_schema(
        tags=[TAG], operation_id='lims_recepcion_crear', summary='Registrar una recepción con sus muestras (HU-APP-17)',
        description='Las mismas reglas que la web: procedencia y quien entrega en mayúsculas, código de laboratorio '
                    'generado al guardar, todo en una transacción. Sin `fecha_recepcion`, ahora.',
        request=NuevaRecepcionSerializer, responses={201: OpenApiResponse(description='La recepción creada (como el detalle).'),
                                                     400: ERROR_400},
    )
    def post(self, request):
        _exigir(request.user, 'muestras.crear', 'No tienes permiso para registrar recepciones de muestras.')
        entrada = NuevaRecepcionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        proyecto = proyectos_para_recepcion().filter(pk=d['proyecto_id']).first()
        if proyecto is None:
            return Response({'proyecto_id': ['Elige un proyecto abierto con cotización.']}, status=status.HTTP_400_BAD_REQUEST)

        def hacer():
            with transaction.atomic():
                controlar_tope(proyecto, len(d['muestras']), request.user, motivo=d.get('motivo_exceso', ''),
                               exigir_motivo=True)
                recepcion = crear_recepcion(
                    proyecto, request.user, procedencia=d.get('procedencia', ''),
                    responsable_cliente=d['responsable_cliente'], telefono=d.get('telefono', ''),
                    fecha_recepcion=d.get('fecha_recepcion'), fecha_muestreo=d.get('fecha_muestreo'),
                )
                agregar_muestras(recepcion, _filas(d['muestras']))
            return recepcion.pk

        try:
            pk = _con_clave(request, 'crear', d.get('clave'), hacer)
        except ExcedeMuestras as e:
            return _excede(e)
        recepcion = get_object_or_404(RecepcionMuestra.objects.select_related('cotizacion__cliente', 'responsable_recepcion'), pk=pk)
        return Response(_datos_recepcion(recepcion, request.user), status=status.HTTP_201_CREATED)


class RecepcionView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_recepcion', summary='Detalle de una recepción (HU-APP-16)',
                   responses={200: OpenApiResponse(description='Cabecera, muestras con código y estado de su ensayo.')})
    def get(self, request, pk):
        _exigir(request.user, 'muestras.ver', 'No tienes permiso para ver recepciones de muestras.')
        recepcion = get_object_or_404(RecepcionMuestra.objects.select_related('cotizacion__cliente', 'responsable_recepcion'), pk=pk)
        return Response(_datos_recepcion(recepcion, request.user))


class AgregarMuestrasView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_recepcion_muestras', summary='Agregar muestras a una recepción (HU-APP-18)',
                   request=MuestrasSerializer, responses={201: OpenApiResponse(description='La recepción actualizada.'),
                                                          400: ERROR_400})
    def post(self, request, pk):
        _exigir(request.user, 'muestras.editar', 'No tienes permiso para editar recepciones de muestras.')
        recepcion = get_object_or_404(RecepcionMuestra.objects.select_related('cotizacion__cliente', 'responsable_recepcion'), pk=pk)
        entrada = MuestrasSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data

        proyecto = Proyecto.objects.filter(cotizacion_id=recepcion.cotizacion_id).first()

        def hacer():
            with transaction.atomic():
                RecepcionMuestra.objects.select_for_update().filter(pk=recepcion.pk).first()
                controlar_tope(proyecto, len(d['muestras']), request.user, motivo=d.get('motivo_exceso', ''),
                               exigir_motivo=True)
                agregar_muestras(recepcion, _filas(d['muestras']))
            return recepcion.pk

        try:
            _con_clave(request, f'agregar:{recepcion.pk}', d.get('clave'), hacer)
        except ExcedeMuestras as e:
            return _excede(e)
        return Response(_datos_recepcion(recepcion, request.user), status=status.HTTP_201_CREATED)


class ProyectosRecepcionView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_proyectos_recepcion', summary='Proyectos para una recepción nueva',
                   description='Abiertos y con cotización, más recientes primero (hasta 50). `q` busca en código, nombre, '
                               'cliente y N° de oferta.',
                   parameters=[OpenApiParameter('q', str)],
                   responses={200: inline_serializer('ProyectoRecepcion', {
                       'id': serializers.IntegerField(), 'codigo': serializers.CharField(), 'nombre': serializers.CharField(),
                       'cliente': serializers.CharField(), 'cotizacion': serializers.CharField(),
                       'creado_en': serializers.DateTimeField(), 'muestras': serializers.IntegerField(),
                       'recepciones': serializers.IntegerField()}, many=True)})
    def get(self, request):
        _exigir(request.user, 'muestras.crear', 'No tienes permiso para registrar recepciones de muestras.')
        filas = proyectos_para_recepcion(request.query_params.get('q', '')).order_by('-creado_en')[:50]
        return Response([{
            'id': p.pk, 'codigo': p.codigo_proyecto, 'nombre': p.nombre_proyecto,
            'cliente': p.cliente.razon_social if p.cliente_id else '', 'cotizacion': p.cotizacion.numero_oferta,
            'creado_en': p.creado_en, 'muestras': p.total_muestras, 'recepciones': p.total_recepciones,
        } for p in filas])


def _tipo(t, anio):
    return {
        'id': t.pk, 'nombre': t.nombre, 'sigla': t.sigla,
        # El ID de laboratorio que tendrá la próxima muestra (V-M-AAAA-SIGLA-NNNN); no reserva el número.
        'prefijo': f'V-M-{anio}-{t.sigla.upper()}-', 'siguiente': siguiente_numero_codigo(anio, t.sigla),
    }


class CatalogosMuestrasView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_catalogos_muestras', summary='Tipos de muestra y unidades',
                   description='Cada tipo trae `prefijo` y `siguiente` para mostrar el ID de laboratorio antes de guardar.',
                   responses={200: inline_serializer('CatalogosMuestras', {
                       'tipos': serializers.ListField(child=serializers.DictField()),
                       'unidades': serializers.ListField(child=serializers.DictField())})})
    def get(self, request):
        _exigir(request.user, 'muestras.ver', 'No tienes permiso para ver recepciones de muestras.')
        anio = timezone.localdate().year
        return Response({
            'tipos': [_tipo(t, anio) for t in TipoMuestra.objects.order_by('nombre')],
            'unidades': [{'id': u.pk, 'codigo': u.codigo, 'nombre': u.nombre}
                         for u in UnidadMedida.objects.filter(activo=True).order_by('codigo')],
        })


class NuevoTipoSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=100)
    sigla = serializers.CharField(max_length=5)


class TiposMuestraView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_tipo_muestra_crear', summary='Nuevo tipo de muestra',
                   description='El botón «Nuevo tipo» de la web: nombre y sigla (1 a 5 letras). Si la sigla ya existe con el '
                               'mismo nombre, devuelve ese tipo.',
                   request=NuevoTipoSerializer, responses={201: inline_serializer('TipoMuestraNuevo', {
                       'id': serializers.IntegerField(), 'nombre': serializers.CharField(), 'sigla': serializers.CharField(),
                       'prefijo': serializers.CharField(), 'siguiente': serializers.IntegerField()}),
                       400: ERROR_400})
    def post(self, request):
        _exigir(request.user, 'muestras.crear', 'No tienes permiso para crear tipos de muestra.')
        entrada = NuevoTipoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            tipo, _ = crear_tipo_muestra(entrada.validated_data['nombre'], entrada.validated_data['sigla'])
        except TipoMuestraInvalido as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(_tipo(tipo, timezone.localdate().year), status=status.HTTP_201_CREATED)


class PdfRecepcionView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_recepcion_pdf', summary='Enlace al PDF de la recepción (HU-APP-16)',
                   description=f'Enlace firmado de {SEGUNDOS_PDF} s al mismo PDF de la web; se abre sin sesión.',
                   request=None, responses={200: inline_serializer('EnlacePdf', {
                       'url': serializers.URLField(), 'expira_en': serializers.IntegerField()})})
    def post(self, request, pk):
        _exigir(request.user, 'muestras.ver', 'No tienes permiso para ver recepciones de muestras.')
        recepcion = get_object_or_404(RecepcionMuestra, pk=pk)
        url = request.build_absolute_uri(reverse('proyectos:pdf_recepcion_firmado', args=[token_pdf(recepcion, request.user)]))
        return Response({'url': url, 'expira_en': SEGUNDOS_PDF})


class WhatsappRecepcionView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_recepcion_whatsapp', summary='Enlace de WhatsApp de la recepción',
                   description='El mismo texto, teléfono y validaciones que la web. `telefono` opcional (si no, el del cliente).',
                   request=inline_serializer('WhatsappRecepcion', {'telefono': serializers.CharField(required=False)}),
                   responses={200: inline_serializer('EnlaceWhatsapp', {'url': serializers.URLField()}), 400: ERROR_400})
    def post(self, request, pk):
        _exigir(request.user, 'muestras.ver', 'No tienes permiso para ver recepciones de muestras.')
        recepcion = get_object_or_404(RecepcionMuestra.objects.select_related('cotizacion__cliente'), pk=pk)
        pdf_url = request.build_absolute_uri(reverse('proyectos:generar_pdf_recepcion', args=[recepcion.pk]))
        url, error = enlace_whatsapp(recepcion, str(request.data.get('telefono') or ''), pdf_url)
        if error:
            return Response({'detail': error}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'url': url})
