"""Pantalla del LIMS para los accesos del portal de clientes (host laboratorio., permiso clientes.aprobar).

Solicitudes por aprobar, personas con acceso, invitaciones y bitácora. Nada se borra: se rechaza o se revoca.
"""
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from clientes.models import Cliente
from trabajadores.permissions import permiso_requerido

from . import gestion
from .models import EventoPortal, InvitacionPortal, MembresiaCliente

PERMISO = 'clientes.aprobar'


@login_required
@permiso_requerido(PERMISO)
def bandeja(request):
    miembros = (MembresiaCliente.objects.select_related('cuenta__user', 'cliente')
                .only('id', 'ruc', 'razon_social_declarada', 'cargo', 'rol', 'estado', 'coincide_contacto', 'creado_en',
                      'motivo_rechazo', 'aprobado_en', 'cuenta__celular', 'cuenta__tipo_persona', 'cuenta__dni',
                      'cuenta__user__first_name', 'cuenta__user__last_name', 'cuenta__user__email',
                      'cuenta__correo_verificado_en', 'cliente__razon_social', 'cliente__id'))
    pendientes = list(miembros.filter(estado=MembresiaCliente.PENDIENTE).order_by('-coincide_contacto', 'creado_en'))
    activos = list(miembros.filter(estado=MembresiaCliente.ACTIVA).order_by('cliente__razon_social', 'cuenta__user__first_name'))
    cerrados = list(miembros.filter(estado__in=[MembresiaCliente.RECHAZADA, MembresiaCliente.REVOCADA]).order_by('-creado_en')[:30])
    # Para una solicitud sin cliente en la cartera: candidatos por RUC parecido o razón social.
    for m in pendientes:
        m.candidatos = []
        if m.cliente_id is None:
            m.candidatos = list(Cliente.objects.filter(
                Q(razon_social__icontains=(m.razon_social_declarada or '#')[:20]) | Q(ruc__startswith=m.ruc[:8])
            ).only('id', 'razon_social', 'ruc')[:5])
    invitaciones = list(InvitacionPortal.objects.select_related('cliente', 'invitado_por')
                        .only('id', 'correo', 'rol', 'creado_en', 'vence_en', 'usada_en', 'cancelada', 'cliente__razon_social',
                              'invitado_por__username').order_by('-creado_en')[:30])
    return render(request, 'portal_clientes/lab/bandeja.html', {
        'pendientes': pendientes, 'activos': activos, 'cerrados': cerrados, 'invitaciones': invitaciones,
        'roles': MembresiaCliente.ROLES,
        'clientes': Cliente.objects.filter(activo=True).only('id', 'razon_social', 'ruc').order_by('razon_social'),
        'actividad': EventoPortal.objects.select_related('cuenta__user', 'cliente').order_by('-creado_en')[:12],
        'tab': request.GET.get('tab') if request.GET.get('tab') in ('pendientes', 'activos', 'invitaciones', 'historial') else 'pendientes',
        'portal_url': settings.PORTAL_URL,
        'n_pendientes': len(pendientes),
    })


def _volver(tab):
    return redirect(f"{reverse('portal_lab:bandeja')}?tab={tab}")


@login_required
@permiso_requerido(PERMISO)
@require_POST
def aprobar(request, pk):
    m = get_object_or_404(MembresiaCliente.objects.select_related('cuenta__user', 'cliente'), pk=pk,
                          estado=MembresiaCliente.PENDIENTE)
    cliente = None
    if request.POST.get('cliente'):
        cliente = get_object_or_404(Cliente, pk=request.POST['cliente'])
    rol = request.POST.get('rol')
    if rol not in dict(MembresiaCliente.ROLES):
        rol = MembresiaCliente.ROL_CONSULTA
    try:
        gestion.aprobar(m, request.user, rol=rol, cliente=cliente)
        messages.success(request, f"Acceso aprobado: {m.cuenta.user.get_full_name()} ya entra a {m.cliente.razon_social}. Le avisamos por correo.")
    except ValueError as e:
        messages.error(request, str(e))
        return _volver('pendientes')
    return _volver('pendientes')


@login_required
@permiso_requerido(PERMISO)
@require_POST
def rechazar(request, pk):
    m = get_object_or_404(MembresiaCliente.objects.select_related('cuenta__user'), pk=pk, estado=MembresiaCliente.PENDIENTE)
    gestion.rechazar(m, request.user, request.POST.get('motivo', ''))
    messages.info(request, f"Solicitud de {m.cuenta.user.get_full_name()} rechazada.")
    return _volver('pendientes')


@login_required
@permiso_requerido(PERMISO)
@require_POST
def revocar(request, pk):
    m = get_object_or_404(MembresiaCliente.objects.select_related('cuenta__user'), pk=pk, estado=MembresiaCliente.ACTIVA)
    gestion.revocar(m, request.user)
    messages.info(request, f"Acceso de {m.cuenta.user.get_full_name()} revocado. Ya no ve datos de la empresa.")
    return _volver('activos')


@login_required
@permiso_requerido(PERMISO)
@require_POST
def invitar(request):
    cliente = get_object_or_404(Cliente, pk=request.POST.get('cliente'), activo=True)
    correo = (request.POST.get('correo') or '').strip().lower()
    rol = request.POST.get('rol')
    try:
        validate_email(correo)
    except ValidationError:
        messages.error(request, "Escribe un correo válido.")
        return _volver('invitaciones')
    if rol not in dict(MembresiaCliente.ROLES):
        rol = MembresiaCliente.ROL_CONSULTA
    gestion.invitar(cliente, correo, rol, request.user)
    messages.success(request, f"Invitación enviada a {correo} para {cliente.razon_social}. Vale {InvitacionPortal.VIGENCIA_DIAS} días.")
    return _volver('invitaciones')


@login_required
@permiso_requerido(PERMISO)
@require_POST
def cancelar_invitacion(request, pk):
    inv = get_object_or_404(InvitacionPortal, pk=pk, usada_en__isnull=True, cancelada=False)
    gestion.cancelar_invitacion(inv, request.user)
    messages.info(request, f"Invitación a {inv.correo} cancelada.")
    return _volver('invitaciones')
