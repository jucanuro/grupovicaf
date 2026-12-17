"""Acciones del laboratorio sobre los accesos del portal (las usan la pantalla del LIMS y el admin).

Cada acción deja una fila en `EventoPortal` y avisa por correo a la persona. Nada se borra: un acceso
se rechaza o se revoca, no se elimina.
"""
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from .correos import encolar
from .models import CuentaPortal, EventoPortal, InvitacionPortal, MembresiaCliente

User = get_user_model()


def _evento(por, cliente, accion, detalle):
    EventoPortal.objects.create(cuenta=None, cliente=cliente, accion=accion, detalle=f'{detalle} · por {por.username}'[:255])


def aprobar(membresia, por, rol=None, cliente=None):
    """Activa el acceso. Si el RUC aún no es cliente, hay que elegir (o crear) el `cliente` antes."""
    if cliente is not None and membresia.cliente_id is None:
        membresia.cliente = cliente
        membresia.save(update_fields=['cliente'])
    if membresia.cliente_id is None:
        raise ValueError("Elige el cliente: ese RUC todavía no está en la cartera.")
    membresia.aprobar(por, rol=rol)
    usuario = membresia.cuenta.user
    encolar(usuario.email, "Tu acceso al portal VICAF está activo", 'acceso_aprobado', {
        'nombre': usuario.first_name, 'empresa': membresia.cliente.razon_social,
        'enlace': settings.PORTAL_URL.rstrip('/') + '/'})
    _evento(por, membresia.cliente, 'acceso_aprobado', f'{usuario.email} → {membresia.cliente.razon_social}')
    return membresia


def rechazar(membresia, por, motivo=''):
    membresia.estado = MembresiaCliente.RECHAZADA
    membresia.motivo_rechazo = (motivo or '')[:255]
    membresia.save(update_fields=['estado', 'motivo_rechazo'])
    _evento(por, membresia.cliente, 'acceso_rechazado', membresia.cuenta.user.email)
    return membresia


def revocar(membresia, por):
    membresia.estado = MembresiaCliente.REVOCADA
    membresia.save(update_fields=['estado'])
    _evento(por, membresia.cliente, 'acceso_revocado', membresia.cuenta.user.email)
    return membresia


@transaction.atomic
def invitar(cliente, correo, rol, por):
    """Crea (o renueva) la invitación y manda el enlace. Una vigente por correo y empresa."""
    correo = correo.strip().lower()
    InvitacionPortal.objects.filter(cliente=cliente, correo__iexact=correo, usada_en__isnull=True,
                                    cancelada=False).update(cancelada=True)
    inv = InvitacionPortal.objects.create(
        cliente=cliente, correo=correo, rol=rol, invitado_por=por, token=secrets.token_urlsafe(32),
        vence_en=timezone.now() + timedelta(days=InvitacionPortal.VIGENCIA_DIAS))
    enlace = settings.PORTAL_URL.rstrip('/') + reverse('portal:invitacion', args=[inv.token], urlconf='grupovicaf.urls_clientes')
    encolar(correo, f"{cliente.razon_social} te invita al portal de clientes de Grupo VICAF", 'invitacion', {
        'empresa': cliente.razon_social, 'enlace': enlace, 'dias': InvitacionPortal.VIGENCIA_DIAS})
    _evento(por, cliente, 'invitacion_enviada', f'{correo} ({rol})')
    return inv


def cancelar_invitacion(inv, por):
    inv.cancelada = True
    inv.save(update_fields=['cancelada'])
    _evento(por, inv.cliente, 'invitacion_cancelada', inv.correo)


@transaction.atomic
def aceptar_invitacion(inv, datos):
    """Crea la cuenta (verificada) con acceso activo a la empresa de la invitación."""
    existente = User.objects.filter(username__iexact=inv.correo).first()
    if existente is not None:
        raise ValueError("Ese correo ya tiene una cuenta: ingresa con tu clave.")
    user = User(username=inv.correo, email=inv.correo, first_name=datos['nombres'].strip(),
                last_name=datos['apellidos'].strip(), is_active=True)
    user.set_password(datos['clave'])
    user.save()
    ahora = timezone.now()
    cuenta = CuentaPortal.objects.create(user=user, tipo_persona=CuentaPortal.EMPRESA, celular=datos['celular'],
                                         acepta_terminos_en=ahora, correo_verificado_en=ahora)
    m = MembresiaCliente.objects.create(
        cuenta=cuenta, cliente=inv.cliente, ruc=inv.cliente.ruc, razon_social_declarada=inv.cliente.razon_social,
        rol=inv.rol, estado=MembresiaCliente.ACTIVA, aprobado_por=inv.invitado_por, aprobado_en=ahora)
    inv.usada_en = ahora
    inv.save(update_fields=['usada_en'])
    EventoPortal.objects.create(cuenta=cuenta, cliente=inv.cliente, accion='invitacion_aceptada', detalle=inv.correo)
    return user, m
