"""Quién es quién en capacitaciones y la única vía de ingreso: código por correo (HU-LIMS-80, DP-LIMS-82).

El código es de 6 dígitos, vence en CAPACITACIONES_CODIGO_MINUTOS, sirve una sola vez y solo se guarda su hash
(HMAC con SECRET_KEY). Pedir uno nuevo anula los anteriores. 5 fallos en 15 min (por correo o por IP) bloquean y
anulan el vigente; más de 3 pedidos en 15 min para el mismo correo dejan de enviar. La respuesta al pedir es
siempre la misma, exista o no la persona.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect
from django.utils import timezone

from core import limites
from trabajadores.permissions import trabajador_tiene_permiso

from .models import CodigoAcceso, PerfilCapacitacion

PERMISO_ADMINISTRAR = 'capacitaciones.administrar'
PERMISO_VER = 'capacitaciones.ver'
MAX_PEDIDOS = 3
PREFIJO = 'capacitaciones'


# --- Perfiles y permisos -------------------------------------------------------------------------------------

def perfil_de(user):
    """PerfilCapacitacion activo del usuario o None."""
    if not user or not user.is_authenticated or not user.is_active:
        return None
    return (PerfilCapacitacion.objects.select_related('trabajador__user')
            .filter(trabajador__user=user, activo=True).first())


def es_admin(user):
    return bool(user and user.is_authenticated and trabajador_tiene_permiso(user, PERMISO_ADMINISTRAR))


def ve_todo(user):
    return es_admin(user) or bool(user and user.is_authenticated and trabajador_tiene_permiso(user, PERMISO_VER))


def requiere_perfil(vista):
    """Sesión abierta con un perfil activo; si no, al ingreso. Deja `request.perfil`."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        perfil = perfil_de(request.user)
        if perfil is None:
            return redirect('ingresar')
        request.perfil = perfil
        return vista(request, *args, **kwargs)
    return envoltura


def requiere_admin(vista):
    @requiere_perfil
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not es_admin(request.user):
            raise PermissionDenied
        return vista(request, *args, **kwargs)
    return envoltura


def requiere_ver_todo(vista):
    @requiere_perfil
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not ve_todo(request.user):
            raise PermissionDenied
        return vista(request, *args, **kwargs)
    return envoltura


def exigir(condicion):
    if not condicion:
        raise Http404


# --- Código por correo -------------------------------------------------------------------------------------

def _hash(codigo):
    return hmac.new(settings.SECRET_KEY.encode(), f'cap:{codigo}'.encode(), hashlib.sha256).hexdigest()


def normalizar_correo(correo):
    return (correo or '').strip().lower()


def pedir_codigo(correo, request):
    """Crea y encola un código si corresponde. No dice nada al que pide (respuesta neutra)."""
    correo = normalizar_correo(correo)
    if not correo or limites.bloqueado(PREFIJO, 'validar', request, correo):
        return False
    perfil = (PerfilCapacitacion.objects.select_related('trabajador__user')
              .filter(correo_acceso=correo, activo=True, trabajador__user__is_active=True).first())
    if perfil is None:
        limites.sumar(PREFIJO, 'pedir_inexistente', request)
        return False
    desde = timezone.now() - timedelta(seconds=limites.VENTANA_SEGUNDOS)
    if perfil.codigos.filter(creado__gte=desde).count() >= MAX_PEDIDOS:
        return False
    codigo = f'{secrets.randbelow(10 ** 6):06d}'
    with transaction.atomic():
        perfil.codigos.filter(usado_en__isnull=True, anulado=False).update(anulado=True)
        CodigoAcceso.objects.create(
            perfil=perfil, hash=_hash(codigo), ip=limites.ip_de(request),
            vence=timezone.now() + timedelta(minutes=settings.CAPACITACIONES_CODIGO_MINUTOS))
    from . import auditoria
    from .tasks import enviar_codigo
    auditoria.registrar(perfil.user, 'Código de acceso enviado', 'perfil', perfil.pk, request=request)
    transaction.on_commit(lambda: enviar_codigo.delay(perfil.correo_acceso, perfil.nombre, codigo))
    return True


def validar_codigo(correo, codigo, request):
    """Devuelve el perfil si el código es válido (y lo gasta) o None. Cuenta los fallos."""
    correo = normalizar_correo(correo)
    codigo = ''.join(ch for ch in (codigo or '') if ch.isdigit())
    if not correo or limites.bloqueado(PREFIJO, 'validar', request, correo):
        return None
    ahora = timezone.now()
    with transaction.atomic():
        vigente = (CodigoAcceso.objects.select_for_update().select_related('perfil__trabajador__user')
                   .filter(perfil__correo_acceso=correo, perfil__activo=True, usado_en__isnull=True,
                           anulado=False, vence__gt=ahora).order_by('-creado').first())
        if vigente and len(codigo) == 6 and hmac.compare_digest(vigente.hash, _hash(codigo)):
            # Uso único también con dos envíos simultáneos: la fila está bloqueada.
            vigente.usado_en = ahora
            vigente.save(update_fields=['usado_en'])
            limites.limpiar(PREFIJO, 'validar', request, correo)
            return vigente.perfil if vigente.perfil.user.is_active else None
        if vigente:
            vigente.intentos += 1
            vigente.anulado = vigente.intentos >= limites.MAX_INTENTOS
            vigente.save(update_fields=['intentos', 'anulado'])
    limites.sumar(PREFIJO, 'validar', request, correo)
    if limites.bloqueado(PREFIJO, 'validar', request, correo):
        CodigoAcceso.objects.filter(perfil__correo_acceso=correo, usado_en__isnull=True).update(anulado=True)
    return None


def bloqueado(correo, request):
    return limites.bloqueado(PREFIJO, 'validar', request, normalizar_correo(correo))
