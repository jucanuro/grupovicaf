"""Asignar una conversación y marcarla atendida (bitácora en EventoMensaje).

Lo usan el correo web (views_correo) y la API de la app móvil. Quien llama ya
validó con exigir_hilo(..., GESTIONA).
"""
from django.contrib.auth import get_user_model

from .mensajeria import registrar_evento
from .models import AccesoCuenta, Asignacion, EventoMensaje


def asignables(hilo):
    """Usuarios a los que se puede asignar el hilo: gestionan o administran su cuenta."""
    return get_user_model().objects.filter(
        accesos_correo__cuenta=hilo.cuenta, accesos_correo__rol__in=[AccesoCuenta.GESTIONA, AccesoCuenta.ADMINISTRA],
    )


def asignar_hilo(hilo, por, usuario_id):
    """Asigna el hilo a `usuario_id` (None o '' = quitar la asignación).

    Devuelve el usuario asignado (o None al quitar). ValueError si esa persona
    no gestiona la cuenta del hilo.
    """
    if not usuario_id:
        Asignacion.objects.filter(hilo=hilo).delete()
        registrar_evento(hilo, EventoMensaje.ASIGNO, por, a='(nadie)')
        return None
    asignado = asignables(hilo).filter(pk=usuario_id).first() if str(usuario_id).isdigit() else None
    if asignado is None:
        raise ValueError('Esa persona no gestiona esta cuenta.')
    Asignacion.objects.update_or_create(
        hilo=hilo, defaults={'asignado_a': asignado, 'asignado_por': por, 'estado': Asignacion.PENDIENTE},
    )
    registrar_evento(hilo, EventoMensaje.ASIGNO, por, a=asignado.username)
    return asignado


def marcar_atendido(hilo, usuario, atendido=None):
    """Pone el hilo atendido o pendiente (None = alternar, como el botón de la web)."""
    asignacion, _ = Asignacion.objects.get_or_create(
        hilo=hilo, defaults={'asignado_a': usuario, 'asignado_por': usuario},
    )
    if atendido is None:
        atendido = asignacion.estado != Asignacion.ATENDIDO
    nuevo = Asignacion.ATENDIDO if atendido else Asignacion.PENDIENTE
    if asignacion.estado != nuevo:
        asignacion.estado = nuevo
        asignacion.save(update_fields=['estado', 'actualizado_en'])
        if nuevo == Asignacion.ATENDIDO:
            registrar_evento(hilo, EventoMensaje.ATENDIO, usuario)
    return asignacion
