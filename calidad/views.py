"""Pantallas de calidad en el LIMS: no conformidades (HU-LIMS-72) y quejas (HU-LIMS-73)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from proyectos.models import DetalleSolicitudEnsayo, Equipo, InformeFinal, SolicitudEnsayo

from . import servicios as sv
from .forms import (
    AccionForm, CausaForm, DecisionQuejaForm, ImpactoForm, NuevaNCForm, NuevaQuejaForm, RespuestaQuejaForm,
    VerificacionForm, si_no,
)
from .models import AccionNC, NoConformidad, Queja


def _entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


@login_required
def inicio(request):
    if not (sv.puede_ver(request.user) or sv.puede_reportar(request.user)):
        return HttpResponseForbidden("No tienes acceso a calidad.")
    vista = request.GET.get('vista', 'nc')
    if vista == 'quejas' and not sv.puede_ver(request.user):
        vista = 'nc'
    estado = request.GET.get('estado', 'abiertas')
    hoy = timezone.localdate()
    if vista == 'quejas':
        filas = Queja.objects.select_related('cliente', 'responsable')
        if estado == 'abiertas':
            filas = filas.exclude(estado=Queja.ESTADO_CERRADA)
        elif estado == 'cerradas':
            filas = filas.filter(estado=Queja.ESTADO_CERRADA)
        filas = list(filas[:200])
        for q in filas:
            q.dias = q.dias_abierta(hoy)
            q.atrasada = q.abierta and q.dias > sv.DIAS_QUEJA_ABIERTA
    else:
        filas = sv.nc_visibles(request.user)
        if estado == 'abiertas':
            filas = filas.exclude(estado=NoConformidad.ESTADO_CERRADA)
        elif estado == 'cerradas':
            filas = filas.filter(estado=NoConformidad.ESTADO_CERRADA)
        filas = list(filas.prefetch_related('acciones')[:200])
        for nc in filas:
            nc.vencidas = sum(1 for a in nc.acciones.all() if a.vencida(hoy))
    return render(request, 'calidad/inicio.html', {
        'vista': vista, 'estado': estado, 'filas': filas,
        'puede_ver': sv.puede_ver(request.user), 'puede_gestionar': sv.puede_gestionar(request.user),
        'n_nc': sv.nc_visibles(request.user).exclude(estado=NoConformidad.ESTADO_CERRADA).count(),
        'n_quejas': Queja.objects.exclude(estado=Queja.ESTADO_CERRADA).count() if sv.puede_ver(request.user) else 0,
        'dias_queja': sv.DIAS_QUEJA_ABIERTA,
    })


@login_required
def nueva_nc(request):
    if not sv.puede_reportar(request.user):
        return HttpResponseForbidden("Solo el personal del laboratorio reporta no conformidades.")
    detalle = DetalleSolicitudEnsayo.objects.select_related('solicitud', 'muestra').filter(
        pk=_entero(request.GET.get('detalle') or request.POST.get('detalle'))).first()
    equipo = Equipo.objects.filter(pk=_entero(request.GET.get('equipo') or request.POST.get('equipo'))).first()
    solicitud = SolicitudEnsayo.objects.filter(
        pk=_entero(request.GET.get('solicitud') or request.POST.get('solicitud'))).first()
    if detalle:
        solicitud = detalle.solicitud
    origen = 'ensayo' if (detalle or solicitud) else 'equipo' if equipo else 'otro'
    form = NuevaNCForm(request.POST or None, initial={'origen': origen})
    if request.method == 'POST' and form.is_valid():
        try:
            nc = sv.abrir_nc(form.cleaned_data['origen'], sv.perfil_de(request.user),
                             form.cleaned_data['descripcion'], usuario=request.user, solicitud=solicitud,
                             detalle=detalle, equipo=equipo)
        except sv.ReglaCalidad as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, f"No conformidad {nc.codigo} registrada. Se avisó a quien gestiona la calidad.")
            return redirect('calidad:detalle_nc', nc_id=nc.pk)
    return render(request, 'calidad/nc_nueva.html', {
        'form': form, 'detalle': detalle, 'equipo': equipo, 'solicitud': solicitud,
    })


@login_required
def detalle_nc(request, nc_id):
    nc = sv.nc_visibles(request.user).filter(pk=nc_id).first()
    if nc is None:
        raise Http404("No conformidad no encontrada.")
    gestiona = sv.puede_gestionar(request.user)
    formularios = {
        'impacto': ImpactoForm(prefix='imp'), 'causa': CausaForm(prefix='cau', initial={'analisis_causa': nc.analisis_causa}),
        'accion': AccionForm(prefix='acc'), 'verificacion': VerificacionForm(prefix='ver', initial={
            'verificacion_fecha': timezone.localdate()}),
    }
    if request.method == 'POST':
        accion = request.POST.get('accion')
        try:
            if accion == 'impacto':
                f = formularios['impacto'] = ImpactoForm(request.POST, prefix='imp')
                if f.is_valid():
                    sv.evaluar_impacto(nc, request.user, si_no(f.cleaned_data['afecta_resultados']),
                                       si_no(f.cleaned_data['avisar_cliente']), f.cleaned_data['evaluacion_impacto'])
                    return _volver_nc(request, nc, "Impacto evaluado.")
            elif accion == 'causa':
                f = formularios['causa'] = CausaForm(request.POST, prefix='cau')
                if f.is_valid():
                    sv.registrar_causa(nc, request.user, f.cleaned_data['analisis_causa'])
                    return _volver_nc(request, nc, "Análisis de causa guardado.")
            elif accion == 'agregar_accion':
                f = formularios['accion'] = AccionForm(request.POST, prefix='acc')
                if f.is_valid():
                    d = f.cleaned_data
                    sv.agregar_accion(nc, request.user, d['tipo'], d['descripcion'], d['responsable'], d['fecha_limite'])
                    return _volver_nc(request, nc, "Acción agregada; se avisó al responsable.")
            elif accion == 'accion_hecha':
                a = get_object_or_404(AccionNC, pk=_entero(request.POST.get('accion_id')), nc=nc)
                sv.marcar_accion_hecha(a, request.user, request.POST.get('evidencia'))
                return _volver_nc(request, nc, "Acción marcada como hecha.")
            elif accion == 'verificar':
                f = formularios['verificacion'] = VerificacionForm(request.POST, prefix='ver')
                if f.is_valid():
                    d = f.cleaned_data
                    sv.verificar_y_cerrar(nc, request.user, d['verificacion_resultado'], d['verificacion_detalle'],
                                          d['verificacion_fecha'])
                    return _volver_nc(request, nc, "Verificación registrada.")
        except sv.ReglaCalidad as exc:
            messages.error(request, str(exc))
            return redirect('calidad:detalle_nc', nc_id=nc.pk)
    perfil = sv.perfil_de(request.user)
    hoy = timezone.localdate()
    acciones = list(nc.acciones.select_related('responsable'))
    for a in acciones:
        a.puede_marcar = not a.hecha and not nc.cerrada and (gestiona or (perfil and a.responsable_id == perfil.pk))
        a.esta_vencida = a.vencida(hoy)
    informe = InformeFinal.objects.filter(solicitud_id=nc.solicitud_id).first() if nc.solicitud_id else None
    return render(request, 'calidad/nc_detalle.html', {
        'nc': nc, 'acciones': acciones, 'bitacora': nc.bitacora.select_related('usuario')[:50],
        'gestiona': gestiona, 'f': formularios, 'informe': informe,
        'puede_reemitir': bool(informe and nc.afecta_resultados and gestiona),
    })


def _volver_nc(request, nc, texto):
    messages.success(request, texto)
    return redirect('calidad:detalle_nc', nc_id=nc.pk)


@login_required
def nueva_queja(request):
    if not sv.puede_ver(request.user):
        return HttpResponseForbidden("No tienes acceso a las quejas.")
    form = NuevaQuejaForm(request.POST or None, initial={'fecha_recepcion': timezone.localdate()})
    informe = InformeFinal.objects.filter(pk=_entero(request.GET.get('informe') or request.POST.get('informe'))) \
        .select_related('solicitud__cotizacion').first()
    if informe and not form.is_bound:
        form.initial['cliente'] = informe.solicitud.cotizacion.cliente_id
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        try:
            queja = sv.registrar_queja(d['cliente'], d['canal'], d['descripcion'], usuario=request.user,
                                       informe=informe, contacto=d['contacto'], correo_contacto=d['correo_contacto'])
        except sv.ReglaCalidad as exc:
            form.add_error(None, str(exc))
        else:
            if d['fecha_recepcion']:
                Queja.objects.filter(pk=queja.pk).update(fecha_recepcion=d['fecha_recepcion'])
            messages.success(request, f"Queja {queja.codigo} registrada.")
            return redirect('calidad:detalle_queja', queja_id=queja.pk)
    return render(request, 'calidad/queja_nueva.html', {'form': form, 'informe': informe})


@login_required
def detalle_queja(request, queja_id):
    if not sv.puede_ver(request.user):
        return HttpResponseForbidden("No tienes acceso a las quejas.")
    queja = get_object_or_404(Queja.objects.select_related('cliente', 'informe', 'proyecto', 'responsable'), pk=queja_id)
    decision = DecisionQuejaForm(prefix='dec')
    respuesta = RespuestaQuejaForm(prefix='res', initial={'enviar': True})
    if request.method == 'POST':
        try:
            if request.POST.get('accion') == 'decidir':
                decision = DecisionQuejaForm(request.POST, prefix='dec')
                if decision.is_valid():
                    d = decision.cleaned_data
                    nc = sv.decidir_queja(queja, request.user, si_no(d['procede']), d['motivo_decision'], d['responsable'])
                    messages.success(request, f"Decisión registrada{f'; se abrió la no conformidad {nc.codigo}' if nc else ''}.")
                    return redirect('calidad:detalle_queja', queja_id=queja.pk)
            elif request.POST.get('accion') == 'responder':
                respuesta = RespuestaQuejaForm(request.POST, prefix='res')
                if respuesta.is_valid():
                    d = respuesta.cleaned_data
                    sv.responder_queja(queja, request.user, d['respuesta'], enviar=d['enviar'])
                    messages.success(request, "Respuesta registrada y queja cerrada.")
                    return redirect('calidad:detalle_queja', queja_id=queja.pk)
        except sv.ReglaCalidad as exc:
            messages.error(request, str(exc))
            return redirect('calidad:detalle_queja', queja_id=queja.pk)
    perfil = sv.perfil_de(request.user)
    imparcial = not (perfil and perfil.pk in sv.ejecutores_de_queja(queja))
    return render(request, 'calidad/queja_detalle.html', {
        'queja': queja, 'decision': decision, 'respuesta': respuesta, 'gestiona': sv.puede_gestionar(request.user),
        'imparcial': imparcial, 'dias': queja.dias_abierta(), 'dias_queja': sv.DIAS_QUEJA_ABIERTA,
        'bitacora': queja.bitacora.select_related('usuario')[:50],
        'no_conformidades': queja.no_conformidades.all(),
    })
