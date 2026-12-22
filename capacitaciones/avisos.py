"""Avisos por campana y correo (HU-LIMS-90).

Un aviso por persona, evento, capacitación y versión: `clave` es única y un segundo intento no repite nada.
El correo lleva solo el título, un texto corto y el enlace a la plataforma; nunca claves, respuestas ni notas
de otros. Sale por Celery (regla 7) desde CAPACITACIONES_REMITENTE por el SMTP de SES.
"""
from django.db import IntegrityError, transaction

from .models import Aviso

# tipo: (título, con correo)
TIPOS = {
    'convocatoria': 'Te convocaron a una capacitación',
    'capacitador': 'Tienes una capacitación a cargo',
    'reprogramacion': 'Se reprogramó una capacitación',
    'hora_definida': 'Se definió la hora de una capacitación',
    'cancelacion': 'Se canceló una capacitación',
    'ejecucion_pendiente': 'Registra la ejecución de tu capacitación',
    'ejecucion_registrada': 'Se registró la ejecución de una capacitación',
    'examen_por_entregar': 'Entrega el examen de tu capacitación',
    'examen_entregado': 'El capacitador entregó el examen',
    'examen_abierto': 'Tu evaluación está abierta',
    'recordatorio': 'Recordatorio: tu evaluación vence pronto',
    'vencido': 'Venció el plazo de tu evaluación',
    'reapertura_solicitada': 'Solicitud de reapertura de evaluación',
    'reapertura_aprobada': 'Se reabrió tu evaluación',
    'reapertura_rechazada': 'No se aprobó la reapertura de tu evaluación',
    'recuperacion': 'Tienes una recuperación de capacitación',
    'recuperacion_a_cargo': 'Tienes una recuperación a cargo',
    'nueva_version': 'Se actualizó el examen: debes responder de nuevo',
    'resultado': 'Tu evaluación fue registrada',
    'retroalimentacion': 'Retroalimentación disponible',
    'expedientes_listos': 'Expedientes listos para descargar',
}


def avisar(perfil, tipo, clave, *, capacitacion=None, texto='', enlace='', correo=True, titulo=None):
    """Crea el aviso si no existe (deduplicado) y encola su correo. Devuelve el aviso o None si ya existía."""
    if perfil is None or not perfil.activo:
        return None
    try:
        with transaction.atomic():
            aviso = Aviso.objects.create(
                perfil=perfil, tipo=tipo, capacitacion=capacitacion, titulo=(titulo or TIPOS[tipo])[:200],
                texto=texto[:500], enlace=enlace[:200], clave=clave[:150],
                correo_estado=Aviso.PENDIENTE if correo else Aviso.SIN_CORREO)
    except IntegrityError:
        return None
    if correo:
        from .tasks import enviar_aviso
        transaction.on_commit(lambda: enviar_aviso.delay(aviso.pk))
    return aviso


def sin_leer(perfil):
    return perfil.avisos.filter(leido_en__isnull=True).count()
