"""Aislamiento entre clientes: TODA consulta del portal pasa por aquí.

Igual que correo/cuentas.py: si el objeto no es de una empresa con membresía
activa del usuario, 404 (no 403: no se confirma que exista).
"""
from django.http import Http404

from clientes.models import Cliente

from .models import MembresiaCliente

SESION_CLIENTE = 'portal_cliente_id'


def cuenta_de(user):
    return getattr(user, 'cuenta_portal', None) if user.is_authenticated else None


def membresias_activas(user):
    cuenta = cuenta_de(user)
    if cuenta is None:
        return MembresiaCliente.objects.none()
    return (MembresiaCliente.objects
            .filter(cuenta=cuenta, estado=MembresiaCliente.ACTIVA, cliente__isnull=False, cliente__activo=True)
            .select_related('cliente'))


def clientes_de(user):
    """Ids de las empresas que el usuario puede ver."""
    return list(membresias_activas(user).values_list('cliente_id', flat=True))


def cliente_actual(request):
    """La empresa elegida en la sesión (o la primera). None si no tiene ninguna activa."""
    membresias = list(membresias_activas(request.user))
    if not membresias:
        return None, None, []
    elegido = request.session.get(SESION_CLIENTE)
    actual = next((m for m in membresias if m.cliente_id == elegido), membresias[0])
    request.session[SESION_CLIENTE] = actual.cliente_id
    # Lista blanca: solo id y razón social para el selector (regla 2).
    cliente = Cliente.objects.only('id', 'razon_social').get(pk=actual.cliente_id)
    return cliente, actual, membresias


def exigir(queryset, user, campo_cliente, **filtros):
    """Devuelve el objeto si pertenece a una empresa del usuario; si no, 404."""
    ids = clientes_de(user)
    if not ids:
        raise Http404
    obj = queryset.filter(**{f'{campo_cliente}__in': ids}, **filtros).first()
    if obj is None:
        raise Http404
    return obj
