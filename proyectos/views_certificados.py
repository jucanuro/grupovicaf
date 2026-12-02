"""Certificados de calibración de un equipo (HU-LIMS-52, REQ-LIMS-R14 a R16)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from trabajadores.permissions import permiso_requerido, trabajador_tiene_permiso

from .forms_certificados import CertificadoForm
from .models import CertificadoCalibracion, Equipo
from .views_compresion import PERMISO_EQUIPOS_EDITAR, PERMISO_EQUIPOS_VER, _perfil


@login_required
@permiso_requerido(PERMISO_EQUIPOS_VER)
def certificados_equipo(request, equipo_id):
    equipo = get_object_or_404(Equipo, pk=equipo_id)
    puede_editar = trabajador_tiene_permiso(request.user, PERMISO_EQUIPOS_EDITAR)
    if request.method == 'POST':
        if not puede_editar:
            return HttpResponseForbidden("Solo quien puede editar equipos carga certificados.")
        form = CertificadoForm(request.POST, tipo=equipo.tipo)
        if form.is_valid():
            CertificadoCalibracion.objects.create(
                equipo=equipo,
                numero=form.cleaned_data['numero'],
                fecha_emision=form.cleaned_data['fecha_emision'],
                vigente_desde=form.cleaned_data['vigente_desde'],
                vigente_hasta=form.cleaned_data['vigente_hasta'],
                datos=form.datos,
                registrado_por=_perfil(request.user),
            )
            messages.success(request, f"Certificado {form.cleaned_data['numero']} guardado para {equipo.codigo}.")
            return redirect(reverse('proyectos:certificados_equipo', args=[equipo.pk]))
    else:
        form = CertificadoForm(tipo=equipo.tipo) if puede_editar else None
    return render(request, 'proyectos/certificados_equipo.html', {
        'equipo': equipo,
        'certificados': equipo.certificados.select_related('registrado_por'),
        'vigente': CertificadoCalibracion.vigente_a(equipo, timezone.localdate()),
        'form': form,
        'puede_editar': puede_editar,
        'tipo': equipo.tipo,
        'TIPO_TERMO': Equipo.TIPO_TERMOHIGROMETRO,
        'TIPO_VER': Equipo.TIPO_VERNIER,
        'TIPO_PRC': Equipo.TIPO_PRENSA,
    })
