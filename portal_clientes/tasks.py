"""Correos del portal por Celery (regla 7). Reciben textos ya armados, no modelos."""
import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection

logger = logging.getLogger(__name__)


def _conexion():
    """Mismo SMTP del módulo de correo (Amazon SES en producción, Mailpit en local): CORREO_SMTP_*.
    Sin él (pruebas o sin configurar), el backend de correo por defecto de Django."""
    if settings.CORREO_ENVIO == 'smtp' and settings.CORREO_SMTP_HOST:
        return get_connection(
            'django.core.mail.backends.smtp.EmailBackend', host=settings.CORREO_SMTP_HOST,
            port=settings.CORREO_SMTP_PUERTO, username=settings.CORREO_SMTP_USUARIO or None,
            password=settings.CORREO_SMTP_CLAVE or None, use_tls=settings.CORREO_SMTP_TLS, timeout=20)
    return None


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def enviar_correo_portal(self, destinatario, asunto, texto, html=''):
    try:
        mensaje = EmailMultiAlternatives(asunto, texto, settings.PORTAL_REMITENTE, [destinatario],
                                         connection=_conexion())
        if html:
            mensaje.attach_alternative(html, 'text/html')
        mensaje.send()
    except Exception as exc:  # SMTP caído: reintenta
        logger.warning("No se pudo enviar el correo del portal a %s: %s", destinatario, exc)
        raise self.retry(exc=exc)


@shared_task
def avisar_muestras_recibidas(recepcion_id):
    """Un momento después de guardar la recepción (ya con todas sus muestras)."""
    from .avisos import aviso_muestras_recibidas
    return aviso_muestras_recibidas(recepcion_id)


@shared_task
def avisar_informe_listo(informe_id):
    from proyectos.models import InformeFinal
    from .avisos import aviso_informe_listo
    informe = InformeFinal.objects.select_related('solicitud__cotizacion').filter(pk=informe_id).first()
    return aviso_informe_listo(informe) if informe else 0
