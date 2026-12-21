"""Correos de capacitaciones por Celery (regla 7) y barrido diario de ventanas (beat)."""
import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone

logger = logging.getLogger(__name__)


def _conexion():
    from portal_clientes.tasks import _conexion as conexion_ses
    return conexion_ses()


def _enviar(destinatario, asunto, plantilla, contexto):
    contexto = {**contexto, 'base_url': base_url()}
    texto = render_to_string(f'capacitaciones/correo/{plantilla}.txt', contexto)
    html = render_to_string(f'capacitaciones/correo/{plantilla}.html', contexto)
    responder = [settings.CAPACITACIONES_RESPONDER_A] if settings.CAPACITACIONES_RESPONDER_A else None
    mensaje = EmailMultiAlternatives(asunto, texto, settings.CAPACITACIONES_REMITENTE, [destinatario],
                                     reply_to=responder, connection=_conexion())
    mensaje.attach_alternative(html, 'text/html')
    mensaje.send()


def base_url():
    return settings.CAPACITACIONES_BASE_URL or f'http://{settings.CAPACITACIONES_HOST}:8000'


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def enviar_codigo(self, destinatario, nombre, codigo):
    try:
        _enviar(destinatario, f'{codigo} es tu código de acceso a Capacitaciones VICAF', 'codigo',
                {'nombre': nombre, 'codigo': codigo, 'minutos': settings.CAPACITACIONES_CODIGO_MINUTOS})
    except Exception as exc:
        logger.warning('No se pudo enviar el código de capacitaciones a %s: %s', destinatario, exc)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=120)
def enviar_aviso(self, aviso_id):
    from .models import Aviso
    aviso = Aviso.objects.select_related('perfil__trabajador', 'capacitacion').filter(pk=aviso_id).first()
    if aviso is None or aviso.correo_estado == Aviso.ENVIADO:
        return
    try:
        _enviar(aviso.perfil.correo_acceso, aviso.titulo, 'aviso', {'aviso': aviso, 'nombre': aviso.perfil.nombre})
    except Exception as exc:
        aviso.correo_error = str(exc)[:300]
        if self.request.retries >= self.max_retries:
            aviso.correo_estado = Aviso.FALLIDO
            aviso.save(update_fields=['correo_estado', 'correo_error'])
            logger.warning('Aviso de capacitaciones %s sin enviar: %s', aviso_id, exc)
            return
        aviso.save(update_fields=['correo_error'])
        raise self.retry(exc=exc)
    aviso.correo_estado = Aviso.ENVIADO
    aviso.correo_enviado_en = timezone.now()
    aviso.correo_error = ''
    aviso.save(update_fields=['correo_estado', 'correo_enviado_en', 'correo_error'])


@shared_task
def barrido_diario():
    """Examen abierto, recordatorio y vencido según la ventana de cada persona (deduplicado)."""
    from .operaciones import avisar_ventanas
    return avisar_ventanas()
