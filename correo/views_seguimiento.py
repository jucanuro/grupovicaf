"""Seguimiento de las conversaciones: estado, responsable, etiquetas, notas, tareas, vínculos,
requerimientos de ensayo, vencimientos y plantillas de respuesta.

Todas las acciones exigen el rol «gestiona» sobre la cuenta del hilo (correo.cuentas.exigir_hilo).
"""
from datetime import datetime, time, timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.http import require_GET, require_POST

from clientes.models import Cliente

from . import cotizacion as cot
from . import seguimiento as seg
from .cuentas import GESTIONA, cuentas_de, exigir_hilo, permite, roles_de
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


def _momento(texto):
    """Fecha y hora escritas en un formulario (datetime-local o solo fecha) → datetime con zona, o None."""
    texto = (texto or '').strip()
    if not texto:
        return None
    valor = parse_datetime(texto)
    if valor is None:
        dia = parse_date(texto)
        if dia is None:
            return None
        valor = datetime.combine(dia, time(18, 0))
    return timezone.make_aware(valor) if timezone.is_naive(valor) else valor


def _gestores(hilo):
    return get_user_model().objects.filter(
        accesos_correo__cuenta=hilo.cuenta, accesos_correo__rol__in=[AccesoCuenta.GESTIONA, AccesoCuenta.ADMINISTRA],
    ).distinct()


# ------------------------------------------------------------------ responsable, estado, prioridad, vencimiento


@require_POST
@correo_requerido
def seguimiento(request, pk):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    volver = _volver(request, hilo)
    p = request.POST
    a, _ = Asignacion.objects.get_or_create(hilo=hilo)
    responsable_antes, prioridad_antes = a.asignado_a_id, a.prioridad

    if 'usuario' in p:
        usuario_id = p.get('usuario')
        if usuario_id:
            persona = _gestores(hilo).filter(pk=usuario_id).first()
            if persona is None:
                messages.error(request, 'Esa persona no gestiona esta cuenta.')
                return redirect(volver)
            if a.asignado_a_id != persona.pk:
                a.asignado_a, a.asignado_por = persona, request.user
                registrar_evento(hilo, EventoMensaje.ASIGNO, request.user, a=nombre_usuario(persona))
        elif a.asignado_a_id:
            a.asignado_a = None
            registrar_evento(hilo, EventoMensaje.ASIGNO, request.user, a='(nadie)')

    if p.get('estado') in dict(Asignacion.ESTADOS) and p['estado'] != a.estado:
        a.estado = p['estado']
        registrar_evento(hilo, EventoMensaje.ESTADO, request.user, a=a.get_estado_display())

    if p.get('prioridad') in dict(Asignacion.PRIORIDADES) and p['prioridad'] != a.prioridad:
        a.prioridad = p['prioridad']
        registrar_evento(hilo, EventoMensaje.PRIORIDAD, request.user, a=a.get_prioridad_display())

    if 'vence_en' in p:
        a.vence_en = _momento(p.get('vence_en'))
        registrar_evento(hilo, EventoMensaje.PLAZO, request.user, a=a.vence_en.strftime('%d/%m %H:%M') if a.vence_en else '(sin fecha)')
    elif p.get('plazo') == 'cuenta':
        a.vence_en = seg.plazo_por_defecto(hilo.cuenta)
        registrar_evento(hilo, EventoMensaje.PLAZO, request.user, a=a.vence_en.strftime('%d/%m %H:%M'))

    if 'recordatorio_en' in p:
        a.recordatorio_en = _momento(p.get('recordatorio_en'))

    # Al tomar un correo o subirlo a prioridad alta sin fecha, se le pone el plazo de la cuenta.
    tomado = a.asignado_a_id and a.asignado_a_id != responsable_antes
    subio_a_alta = a.prioridad == Asignacion.ALTA and prioridad_antes != Asignacion.ALTA
    if a.vence_en is None and a.abierta and (tomado or subio_a_alta):
        a.vence_en = seg.plazo_por_defecto(hilo.cuenta)
    a.save()
    messages.success(request, 'Seguimiento actualizado.')
    return redirect(volver)


# ------------------------------------------------------------------ etiquetas


@require_POST
@correo_requerido
def etiquetas(request, pk):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    ids = [int(x) for x in request.POST.getlist('etiqueta') if x.isdigit()]
    elegidas = list(Etiqueta.objects.filter(pk__in=ids))
    nueva = (request.POST.get('nueva') or '').strip()[:40]
    if nueva:
        etiqueta, _ = Etiqueta.objects.get_or_create(nombre__iexact=nueva, defaults={'nombre': nueva})
        elegidas.append(etiqueta)
    antes = set(hilo.etiquetas.values_list('nombre', flat=True))
    hilo.etiquetas.set(elegidas)
    despues = {e.nombre for e in elegidas}
    if antes != despues:
        registrar_evento(hilo, EventoMensaje.ETIQUETA, request.user, a=', '.join(sorted(despues)) or '(ninguna)')
    return redirect(_volver(request, hilo))


# ------------------------------------------------------------------ notas internas


@require_POST
@correo_requerido
def nota_crear(request, pk):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    texto = (request.POST.get('texto') or '').strip()[:2000]
    if texto:
        NotaInterna.objects.create(hilo=hilo, autor=request.user, texto=texto)
        registrar_evento(hilo, EventoMensaje.NOTA, request.user)
    return redirect(_volver(request, hilo))


@require_POST
@correo_requerido
def nota_borrar(request, pk, nota_id):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    nota = get_object_or_404(NotaInterna, pk=nota_id, hilo=hilo)
    roles = roles_de(request.user)
    if nota.autor_id != request.user.pk and not permite(roles.get(hilo.cuenta_id), 'administra'):
        raise PermissionDenied('Solo quien escribió la nota o quien administra la cuenta puede borrarla.')
    nota.delete()
    return redirect(_volver(request, hilo))


# ------------------------------------------------------------------ tareas


@require_POST
@correo_requerido
def tarea_crear(request, pk):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    titulo = (request.POST.get('titulo') or '').strip()[:200] or (hilo.asunto or 'Tarea')[:200]
    responsable = _gestores(hilo).filter(pk=request.POST.get('responsable') or 0).first() or request.user
    aviso = request.POST.get('aviso_horas', '24')
    # La ventana (como la del calendario) manda fecha y hora por separado; la forma vieja, vence_en.
    vence = request.POST.get('vence_en')
    if not vence and request.POST.get('vence_fecha'):
        hora = (request.POST.get('vence_hora') or '').strip()
        vence = f"{request.POST['vence_fecha']}T{hora or '18:00'}"
    TareaCorreo.objects.create(
        hilo=hilo, titulo=titulo, responsable=responsable, vence_en=_momento(vence),
        aviso_horas=int(aviso) if aviso.isdigit() else 24, creada_por=request.user,
        prioridad=request.POST.get('prioridad') if request.POST.get('prioridad') in dict(Asignacion.PRIORIDADES) else Asignacion.NORMAL,
    )
    registrar_evento(hilo, EventoMensaje.TAREA, request.user, a=titulo)
    messages.success(request, 'Tarea creada.')
    return redirect(_volver(request, hilo))


@require_POST
@correo_requerido
def tarea_hecha(request, pk, tarea_id):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    tarea = get_object_or_404(TareaCorreo, pk=tarea_id, hilo=hilo)
    tarea.hecha = not tarea.hecha
    tarea.hecha_en = timezone.now() if tarea.hecha else None
    tarea.save(update_fields=['hecha', 'hecha_en'])
    return redirect(_volver(request, hilo))


# ------------------------------------------------------------------ vínculos con registros del LIMS


@require_POST
@correo_requerido
def vincular(request, pk):
    hilo = exigir_hilo(request.user, pk, GESTIONA)
    tipo = request.POST.get('tipo')
    if tipo not in dict(VinculoHilo.TIPOS):
        messages.error(request, 'Elige qué tipo de registro quieres vincular.')
        return redirect(_volver(request, hilo))
    encontrado = seg.resolver_vinculo(tipo, request.POST.get('codigo'))
    if encontrado is None:
        messages.error(request, 'No encontramos ese código en el sistema. Revisa el número e inténtalo de nuevo.')
        return redirect(_volver(request, hilo))
    objeto_id, codigo = encontrado
    _, creado = VinculoHilo.objects.get_or_create(
        hilo=hilo, tipo=tipo, objeto_id=objeto_id, defaults={'codigo': codigo, 'creado_por': request.user},
    )
    if creado:
        registrar_evento(hilo, EventoMensaje.VINCULO, request.user, a=codigo)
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
