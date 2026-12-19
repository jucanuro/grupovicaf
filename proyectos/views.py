from urllib.parse import urlencode
from django.views.generic import ListView

from core.lista_utils import HeaderSearchMixin
from django.contrib.auth.mixins import LoginRequiredMixin
from datetime import datetime
import json
import io
import base64
import logging
import re
from urllib.parse import quote
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Q, Exists, OuterRef, Count, Max, F, Case, When, Value, IntegerField
from django.http import JsonResponse, HttpResponse, HttpResponseForbidden, Http404, FileResponse
from django.template.loader import render_to_string, get_template
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.contrib.staticfiles import finders
from django.core.paginator import Paginator
from django.contrib import messages
from django.utils import timezone
from django.views.decorators.http import require_POST

from trabajadores.permissions import permiso_requerido, trabajador_tiene_permiso, ve_todos_los_ensayos
from .solicitudes import (
    ETAPAS_SOLICITUD, ORDEN_ETAPAS_LISTA, estado_asignacion, etapa_solicitud, guardar_solicitud, resumen_solicitud,
    puede_ver_solicitud,
)
from .recepciones import (
    TipoMuestraInvalido, crear_tipo_muestra, enlace_whatsapp, guardar_desde_web, proyectos_para_recepcion,
    siguiente_numero_codigo,
)
from .tasks import procesar_informe_final
from .avance import (
    calcular_avance, con_movimiento, contar_pestanas, filtrar_por_proyecto, filtro_fechas_panel, pestana_de,
    pestana_del_proyecto, proyecto_de_filtro,
)

from .models import (
    Proyecto,
    TipoMuestra,
    RecepcionMuestra,
    MuestraDetalle,
    UnidadMedida,
    SolicitudEnsayo,
    DetalleSolicitudEnsayo,
    unidades_por_asignar,
    IncidenciaSolicitud,
    InformeFinal,
    ResultadoEnsayo,
)

from servicios.models import (
    Servicio,
    CotizacionDetalle,
    CategoriaServicio,
    Subcategoria,
    CotizacionGrupo,
    Cotizacion,
)

from trabajadores.models import TrabajadorProfile
from core.models import siguiente_correlativo
from weasyprint import HTML


logger = logging.getLogger(__name__)


def get_date_or_none(date_string):
    return date_string if date_string and date_string.strip() else None


@login_required
@permiso_requerido('proyectos.ver')
def lista_proyectos_pendientes(request):
    """Panel de proyectos (HU-LIMS-19) con pestañas por etapa y filtro por fecha (HU-LIMS-25)."""
    proyectos_qs = Proyecto.objects.select_related('cliente', 'cotizacion').filter(
        ~Q(estado__in=['FINALIZADO', 'CANCELADO'])
    )

    search_query = request.GET.get('q') or request.GET.get('search', '')

    if search_query:
        proyectos_qs = proyectos_qs.filter(
            Q(nombre_proyecto__icontains=search_query) |
            Q(codigo_proyecto__icontains=search_query) |
            Q(cliente__razon_social__icontains=search_query)
        )

    filtro_fechas = filtro_fechas_panel(request.GET)
    proyectos_qs = con_movimiento(proyectos_qs, filtro_fechas['desde'], filtro_fechas['hasta'])

    # El avance de todos los proyectos abiertos se calcula con un número fijo de
    # consultas; así cada pestaña cuenta bien antes de paginar.
    proyectos = calcular_avance(proyectos_qs.order_by('-creado_en'), request.user)
    pestana = pestana_de(request.GET.get('tab'))
    pestanas = contar_pestanas(proyectos, pestana)
    if pestana != 'todos':
        proyectos = [p for p in proyectos if pestana_del_proyecto(p) == pestana]

    paginator = Paginator(proyectos, 12)
    proyectos_paginados = paginator.get_page(request.GET.get('page'))

    parametros = {k: v for k, v in (('q', search_query), ('desde', request.GET.get('desde', '')),
                                    ('hasta', request.GET.get('hasta', '')), ('periodo', filtro_fechas['periodo']))
                  if v}
    for p in pestanas:
        p['url'] = '?' + urlencode({**parametros, 'tab': p['clave']})
    paginacion = urlencode({**parametros, 'tab': pestana})

    context = {
        'proyectos_pendientes': proyectos_paginados,
        'search_query': search_query,
        'query': search_query,
        'pestanas': pestanas,
        'pestana': pestana,
        'filtro_fechas': filtro_fechas,
        'paginacion': paginacion,
        'titulo_lista': 'Panel de Control de Proyectos',
        'header_search': {'id': 'buscar-proyectos', 'placeholder': 'Buscar proyecto por código, nombre o cliente...'},
    }

    return render(request, 'proyectos/lista_proyectos_pendientes.html', context)


@require_POST
@login_required
@permiso_requerido('muestras.crear')
def crear_tipo_muestra_ajax(request):
    try:
        tipo, created = crear_tipo_muestra(request.POST.get('nombre', ''), request.POST.get('sigla', ''))
    except TipoMuestraInvalido as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    except Exception as e:
        logger.error(f"Error al crear tipo de muestra por usuario {request.user.username}: {str(e)}")
        return JsonResponse({'status': 'error', 'message': 'Error interno del servidor.'}, status=500)
    if created:
        logger.info(f"Tipo de muestra creado: {tipo.nombre} ({tipo.sigla}) por usuario {request.user.username}")
    return JsonResponse({
        'status': 'success',
        'id': tipo.pk,
        'nombre': tipo.nombre,
        'sigla': tipo.sigla,
        'nuevo': created,
        'siguiente': siguiente_numero_codigo(timezone.now().year, tipo.sigla),
    })


_ORDEN_ELEGIR_PROYECTO = {
    'recientes': ('-creado_en', 'Más recientes'),
    'antiguos': ('creado_en', 'Más antiguos'),
    'entrega': ('fecha_entrega_estimada', 'Entrega más próxima'),
    'cliente': ('cliente__razon_social', 'Cliente (A-Z)'),
    'sin_muestras': ('total_muestras', 'Con menos muestras'),
}


def _cubeta_fecha(fecha, hoy):
    """Grupo de fechas para ordenar la lista: Hoy, Ayer, Esta semana…"""
    dias = (hoy - fecha).days
    if dias <= 0:
        return 'Hoy'
    if dias == 1:
        return 'Ayer'
    if dias < 7:
        return 'Esta semana'
    if dias < 31:
        return 'Este mes'
    return 'Anteriores'


def _seleccionar_proyecto_recepcion(request):
    """Proyectos abiertos con cotización para iniciar una recepción.

    Pantalla completa: tabla ordenable (más recientes primero) agrupada por
    fecha de creación, con el avance de muestras ya recibidas por proyecto.
    """
    query = (request.GET.get('q') or '').strip()
    proyectos = proyectos_para_recepcion(query)
    orden = request.GET.get('orden')
    if orden not in _ORDEN_ELEGIR_PROYECTO:
        orden = 'recientes'
    campo = _ORDEN_ELEGIR_PROYECTO[orden][0]
    if orden == 'entrega':
        proyectos = proyectos.order_by(F('fecha_entrega_estimada').asc(nulls_last=True), '-creado_en')
    else:
        proyectos = proyectos.order_by(campo, '-creado_en')

    hoy = timezone.localdate()
    filas = list(proyectos[:200])
    grupos = []
    for p in filas:
        p.etiqueta_fecha = _cubeta_fecha(timezone.localtime(p.creado_en).date(), hoy)
        if p.fecha_entrega_estimada:
            p.dias_entrega = (p.fecha_entrega_estimada - hoy).days
    if orden in ('recientes', 'antiguos'):
        for p in filas:
            if grupos and grupos[-1]['titulo'] == p.etiqueta_fecha:
                grupos[-1]['proyectos'].append(p)
            else:
                grupos.append({'titulo': p.etiqueta_fecha, 'proyectos': [p]})
    elif filas:
        grupos = [{'titulo': '', 'proyectos': filas}]
    return render(request, 'proyectos/recepcion_elegir_proyecto.html', {
        'grupos': grupos,
        'total': len(filas),
        'query': query,
        'orden': orden,
        'ordenes': [(k, v[1]) for k, v in _ORDEN_ELEGIR_PROYECTO.items()],
    })


_siguiente_numero_codigo_lab = siguiente_numero_codigo  # compartido con la app (proyectos/recepciones.py)


@login_required
def gestionar_recepcion_muestra(request, proyecto_id=None, pk=None):
    if pk:
        if not trabajador_tiene_permiso(request.user, 'muestras.editar'):
            return HttpResponseForbidden("No tienes permiso para editar recepciones de muestras.")
    else:
        if not trabajador_tiene_permiso(request.user, 'muestras.crear'):
            return HttpResponseForbidden("No tienes permiso para registrar recepciones de muestras.")

    if pk and not proyecto_id:
        recepcion_temp = get_object_or_404(RecepcionMuestra, pk=pk)
        proyecto_obj = Proyecto.objects.filter(cotizacion=recepcion_temp.cotizacion).first()

        if not proyecto_obj:
            messages.error(request, 'No se encontró el proyecto asociado a esta recepción.')
            return redirect('proyectos:lista_proyectos_pendientes')

        proyecto_id = proyecto_obj.id

    if not proyecto_id:
        # «Nueva recepción» desde la lista: primero se elige el proyecto
        # (la recepción cuelga de su cotización).
        return _seleccionar_proyecto_recepcion(request)

    proyecto = get_object_or_404(
        Proyecto.objects.select_related('cotizacion__cliente'),
        pk=proyecto_id
    )

    recepcion = None
    is_editing = pk is not None

    if is_editing:
        recepcion = get_object_or_404(RecepcionMuestra, pk=pk, cotizacion=proyecto.cotizacion)

    if request.method == 'POST':
        try:
            # El guardado vive en proyectos/recepciones.py (compartido con la app).
            recepcion, muestras_a_crear = guardar_desde_web(proyecto, request.user, request.POST, recepcion)
            action_text = "agregadas" if is_editing else "registradas"
            messages.success(
                request,
                f"¡Éxito! {len(muestras_a_crear)} muestras {action_text} a la recepción #{recepcion.id}."
            )
            return redirect('proyectos:lista_muestras_recepcion', recepcion_id=recepcion.id)

        except Exception as e:
            logger.exception("Error al guardar la recepción de muestras")
            messages.error(request, f"Ocurrió un error al guardar: {str(e)}")

    tipos_qs = TipoMuestra.objects.all().order_by('nombre')

    anio_codigo = timezone.now().year
    tipos_muestra_json = json.dumps([
        {
            'id': t.id, 'nombre': t.nombre, 'prefijo': t.sigla,
            'codigo_prefijo': f'V-M-{anio_codigo}-{t.sigla.upper()}-',
            'siguiente': _siguiente_numero_codigo_lab(anio_codigo, t.sigla),
        } for t in tipos_qs
    ])

    unidades_qs = UnidadMedida.objects.filter(activo=True).order_by('codigo')

    unidades_medida_json = json.dumps([
        {'id': u.id, 'codigo': u.codigo, 'nombre': u.nombre} for u in unidades_qs
    ])

    muestras_existentes = []

    if recepcion:
        for muestra in recepcion.muestras.select_related('tipo_muestra', 'unidad_medida').all():
            muestras_existentes.append({
                'tipo_muestra_id': muestra.tipo_muestra.id,
                'tipo_muestra_nombre': muestra.tipo_muestra.nombre,
                'cantidad': str(muestra.cantidad),
                'unidad_medida_id': muestra.unidad_medida.id if muestra.unidad_medida else '',
                'masa': str(muestra.masa_aprox),
                'descripcion': muestra.descripcion,
                'observaciones': muestra.observaciones or '',
                'codigo_laboratorio': muestra.codigo_laboratorio or ''
            })

    context = {
        'proyecto': proyecto,
        'recepcion': recepcion,
        'fecha_hoy': timezone.now().strftime('%Y-%m-%d'),
        'hora_ahora': timezone.now().strftime('%H:%M'),
        'tipos_muestra_json': tipos_muestra_json,
        'unidades_medida_json': unidades_medida_json,
        'muestras_existentes_json': json.dumps(muestras_existentes),
        'is_editing': is_editing,
    }

    return render(request, 'proyectos/recepcion_form.html', context)


@login_required
@permiso_requerido('muestras.ver')
def lista_muestras_recepcion(request, recepcion_id):
    recepcion = get_object_or_404(
        RecepcionMuestra.objects.select_related('cotizacion__cliente', 'responsable_recepcion'),
        pk=recepcion_id
    )

    proyecto_obj = Proyecto.objects.filter(cotizacion=recepcion.cotizacion).first()
    muestras = MuestraDetalle.objects.filter(recepcion=recepcion).select_related('tipo_muestra')

    cliente = None
    telefono_whatsapp = ""

    if hasattr(recepcion, 'cotizacion') and recepcion.cotizacion:
        cliente = recepcion.cotizacion.cliente
    else:
        cliente = getattr(recepcion, 'cliente', None)

    if cliente:
        telefono_whatsapp = (
            getattr(cliente, 'telefono', '') or
            getattr(cliente, 'telefono_contacto', '') or
            getattr(cliente, 'celular_contacto', '') or
            ''
        )

    return render(request, 'proyectos/muestras_list.html', {
        'recepcion': recepcion,
        'muestras': muestras,
        'proyecto': proyecto_obj,
        'telefono_whatsapp': telefono_whatsapp,
    })


class RecepcionMuestraListView(HeaderSearchMixin, LoginRequiredMixin, ListView):
    model = RecepcionMuestra
    template_name = 'proyectos/lista_general_recepciones.html'
    context_object_name = 'recepciones'
    paginate_by = 20
    header_search = {'id': 'buscar-recepciones', 'placeholder': 'Buscar por cliente, procedencia o N°...'}

    def dispatch(self, request, *args, **kwargs):
        if not trabajador_tiene_permiso(request.user, 'muestras.ver'):
            return HttpResponseForbidden("No tienes permiso para ver recepciones de muestras.")
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        queryset = RecepcionMuestra.objects.select_related(
            'cotizacion__cliente',
            'responsable_recepcion'
        ).prefetch_related('muestras').order_by('-fecha_recepcion')

        query = self.request.GET.get('q')

        if query:
            queryset = queryset.filter(
                Q(cotizacion__cliente__razon_social__icontains=query) |
                Q(procedencia__icontains=query) |
                Q(responsable_cliente__icontains=query)
            )

        self.filtro_proyecto = proyecto_de_filtro(self.request)
        return filtrar_por_proyecto(queryset, self.filtro_proyecto)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['filtro_proyecto'] = self.filtro_proyecto
        context['puede_crear_recepcion'] = trabajador_tiene_permiso(self.request.user, 'muestras.crear')
        return context


def _pdf_recepcion(recepcion_id, user, base_url):
    recepcion = get_object_or_404(
        RecepcionMuestra.objects.select_related(
            'cotizacion__cliente',
            'responsable_recepcion'
        ).prefetch_related('muestras__tipo_muestra'),
        id=recepcion_id
    )

    proyecto = Proyecto.objects.filter(cotizacion=recepcion.cotizacion).first()

    context = {
        'recepcion': recepcion,
        'muestras': recepcion.muestras.all(),
        'proyecto': proyecto,
        'cliente': recepcion.cotizacion.cliente,
        'user': user,
    }

    html_string = render_to_string('proyectos/muestras_pdf.html', context)
    pdf_file = HTML(string=html_string, base_url=base_url).write_pdf()

    response = HttpResponse(pdf_file, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="Cargo_Recepcion_{recepcion.id}.pdf"'
    return response


@login_required
@permiso_requerido('muestras.ver')
def generar_pdf_recepcion(request, recepcion_id):
    return _pdf_recepcion(recepcion_id, request.user, request.build_absolute_uri('/'))


def pdf_recepcion_firmado(request, token):
    """PDF de la recepción para la app: enlace firmado de 300 s (api/muestras.py), sin sesión web."""
    from django.contrib.auth.models import User
    from .recepciones import leer_token_pdf
    datos = leer_token_pdf(token)
    if datos is None:
        raise Http404
    recepcion_id, user_id = datos
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None or not trabajador_tiene_permiso(user, 'muestras.ver'):
        raise Http404
    return _pdf_recepcion(recepcion_id, user, request.build_absolute_uri('/'))


def limpiar_numero_whatsapp(numero: str) -> str:
    if not numero:
        return ""
    return re.sub(r"\D", "", numero)


@login_required
@permiso_requerido('muestras.ver')
def generar_y_enviar_whatsapp(request, recepcion_id):
    try:
        recepcion = get_object_or_404(
            RecepcionMuestra.objects.select_related(
                'cotizacion__cliente',
                'responsable_recepcion'
            ),
            id=recepcion_id
        )

        if request.method != 'POST':
            return JsonResponse({'ok': False, 'message': 'Método no permitido.'}, status=405)

        telefono_manual = request.POST.get('telefono', '')
        if re.search(r'[<>]', telefono_manual):
            logger.warning(f"Intento de XSS en generar_y_enviar_whatsapp por usuario {request.user.username}")
        pdf_url = request.build_absolute_uri(f"/proyectos/recepcion/{recepcion.id}/pdf/")
        # Mismo texto y validaciones que la app (proyectos/recepciones.py).
        whatsapp_url, error = enlace_whatsapp(recepcion, telefono_manual, pdf_url)
        if error:
            return JsonResponse({'ok': False, 'message': error}, status=400)

        logger.info(f"WhatsApp generado para recepción {recepcion.id} por usuario {request.user.username}")

        return JsonResponse({
            'ok': True,
            'whatsapp_url': whatsapp_url
        })

    except Exception as e:
        logger.error(f"Error al generar WhatsApp para recepción {recepcion_id} por usuario {request.user.username}: {str(e)}")
        return JsonResponse({'ok': False, 'message': 'Error interno del servidor.'}, status=500)




@login_required
@permiso_requerido('ensayos.ver')
def api_buscar_servicios(request):
    """Catálogo de ensayos para «Añadir ensayo» en la solicitud (HU-LIMS-48): busca por nombre, código o norma."""
    q = (request.GET.get('q') or '').strip()
    filtro = Q()
    for palabra in q.split()[:5]:
        filtro &= (Q(nombre__icontains=palabra) | Q(codigo_facturacion__icontains=palabra)
                   | Q(norma__codigo__icontains=palabra) | Q(metodo__codigo__icontains=palabra))
    # Sin texto se trae el catálogo (por orden alfabético) para poder elegir sin escribir; con texto, solo lo que coincide.
    servicios = Servicio.objects.filter(filtro).select_related('norma', 'metodo').order_by('nombre')[:60]
    return JsonResponse({'resultados': [
        {'id': sv.pk, 'nombre': sv.nombre, 'codigo': sv.codigo_facturacion,
         'norma': sv.norma.codigo if sv.norma_id else '', 'metodo': sv.metodo.codigo if sv.metodo_id else '',
         'acreditado': bool(sv.esta_acreditado)}
        for sv in servicios
    ]})


@login_required
@permiso_requerido('ensayos.ver')
def api_obtener_detalles_cotizacion(request, cotizacion_id):
    try:
        try:
            cotizacion_id = int(cotizacion_id)

            if cotizacion_id <= 0:
                raise ValueError

        except (ValueError, TypeError):
            return JsonResponse({'error': 'ID de cotización inválido.'}, status=400)

        cotizacion = get_object_or_404(Cotizacion, pk=cotizacion_id)
        # La regla vive en proyectos/solicitudes.py (la app usa la misma).
        datos = estado_asignacion(cotizacion)
        datos.pop('solicitud')

        logger.info(
            f"Estado actual de cotización {cotizacion_id} consultado por usuario {request.user.username}"
        )

        return JsonResponse(datos)

    except Exception as e:
        logger.error(
            f"Error al obtener detalles de cotización {cotizacion_id} por usuario {request.user.username}: {str(e)}"
        )
        return JsonResponse({'error': 'Error interno del servidor.'}, status=500)


@transaction.atomic
@login_required
def gestionar_solicitud_ensayo(request, pk=None):
    if pk:
        if not trabajador_tiene_permiso(request.user, 'ensayos.editar'):
            return HttpResponseForbidden("No tienes permiso para editar solicitudes de ensayo.")
    else:
        if not trabajador_tiene_permiso(request.user, 'ensayos.crear'):
            return HttpResponseForbidden("No tienes permiso para crear solicitudes de ensayo.")

    solicitud = get_object_or_404(SolicitudEnsayo, pk=pk) if pk else None

    if request.method == 'POST':
        try:
            # El guardado vive en proyectos/solicitudes.py (compartido con la app).
            solicitud, bloqueadas, omitidas = guardar_solicitud(request.user, request.POST, solicitud)

            if bloqueadas:
                messages.warning(
                    request,
                    f"{bloqueadas} línea(s) ya tienen resultado y no se modificaron."
                )
            if omitidas:
                messages.warning(
                    request,
                    f"Se guardó el avance. {omitidas} fila(s) incompletas no se registraron."
                )
            else:
                messages.success(request, f"Solicitud {solicitud.codigo_solicitud} guardada con éxito.")

            # Al guardar se ve el resumen de lo asignado en la misma pantalla (Decisión Gerente 2026-12-10).
            return redirect(reverse('proyectos:editar_solicitud', args=[solicitud.pk]) + '?guardado=1')

        except Exception as e:
            logger.exception("Error en gestionar_solicitud_ensayo")
            messages.error(request, f"Error: {str(e)}")
            return redirect(request.path)

    proyecto_id = request.GET.get('proyecto')
    cotizacion_preseleccionada = None

    if proyecto_id and not solicitud:
        proyecto = Proyecto.objects.filter(pk=proyecto_id).select_related('cotizacion').first()

        if proyecto and proyecto.cotizacion:
            cotizacion_preseleccionada = proyecto.cotizacion

    if request.method == 'GET' and not solicitud:
        cotizacion_id = request.GET.get('cotizacion')

        if cotizacion_id:
            recepcion_existente = RecepcionMuestra.objects.filter(
                cotizacion_id=cotizacion_id
            ).order_by('-id').first()

            if recepcion_existente:
                solicitud_existente = SolicitudEnsayo.objects.filter(
                    recepcion=recepcion_existente
                ).first()

                if solicitud_existente:
                    solicitud = solicitud_existente

    cotizaciones_disponibles_ids = []

    cotizaciones_qs = (
        Cotizacion.objects
        .filter(
            estado='Aceptada',
            recepciones__isnull=False
        )
        .select_related('cliente')
        .distinct()
        .order_by('-fecha_creacion')
    )

    for cot in cotizaciones_qs:
        recepcion = RecepcionMuestra.objects.filter(
            cotizacion=cot
        ).order_by('-id').first()

        solicitud_existente = None

        if recepcion:
            solicitud_existente = SolicitudEnsayo.objects.filter(
                recepcion=recepcion
            ).first()

        # Sigue disponible mientras a algún ensayo le falten unidades de la cotización (como estado_asignacion).
        if not solicitud_existente or unidades_por_asignar(cot.pk):
            cotizaciones_disponibles_ids.append(cot.id)

    if solicitud and solicitud.cotizacion_id and solicitud.cotizacion_id not in cotizaciones_disponibles_ids:
        cotizaciones_disponibles_ids.append(solicitud.cotizacion_id)

    if cotizacion_preseleccionada and cotizacion_preseleccionada.pk not in cotizaciones_disponibles_ids:
        cotizaciones_disponibles_ids.append(cotizacion_preseleccionada.pk)

    cotizaciones = Cotizacion.objects.filter(
        pk__in=cotizaciones_disponibles_ids
    ).select_related('cliente').order_by('-fecha_creacion')

    cotizacion_activa = solicitud.cotizacion if solicitud else cotizacion_preseleccionada

    servicios_registrados_ids = (
        solicitud.detalles.values_list('servicio_cotizado_id', flat=True)
        if solicitud else []
    )

    servicios_items = CotizacionDetalle.objects.filter(
        grupo__cotizacion=cotizacion_activa
    ).exclude(
        id__in=servicios_registrados_ids
    ).select_related('servicio') if cotizacion_activa else CotizacionDetalle.objects.none()

    muestras_disponibles = MuestraDetalle.objects.filter(
        recepcion__cotizacion=cotizacion_activa
    ).select_related('tipo_muestra', 'unidad_medida') if cotizacion_activa else MuestraDetalle.objects.none()

    dias_plazo = ""

    if solicitud and solicitud.fecha_solicitud and solicitud.fecha_entrega_programada:
        try:
            dias_plazo = (solicitud.fecha_entrega_programada - solicitud.fecha_solicitud).days
        except Exception:
            dias_plazo = ""

    context = {
        'solicitud': solicitud,
        'detalles': solicitud.detalles.select_related(
            'muestra', 'servicio_cotizado__servicio', 'tecnico_asignado'
        ).all() if solicitud else [],
        'incidencias': solicitud.incidencias.all() if solicitud else [],
        'cotizaciones': cotizaciones,
        'cotizacion_preseleccionada': cotizacion_activa,
        'trabajadores': TrabajadorProfile.objects.all(),
        'muestras_disponibles': muestras_disponibles,
        'servicios_items': servicios_items,
        'dias_plazo': dias_plazo,
        'tecnicos_json': json.dumps([
            {'id': t.pk, 'nombre': t.nombre_completo}
            for t in TrabajadorProfile.objects.all().order_by('nombre_completo')
        ]),
        'incidencias_json': json.dumps([
            {
                'detalle': i.detalle_incidencia,
                'fecha': timezone.localtime(i.fecha_ocurrencia).strftime('%d/%m/%Y %H:%M'),
                'cliente': i.representante_cliente or '',
                'responsable': i.representante_laboratorio.nombre_completo if i.representante_laboratorio_id else '',
                'autorizada': i.esta_autorizada,
            } for i in (solicitud.incidencias.select_related('representante_laboratorio').all() if solicitud else [])
        ]),
        'cotizacion_inicial_id': cotizacion_activa.pk if cotizacion_activa else '',
        # Resumen de lo asignado: siempre al editar; tras guardar (?guardado=1) arriba y sin abrir el modal.
        'resumen': resumen_solicitud(solicitud) if solicitud else None,
        'recien_guardado': bool(solicitud) and request.GET.get('guardado') == '1',
    }

    return render(request, 'proyectos/ensayos_form.html', context)


@require_POST
@login_required
@permiso_requerido('ensayos.editar')
def cambiar_estado_solicitud(request, pk, nuevo_estado):
    solicitud = get_object_or_404(SolicitudEnsayo, pk=pk)

    if not _puede_ver_solicitud(request.user, solicitud):
        return HttpResponseForbidden("No tienes asignado ningún ensayo de esta solicitud.")

    estados_validos = ['pendiente', 'proceso', 'finalizado']

    if nuevo_estado not in estados_validos:
        messages.error(request, "Estado no válido.")
        return redirect('proyectos:lista_solicitudes')

    pantalla_resultados = reverse('proyectos:resultados_solicitud', args=[solicitud.pk])
    if nuevo_estado == 'finalizado':
        # Secuencia obligatoria: sin todos los resultados terminados no se finaliza.
        # Se lleva a la pantalla de resultados para registrar lo que falta.
        terminadas, total = solicitud.avance_resultados()
        if not total or terminadas < total:
            messages.error(
                request,
                f"Para finalizar {solicitud.codigo_solicitud} faltan resultados: hay {terminadas} de {total} "
                "terminados. Regístralos aquí.",
            )
            return redirect(pantalla_resultados)

    solicitud.estado = nuevo_estado

    if nuevo_estado == 'finalizado':
        if not solicitud.fecha_entrega_real:
            solicitud.fecha_entrega_real = timezone.now().date()

    solicitud.save()

    if nuevo_estado == 'finalizado':
        # Siguiente paso: revisión de resultados y editor del informe.
        messages.success(request, f"La solicitud {solicitud.codigo_solicitud} fue finalizada y pasa a revisión.")
        return redirect(pantalla_resultados)

    messages.success(request, f"La solicitud {solicitud.codigo_solicitud} cambió a estado {nuevo_estado.upper()}.")

    if request.POST.get('volver') == pantalla_resultados:
        return redirect(pantalla_resultados)
    return redirect('proyectos:lista_solicitudes')


_etapa_solicitud = etapa_solicitud


@login_required
@permiso_requerido('ensayos.ver')
def lista_solicitudes(request):
    # Primero lo que falta registrar, luego lo que está en proceso, lo que falta iniciar y al
    # final lo terminado; dentro de cada etapa, lo que vence antes va arriba.
    solicitudes = SolicitudEnsayo.objects.select_related(
        'cotizacion__cliente',
        'elaborado_por'
    ).annotate(
        n_ensayos=Count('detalles', distinct=True),
        n_registrados=Count('detalles__resultado', distinct=True),
        n_terminados=Count(
            'detalles__resultado',
            filter=Q(detalles__resultado__estado__in=ResultadoEnsayo.ESTADOS_CERRADOS),
            distinct=True,
        ),
    ).all().order_by(F('fecha_entrega_programada').asc(nulls_last=True), '-id')

    ve_todos = ve_todos_los_ensayos(request.user)
    if not ve_todos:
        solicitudes = solicitudes.filter(detalles__tecnico_asignado__user=request.user).distinct()

    q = request.GET.get('q', '').strip()

    if q:
        filtro = Q(codigo_solicitud__icontains=q) | Q(cotizacion__numero_oferta__icontains=q)
        if ve_todos:
            filtro |= Q(cotizacion__cliente__razon_social__icontains=q)
        else:
            filtro |= Q(cotizacion__cliente__codigo_confidencial__icontains=q)
        solicitudes = solicitudes.filter(filtro).distinct()

    filtro_proyecto = proyecto_de_filtro(request)
    solicitudes = filtrar_por_proyecto(solicitudes, filtro_proyecto)

    lista = list(solicitudes)
    orden = ORDEN_ETAPAS_LISTA
    for s in lista:
        s.etapa = _etapa_solicitud(s)
        s.avance = round(s.n_terminados * 100 / s.n_ensayos) if s.n_ensayos else 0
    lista.sort(key=lambda s: orden[s.etapa])
    conteo = {clave: sum(1 for s in lista if s.etapa == clave) for clave, _ in ETAPAS_SOLICITUD}
    etapa = request.GET.get('etapa', '')
    if etapa in orden:
        lista = [s for s in lista if s.etapa == etapa]
    else:
        etapa = ''
    # Solo se muestran las pestañas que tienen solicitudes.
    tabs = [{'clave': clave, 'texto': texto, 'n': conteo[clave]} for clave, texto in ETAPAS_SOLICITUD if conteo[clave]]

    placeholder = 'Buscar por N° solicitud, cliente o cotización...' if ve_todos else 'Buscar por N° solicitud, código de cliente o cotización...'
    return render(request, 'proyectos/ensayos_list.html', {
        'solicitudes': lista,
        'etapa': etapa,
        'tabs': tabs,
        'n_total': sum(conteo.values()),
        'q': q,
        'query': q,
        'ocultar_cliente': not ve_todos,
        'filtro_proyecto': filtro_proyecto,
        'header_search': {'id': 'buscar-solicitudes', 'placeholder': placeholder},
    })


_puede_ver_solicitud = puede_ver_solicitud


@login_required
@permiso_requerido('ensayos.ver')
def generar_pdf_ensayo(request, solicitud_id):
    return _pdf_solicitud(solicitud_id, request.user, request.build_absolute_uri())


def pdf_solicitud_firmado(request, token):
    """PDF de la solicitud para la app: enlace firmado de 300 s (api/ensayos.py), sin sesión web."""
    from django.contrib.auth.models import User
    from .solicitudes import leer_token_pdf
    datos = leer_token_pdf(token)
    if datos is None:
        raise Http404
    solicitud_id, user_id = datos
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None or not trabajador_tiene_permiso(user, 'ensayos.ver'):
        raise Http404
    return _pdf_solicitud(solicitud_id, user, request.build_absolute_uri('/'))


def _pdf_solicitud(solicitud_id, user, base_url):
    solicitud = get_object_or_404(
        SolicitudEnsayo.objects.select_related('cotizacion__cliente'),
        id=solicitud_id
    )

    if not _puede_ver_solicitud(user, solicitud):
        return HttpResponseForbidden("No tienes asignado ningún ensayo de esta solicitud.")

    proyecto = Proyecto.objects.filter(cotizacion=solicitud.cotizacion).first()

    detalles = solicitud.detalles.select_related(
        'muestra__recepcion',
        'tecnico_asignado__user'
    ).order_by('id')

    # Normas distintas (para el subtítulo del formato) y técnicos que intervienen.
    normas, tecnicos = [], []
    for d in detalles:
        if d.norma and d.norma not in normas:
            normas.append(d.norma)
        if d.tecnico_asignado_id and d.tecnico_asignado.nombre_completo not in tecnicos:
            tecnicos.append(d.tecnico_asignado.nombre_completo)

    # El logo va incrustado: WeasyPrint no debe pedirlo por HTTP al propio servidor.
    logo_data = ''
    ruta_logo = finders.find('img/oferta/logo.png')
    if ruta_logo:
        with open(ruta_logo, 'rb') as f:
            logo_data = 'data:image/png;base64,' + base64.b64encode(f.read()).decode('ascii')

    context = {
        'solicitud': solicitud,
        'proyecto': proyecto,
        'detalles': detalles,
        'logo_data': logo_data,
        'normas': ' · '.join(normas),
        'tecnicos': tecnicos,
        'user': user,
    }

    html_string = render_to_string('proyectos/ensayos_pdf.html', context)

    html = HTML(string=html_string, base_url=base_url)
    pdf_file = html.write_pdf()

    response = HttpResponse(pdf_file, content_type='application/pdf')
    filename = f"Solicitud_Ensayo_{solicitud.id}.pdf"
    response['Content-Disposition'] = f'inline; filename="{filename}"'

    return response


@login_required
@permiso_requerido('informes.ver')
def lista_informes_finales(request):
    query = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', '')

    base = InformeFinal.objects.select_related(
        'solicitud__cotizacion__cliente', 'responsable_firma'
    ).order_by('-fecha_emision')
    filtro_proyecto = proyecto_de_filtro(request)
    base = filtrar_por_proyecto(base, filtro_proyecto, 'solicitud__cotizacion_id')
    if query:
        base = base.filter(
            Q(codigo_informe__icontains=query) |
            Q(solicitud__codigo_solicitud__icontains=query) |
            Q(solicitud__cotizacion__cliente__razon_social__icontains=query)
        ).distinct()

    total = base.count()
    n_enviados = base.filter(estado_envio='enviado').count()
    n_sin_enviar = total - n_enviados
    if estado == 'sin_enviar':
        informes = base.filter(estado_envio='pendiente')
    elif estado == 'enviados':
        informes = base.filter(estado_envio='enviado')
    else:
        estado, informes = '', base

    return render(request, 'proyectos/informes_list.html', {
        'informes': informes,
        'estado': estado,
        'n_total': total,
        'n_enviados': n_enviados,
        'n_sin_enviar': n_sin_enviar,
        'tasa_envio': round(n_enviados * 100 / total) if total else 0,
        'filtro_proyecto': filtro_proyecto,
        'query': query,
        'header_search': {'id': 'buscar-informes', 'placeholder': 'Buscar informe por código o cliente...'},
    })


@login_required
@permiso_requerido('informes.ver')
def descargar_pdf_informe(request, informe_id):
    informe = get_object_or_404(InformeFinal, id=informe_id)

    if not informe.archivo_pdf:
        raise Http404("El archivo no está disponible.")

    informe.descargas_count += 1
    informe.save(update_fields=['descargas_count'])

    return FileResponse(
        informe.archivo_pdf.open(),
        as_attachment=True,
        filename=f"Informe_{informe.codigo_informe}.pdf"
    )


# Lista blanca de la página pública del QR (reglas 2 y 3): ni RUC, ni montos,
# ni firma, ni el PDF. Solo lo que un tercero necesita para comprobar que el
# informe impreso lo emitió el laboratorio.
_INFORME_CAMPOS_PUBLICOS = (
    'codigo_informe',
    'fecha_emision',
    'solicitud__codigo_solicitud',
    'solicitud__cotizacion__cliente__razon_social',
    'responsable_firma__titulo_profesional',
    'responsable_firma__nombre_completo',
)


def validar_informe_publico(request, slug_validacion):
    informe = (
        InformeFinal.objects.filter(slug_validacion=slug_validacion)
        .values(*_INFORME_CAMPOS_PUBLICOS)
        .first()
    )
    if informe is None:
        # HU-LIMS-70: el QR de una versión reemplazada avisa cuál es la vigente.
        from .models import ReemisionInforme
        anterior = (
            ReemisionInforme.objects.filter(anterior_slug=slug_validacion, estado=ReemisionInforme.ESTADO_EMITIDA)
            .values('anterior_codigo', 'anterior_fecha_emision', 'cerrado_en', 'informe__codigo_informe')
            .first()
        )
        if anterior is None:
            raise Http404("Informe no encontrado.")
        return render(request, 'proyectos/validar_publico.html', {
            'reemplazado': True,
            'informe': {
                'codigo': anterior['anterior_codigo'],
                'fecha_emision': anterior['anterior_fecha_emision'],
                'reemplazado_en': anterior['cerrado_en'],
                'vigente': anterior['informe__codigo_informe'],
            },
        })

    titulo = informe['responsable_firma__titulo_profesional']
    nombre = informe['responsable_firma__nombre_completo']
    return render(request, 'proyectos/validar_publico.html', {
        'informe': {
            'codigo': informe['codigo_informe'],
            'fecha_emision': informe['fecha_emision'],
            'codigo_solicitud': informe['solicitud__codigo_solicitud'],
            'cliente': informe['solicitud__cotizacion__cliente__razon_social'],
            'responsable': f"{titulo}. {nombre}" if titulo else nombre,
        },
    })
