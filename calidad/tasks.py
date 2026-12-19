"""Avisos por correo de calidad (HU-LIMS-71, 72 y 73). Todo va a Celery (regla 7)."""
import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

logger = logging.getLogger(__name__)


def _correo_de(perfil):
    if perfil is None:
        return ''
    return (getattr(perfil, 'correo_contacto', '') or getattr(perfil.user, 'email', '') or '').strip()


def _gestores(permiso='calidad.gestionar'):
    """Correos de quienes tienen el permiso (por su rol) y de los superusuarios."""
    from django.contrib.auth.models import User
    from trabajadores.models import TrabajadorProfile
    correos = set()
    for perfil in TrabajadorProfile.objects.filter(rol__permisos__codigo=permiso, user__is_active=True) \
            .select_related('user').distinct():
        correo = _correo_de(perfil)
        if correo:
            correos.add(correo)
    correos.update(e for e in User.objects.filter(is_superuser=True, is_active=True)
                   .exclude(email='').values_list('email', flat=True))
    return sorted(correos)


def _enviar(asunto, cuerpo, destinatarios):
    destinatarios = sorted({d for d in destinatarios if d})
    if not destinatarios:
        logger.info("Aviso sin destinatarios: %s", asunto)
        return 0
    return send_mail(f"[GRUPO VICAF] {asunto}", cuerpo, settings.DEFAULT_FROM_EMAIL, destinatarios,
                     fail_silently=True)


def _url(nombre, *args):
    from django.urls import reverse
    base = getattr(settings, 'LAB_BASE_URL', '') or getattr(settings, 'SITE_URL', '')
    try:
        return f"{base}{reverse(nombre, args=args, urlconf='grupovicaf.urls_lab')}"
    except Exception:
        return ''


@shared_task
def avisar_nc_abierta(nc_id):
    from .models import NoConformidad
    nc = NoConformidad.objects.filter(pk=nc_id).first()
    if nc is None:
        return 0
    return _enviar(f"No conformidad {nc.codigo} abierta",
                   f"Origen: {nc.get_origen_display()}\n\n{nc.descripcion}\n\n{_url('calidad:detalle_nc', nc.pk)}",
                   _gestores())


@shared_task
def avisar_accion_asignada(accion_id):
    from .models import AccionNC
    a = AccionNC.objects.select_related('nc', 'responsable__user').filter(pk=accion_id).first()
    if a is None:
        return 0
    return _enviar(f"Acción asignada en {a.nc.codigo}",
                   f"{a.get_tipo_display()}: {a.descripcion}\nFecha límite: {a.fecha_limite:%d/%m/%Y}\n\n"
                   f"{_url('calidad:detalle_nc', a.nc.pk)}", [_correo_de(a.responsable)])


@shared_task
def avisar_queja_recibida(queja_id):
    from .models import Queja
    q = Queja.objects.select_related('cliente').filter(pk=queja_id).first()
    if q is None:
        return 0
    enviados = _enviar(f"Queja {q.codigo} recibida",
                       f"Cliente: {q.cliente.razon_social}\nCanal: {q.get_canal_display()}\n\n{q.descripcion}\n\n"
                       f"Decide si procede: {_url('calidad:detalle_queja', q.pk)}", _gestores())
    if q.canal == 'portal' and q.correo_contacto:
        # Confirmación al cliente (HU-LIMS-73, criterio 2): sin datos internos.
        _enviar(f"Recibimos su queja {q.codigo}",
                f"Estimado cliente:\n\nRegistramos su queja con el código {q.codigo} el "
                f"{q.fecha_recepcion:%d/%m/%Y}. Le responderemos por este medio.\n\nGrupo VICAF · Cajamarca",
                [q.correo_contacto])
    return enviados


@shared_task
def enviar_respuesta_queja(queja_id):
    from .models import Queja
    q = Queja.objects.filter(pk=queja_id).first()
    if q is None or not q.correo_contacto:
        return 0
    return _enviar(f"Respuesta a su queja {q.codigo}",
                   f"Estimado cliente:\n\n{q.respuesta}\n\nGrupo VICAF · Cajamarca", [q.correo_contacto])


@shared_task
def avisos_diarios_calidad():
    """Celery beat, 07:00 Lima: equipos por vencer, acciones vencidas y quejas con más de 15 días."""
    from proyectos.equipos import DIAS_QUE_AVISAN, vencimientos
    from .models import AccionNC, Queja
    from .servicios import DIAS_QUEJA_ABIERTA

    hoy = timezone.localdate()
    total = 0
    equipos = [f for f in vencimientos(hoy=hoy) if f[4] in DIAS_QUE_AVISAN or (f[4] < 0 and hoy.weekday() == 0)]
    if equipos:
        lineas = [f"- {e.codigo} · {e.nombre}: {etiqueta} {fecha:%d/%m/%Y} "
                  f"({'vencido' if dias < 0 else 'hoy' if dias == 0 else f'en {dias} días'})"
                  for e, _, etiqueta, fecha, dias in equipos]
        responsables = [_correo_de(e.responsable) for e, *_ in equipos]
        total += _enviar(f"{len(equipos)} fecha(s) de equipos por vencer",
                         "Calibración, verificación o mantenimiento:\n\n" + "\n".join(lineas)
                         + f"\n\n{_url('proyectos:programa_equipos')}",
                         responsables + _gestores('equipos.editar'))
    for a in AccionNC.objects.filter(hecha=False, fecha_limite__lt=hoy, nc__cerrada_en__isnull=True) \
            .select_related('nc', 'responsable__user'):
        total += _enviar(f"Acción vencida en {a.nc.codigo}",
                         f"{a.descripcion}\nVenció el {a.fecha_limite:%d/%m/%Y}.\n\n{_url('calidad:detalle_nc', a.nc.pk)}",
                         [_correo_de(a.responsable)] + _gestores())
    viejas = [q for q in Queja.objects.exclude(estado=Queja.ESTADO_CERRADA) if q.dias_abierta(hoy) > DIAS_QUEJA_ABIERTA]
    if viejas:
        total += _enviar(f"{len(viejas)} queja(s) con más de {DIAS_QUEJA_ABIERTA} días abiertas",
                         "\n".join(f"- {q.codigo} · {q.dias_abierta(hoy)} días" for q in viejas), _gestores())
    return total
