"""Seguimiento de las conversaciones: estado, responsable, etiquetas, notas, tareas, vínculos,
requerimientos de ensayo, vencimientos y plantillas de respuesta.

Todas las acciones exigen el rol «gestiona» sobre la cuenta del hilo (correo.cuentas.exigir_hilo).
"""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST

from clientes.models import Cliente

from . import cotizacion as cot
from . import gestion
from . import seguimiento as seg
from .cuentas import GESTIONA, cuentas_de, exigir_hilo
from .enlaces import destino_seguro, url_lab
from .mensajeria import registrar_evento
from .models import (
    AccesoCuenta, Asignacion, Etiqueta, EventoMensaje, Hilo, NotaInterna, PlantillaRespuesta, RequerimientoEnsayo,
    TareaCorreo, VinculoHilo,
)
from .presentacion import nombre_usuario, panel_cuentas
from .views_correo import correo_requerido


def _volver(request, hilo=None):
    por_defecto = reverse('bandeja')
    if hilo is not None:
        por_defecto = f"{reverse('bandeja_cuenta', args=[hilo.cuenta.slug])}?h={hilo.pk}"
    return destino_seguro(request.POST.get('volver') or por_defecto)


_momento = gestion.momento


_gestores = gestion.gestores


# ------------------------------------------------------------------ responsable, estado, prioridad, vencimiento


@require_POST
@correo_requerido
def seguimiento(request, pk):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    volver = _volver(request, hilo)
    try:
        gestion.actualizar_seguimiento(hilo, request.user, request.POST)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect(volver)
    messages.success(request, 'Seguimiento actualizado.')
    return redirect(volver)


# ------------------------------------------------------------------ etiquetas


@require_POST
@correo_requerido
def etiquetas(request, pk):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    gestion.poner_etiquetas(hilo, request.user, request.POST.getlist('etiqueta'), request.POST.get('nueva'))
    return redirect(_volver(request, hilo))


# ------------------------------------------------------------------ notas internas


@require_POST
@correo_requerido
def nota_crear(request, pk):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    gestion.crear_nota(hilo, request.user, request.POST.get('texto'))
    return redirect(_volver(request, hilo))


@require_POST
@correo_requerido
def nota_borrar(request, pk, nota_id):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    nota = get_object_or_404(NotaInterna, pk=nota_id, hilo=hilo)
    gestion.borrar_nota(hilo, request.user, nota)
    return redirect(_volver(request, hilo))


# ------------------------------------------------------------------ tareas


@require_POST
@correo_requerido
def tarea_crear(request, pk):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    # La ventana (como la del calendario) manda fecha y hora por separado; la forma vieja, vence_en.
    vence = request.POST.get('vence_en')
    if not vence and request.POST.get('vence_fecha'):
        hora = (request.POST.get('vence_hora') or '').strip()
        vence = f"{request.POST['vence_fecha']}T{hora or '18:00'}"
    p = request.POST
    gestion.crear_tarea(hilo, request.user, p.get('titulo'), p.get('responsable'), vence, p.get('aviso_horas', '24'),
                        p.get('prioridad') or '')
    messages.success(request, 'Tarea creada.')
    return redirect(_volver(request, hilo))


@require_POST
@correo_requerido
def tarea_hecha(request, pk, tarea_id):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    tarea = get_object_or_404(TareaCorreo, pk=tarea_id, hilo=hilo)
    gestion.marcar_tarea(tarea)
    return redirect(_volver(request, hilo))


# ------------------------------------------------------------------ vínculos con registros del LIMS


@require_POST
@correo_requerido
def vincular(request, pk):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    try:
        gestion.vincular(hilo, request.user, request.POST.get('tipo'), request.POST.get('codigo'))
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect(_volver(request, hilo))


@require_POST
@correo_requerido
def vinculo_quitar(request, pk, vinculo_id):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    get_object_or_404(VinculoHilo, pk=vinculo_id, hilo=hilo).delete()
    return redirect(_volver(request, hilo))


# ------------------------------------------------------------------ requerimiento de ensayo


CAMPOS_FECHA = ('fecha_vaciado', 'fecha_recepcion', 'fecha_ensayo', 'fecha_entrega')


def _campos_requerimiento(post):
    """Valores del formulario ya limpios."""
    def texto(nombre, largo):
        return (post.get(nombre) or '').strip()[:largo]

    cantidad = (post.get('cantidad_probetas') or '').strip()
    cliente_id = post.get('cliente')
    datos = {
        'proyecto': texto('proyecto', 200), 'tipo_ensayo': texto('tipo_ensayo', 200),
        'resistencia': texto('resistencia', 80), 'elemento': texto('elemento', 200), 'codigos': texto('codigos', 300),
        'codigo_solicitud': texto('codigo_solicitud', 40).upper(),
        'observaciones': (post.get('observaciones') or '').strip()[:2000],
        'cantidad_probetas': int(cantidad) if cantidad.isdigit() else None,
        'cliente': Cliente.objects.filter(pk=cliente_id).first() if (cliente_id or '').isdigit() else None,
    }
    for campo in CAMPOS_FECHA:
        datos[campo] = parse_date((post.get(campo) or '').strip())
    return datos


@correo_requerido
def requerimiento_nuevo(request, pk):
    """Formulario con lo que el sistema leyó del correo y de su Excel; la persona revisa y confirma."""
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    if request.method == 'POST':
        datos = _campos_requerimiento(request.POST)
        responsable = _gestores(hilo).filter(pk=request.POST.get('responsable') or 0).first()
        req = RequerimientoEnsayo.objects.create(
            hilo=hilo, responsable=responsable, creado_por=request.user, estado=RequerimientoEnsayo.CONFIRMADO,
            adjuntos_origen=[a for a in request.POST.getlist('archivo') if a][:5], **datos,
        )
        registrar_evento(hilo, EventoMensaje.REQUERIM, request.user, a=req.tipo_ensayo or 'requerimiento')
        # El responsable del requerimiento pasa a ser quien atiende el correo, si nadie lo atendía.
        if responsable and not getattr(hilo, 'asignacion', None):
            Asignacion.objects.create(hilo=hilo, asignado_a=responsable, asignado_por=request.user,
                                      estado=Asignacion.EN_PROCESO, vence_en=seg.plazo_por_defecto(hilo.cuenta))
        messages.success(request, 'Requerimiento de ensayo registrado.')
        return redirect(f"{reverse('bandeja_cuenta', args=[hilo.cuenta.slug])}?h={hilo.pk}")
    propuesta = seg.proponer_requerimiento(hilo)
    plantilla = 'correo/_requerimiento_modal.html' if request.GET.get('modal') == '1' else 'correo/requerimiento_form.html'
    return render(request, plantilla, _contexto_requerimiento(request, hilo, propuesta, None))


@correo_requerido
def requerimiento_editar(request, req_id):
    req = get_object_or_404(RequerimientoEnsayo.objects.select_related('hilo__cuenta'), pk=req_id)
    hilo = exigir_hilo(request.user, req.hilo_id, GESTIONA) if req.hilo_id else None
    if hilo is None:
        raise Http404
    if request.method == 'POST':
        for campo, valor in _campos_requerimiento(request.POST).items():
            setattr(req, campo, valor)
        estado = request.POST.get('estado')
        if estado in dict(RequerimientoEnsayo.ESTADOS):
            req.estado = estado
        req.responsable = _gestores(hilo).filter(pk=request.POST.get('responsable') or 0).first()
        req.adjuntos_origen = [a for a in request.POST.getlist('archivo') if a][:5]
        req.save()
        messages.success(request, 'Requerimiento actualizado.')
        return redirect(f"{reverse('bandeja_cuenta', args=[hilo.cuenta.slug])}?h={hilo.pk}")
    propuesta = {c: getattr(req, c) for c in (
        'proyecto', 'tipo_ensayo', 'resistencia', 'cantidad_probetas', 'codigo_solicitud', 'elemento', 'codigos',
        'fecha_vaciado', 'fecha_recepcion', 'fecha_ensayo', 'fecha_entrega', 'observaciones', 'cliente')}
    propuesta.update(adjuntos_origen=req.adjuntos_origen, por_revisar=[])
    return render(request, 'correo/requerimiento_form.html', _contexto_requerimiento(request, hilo, propuesta, req))


def _contexto_requerimiento(request, hilo, propuesta, req):
    return {
        'cuentas': panel_cuentas(request.user), 'cuenta_actual': hilo.cuenta, 'hilo': hilo,
        'propuesta': propuesta, 'req': req, 'por_revisar': set(propuesta.get('por_revisar', [])),
        'responsables': [(u.pk, nombre_usuario(u)) for u in _gestores(hilo).select_related('trabajadorprofile').order_by('username')],
        'clientes': Cliente.objects.order_by('razon_social').only('pk', 'razon_social')[:400],
        'estados': RequerimientoEnsayo.ESTADOS,
        'volver': f"{reverse('bandeja_cuenta', args=[hilo.cuenta.slug])}?h={hilo.pk}",
        'tipos_ensayo': seg.TIPOS_ENSAYO,
        'adjuntos_hilo': seg.nombres_adjuntos(hilo),
        'accion': reverse('requerimiento_editar', args=[req.pk]) if req else reverse('requerimiento_nuevo', args=[hilo.pk]),
    }


# ------------------------------------------------------------------ cotización desde el correo (HU-LIMS-50)


def puede_cotizar(usuario):
    from trabajadores.permissions import trabajador_tiene_permiso
    return trabajador_tiene_permiso(usuario, 'cotizaciones.crear')


@correo_requerido
def cotizacion_desde_correo(request, pk):
    """Ventana «+ Cotización»: lo que el sistema leyó del correo; al continuar abre «Nueva cotización»
    en el LIMS con esos datos puestos. Aquí no se guarda nada (el número de oferta se asigna allí)."""
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    if not puede_cotizar(request.user):
        raise PermissionDenied('No tienes permiso para crear cotizaciones.')
    if request.method == 'POST':
        p = request.POST
        cliente_id = p.get('cliente') or ''
        items = []
        for servicio, cantidad in zip(p.getlist('item_servicio'), p.getlist('item_cantidad')):
            if servicio.isdigit() and servicio in p.getlist('item_incluir'):
                items.append((int(servicio), int(cantidad) if cantidad.isdigit() and int(cantidad) > 0 else 1))
        datos = {
            'cliente_id': int(cliente_id) if cliente_id.isdigit() and Cliente.objects.filter(pk=cliente_id).exists() else None,
            'persona_contacto': (p.get('persona_contacto') or '').strip(),
            'correo_contacto': (p.get('correo_contacto') or '').strip(),
            'telefono_contacto': (p.get('telefono_contacto') or '').strip(),
            'asunto_servicio': (p.get('asunto_servicio') or '').strip(),
            'proyecto_asociado': (p.get('proyecto_asociado') or '').strip(),
            'referencia': (p.get('referencia') or '').strip().upper(),
            'items': items,
            'encontrados': [c for c in p.getlist('encontrado') if c.isidentifier()],
        }
        token = cot.token_cotizacion(request.user, hilo, datos)
        ruta = reverse('servicios:crear_cotizacion', urlconf='grupovicaf.urls_lab')
        destino = url_lab(request, ruta, desde_correo=token)
        if request.headers.get('X-Requested-With') == 'fetch':
            # El navegador va al LIMS desde JS: la CSP del correo (form-action 'self') frena un POST que
            # termina en otro host.
            return JsonResponse({'url': destino})
        return redirect(destino)
    propuesta = cot.proponer_cotizacion(hilo)
    clientes = list(Cliente.objects.order_by('razon_social').only('pk', 'razon_social', 'ruc'))
    return render(request, 'correo/_cotizacion_modal.html', {
        'hilo': hilo, 'propuesta': propuesta, 'por_revisar': set(propuesta['por_revisar']), 'clientes': clientes,
        'accion': reverse('cotizacion_desde_correo', args=[hilo.pk]),
        'campos_texto': [
            (nombre, etiqueta, largo, tipo, propuesta.get(nombre) or '') for nombre, etiqueta, largo, tipo in (
                ('persona_contacto', 'Persona de contacto', 150, 'text'),
                ('correo_contacto', 'Correo de contacto', 150, 'email'),
                ('telefono_contacto', 'Teléfono', 30, 'text'),
                ('proyecto_asociado', 'Proyecto', 200, 'text'),
            )
        ],
    })


# ------------------------------------------------------------------ vencimientos


@correo_requerido
@require_GET
def vencimientos(request):
    cuentas = list(cuentas_de(request.user))
    solo_mios = request.GET.get('mios') == '1'
    filas = seg.vencimientos([c.pk for c in cuentas], request.user, solo_mios=solo_mios)
    prioridad = request.GET.get('prioridad')
    if prioridad in dict(Asignacion.PRIORIDADES):
        filas = [f for f in filas if f['prioridad'] == prioridad]
    for f in filas:
        f['responsable_nombre'] = nombre_usuario(f['responsable']) if f['responsable'] else 'Sin responsable'
    return render(request, 'correo/vencimientos.html', {
        'cuentas': panel_cuentas(request.user), 'filas': filas, 'solo_mios': solo_mios, 'prioridad': prioridad,
        'prioridades': Asignacion.PRIORIDADES,
    })


# ------------------------------------------------------------------ plantillas de respuesta


@correo_requerido
@require_GET
def api_plantilla(request, pk):
    plantilla = get_object_or_404(PlantillaRespuesta, pk=pk, activa=True)
    hilo_id = request.GET.get('hilo', '')
    if not hilo_id.isdigit():
        return JsonResponse({'asunto': plantilla.asunto, 'html': plantilla.cuerpo})
    hilo = exigir_hilo(request.user, int(hilo_id))
    return JsonResponse(seg.plantilla_para(hilo, plantilla))


@correo_requerido
@require_GET
def etiquetas_css(request):
    """Colores de las etiquetas como hoja de estilos (la CSP del correo no admite estilos en línea)."""
    import re
    reglas = []
    for e in Etiqueta.objects.all():
        color = e.color if re.fullmatch(r'#[0-9A-Fa-f]{6}', e.color or '') else '#475569'
        reglas.append(f'.et-{e.pk} {{ --e: {color}; }}')
    respuesta = HttpResponse('\n'.join(reglas) + '\n', content_type='text/css; charset=utf-8')
    respuesta['Cache-Control'] = 'private, max-age=60'
    return respuesta
