"""Correo nuevo en una Bandeja de entrada → aviso push (si FCM está configurado)."""
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from correo.models import Mensaje

from . import push


@receiver(post_save, sender=Mensaje, dispatch_uid='api_aviso_correo_nuevo')
def aviso_correo_nuevo(sender, instance, created, **kwargs):
    if not created or not push.activos():
        return
    if instance.estado_envio != Mensaje.RECIBIDO or instance.leido or instance.carpeta.tipo != 'entrada':
        return  # nada de No deseado, enviados ni borradores
    from .tasks import avisar_correo_nuevo
    transaction.on_commit(lambda: avisar_correo_nuevo.delay(instance.pk))
