"""Correos del portal por Celery (regla 7). Reciben textos ya armados, no modelos."""
import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMultiAlternatives

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def enviar_correo_portal(self, destinatario, asunto, texto, html=''):
    try:
        mensaje = EmailMultiAlternatives(asunto, texto, settings.PORTAL_REMITENTE, [destinatario])
        if html:
            mensaje.attach_alternative(html, 'text/html')
        mensaje.send()
    except Exception as exc:  # SMTP caído: reintenta
        logger.warning("No se pudo enviar el correo del portal a %s: %s", destinatario, exc)
        raise self.retry(exc=exc)
