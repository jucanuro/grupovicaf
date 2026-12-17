"""Engancha los avisos del portal a lo que ya pasa en el LIMS, sin tocar esas pantallas.

Nunca debe romper el guardado de una recepción o de un informe: cualquier fallo se registra y se sigue.
"""
import logging

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

logger = logging.getLogger(__name__)
DEMORA_MUESTRAS = 90  # s: la recepción se guarda primero y sus muestras después


def conectar():
    from proyectos.models import InformeFinal, RecepcionMuestra

    from .models import MembresiaCliente, RespuestaCotizacion
    from .tasks import avisar_informe_listo, avisar_muestras_recibidas

    @receiver(post_save, sender=RecepcionMuestra, weak=False, dispatch_uid='portal_aviso_muestras')
    def _recepcion(sender, instance, created, **kwargs):
        if created:
            try:
                transaction.on_commit(lambda: avisar_muestras_recibidas.apply_async(args=[instance.pk], countdown=DEMORA_MUESTRAS))
            except Exception:  # el aviso nunca bloquea la recepción
                logger.exception("Portal: no se pudo programar el aviso de muestras %s", instance.pk)

    @receiver(post_save, sender=InformeFinal, weak=False, dispatch_uid='portal_aviso_informe')
    def _informe(sender, instance, **kwargs):
        if instance.archivo_pdf and instance.pdf_estado in ('', 'listo'):
            try:
                transaction.on_commit(lambda: avisar_informe_listo.delay(instance.pk))
            except Exception:
                logger.exception("Portal: no se pudo programar el aviso del informe %s", instance.pk)

    @receiver(post_save, sender=MembresiaCliente, weak=False, dispatch_uid='portal_aviso_solicitud')
    def _solicitud(sender, instance, created, **kwargs):
        # Con el correo sin verificar se espera: el aviso sale al verificarlo (evita ruido de registros falsos).
        if created and instance.estado == MembresiaCliente.PENDIENTE and instance.cuenta.correo_verificado_en:
            try:
                from .avisos import aviso_solicitud_acceso
                transaction.on_commit(lambda: aviso_solicitud_acceso(instance))
            except Exception:
                logger.exception("Portal: no se pudo avisar la solicitud %s", instance.pk)

    @receiver(post_save, sender=RespuestaCotizacion, weak=False, dispatch_uid='portal_aviso_respuesta')
    def _respuesta(sender, instance, created, **kwargs):
        if created:
            try:
                from .avisos import aviso_respuesta_cotizacion
                transaction.on_commit(lambda: aviso_respuesta_cotizacion(instance))
            except Exception:
                logger.exception("Portal: no se pudo avisar la respuesta %s", instance.pk)
