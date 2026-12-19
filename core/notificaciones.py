"""Avisos de la campana del LIMS (cabecera, `templates/cabecera_base.html`).

No hay una tabla de notificaciones: cada aviso es un conteo en vivo de lo que
el usuario tiene pendiente según sus permisos (lo mismo que vería entrando a
cada lista). Así no hay nada que marcar como leído y el aviso desaparece solo
cuando la tarea se hace. La campana los pide a `/notificaciones/` al cargar la
página (sin frenar el render) y muestra el punto rojo solo si hay alguno.
"""
from datetime import timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from trabajadores.permissions import trabajador_tiene_permiso, ve_todos_los_ensayos


def _aviso(clave, cantidad, titulo, detalle, url, icono, tono):
    return {
        'clave': clave,
        'cantidad': cantidad,
        'titulo': titulo,
        'detalle': detalle,
        'url': url,
        'icono': icono,
        'tono': tono,
    }


def _cotizaciones_pendientes(user):
    from servicios.models import Cotizacion

    n = Cotizacion.objects.filter(estado='Pendiente', es_plantilla=False).count()
    if not n:
        return None
    return _aviso(
        'cotizaciones_pendientes', n,
        'Cotizaciones pendientes de revisión',
        'Revisa y envía al cliente.',
        reverse('servicios:lista_cotizaciones') + '?estado=Pendiente',
        'file-signature', 'emerald',
    )


def _solicitudes_web(user):
    from web_contacto.models import SolicitudCotizacionWeb

    n = SolicitudCotizacionWeb.objects.filter(cotizacion__isnull=True).count()
    if not n:
        return None
    return _aviso(
        'solicitudes_web', n,
        'Solicitudes de cotización desde la web',
        'Pedidos del formulario público sin atender.',
        reverse('servicios:lista_solicitudes_web'),
        'globe', 'sky',
    )


def _proyectos_vencidos(user):
    from proyectos.models import Proyecto

    n = Proyecto.objects.filter(
        fecha_entrega_estimada__lt=timezone.localdate(),
    ).exclude(estado__in=['FINALIZADO', 'CANCELADO']).count()
    if not n:
        return None
    return _aviso(
        'proyectos_vencidos', n,
        'Proyectos con entrega vencida',
        'Pasó su fecha de entrega estimada.',
        reverse('proyectos:lista_proyectos_pendientes'),
        'alarm-clock', 'rose',
    )


def _ensayos_por_registrar(user):
    from proyectos.models import DetalleSolicitudEnsayo, ResultadoEnsayo

    qs = DetalleSolicitudEnsayo.objects.exclude(
        resultado__estado__in=ResultadoEnsayo.ESTADOS_CERRADOS,
    )
    if not ve_todos_los_ensayos(user):
        qs = qs.filter(tecnico_asignado__user=user)
    n = qs.count()
    if not n:
        return None
    return _aviso(
        'ensayos_por_registrar', n,
        'Ensayos por registrar',
        'Líneas de ensayo sin resultado terminado.',
        reverse('proyectos:mis_ensayos_compresion'),
        'flask-conical', 'orange',
    )


def _resultados_por_revisar(user):
    from proyectos.models import ResultadoEnsayo

    n = ResultadoEnsayo.objects.filter(estado=ResultadoEnsayo.ESTADO_TERMINADO) \
        .values('detalle__solicitud').distinct().count()
    if not n:
        return None
    return _aviso(
        'resultados_por_revisar', n,
        'Solicitudes con resultados por revisar',
        'Resultados terminados esperando aprobación.',
        reverse('proyectos:revision_compresion_lista'),
        'clipboard-check', 'violet',
    )


def _actividades_hoy(user):
    from actividades.models import CalendarioActividad

    inicio = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    fin = inicio + timedelta(days=1)
    n = CalendarioActividad.objects.filter(
        Q(creado_por=user) | Q(participantes__trabajador__user=user),
        fecha_inicio__lt=fin,
        fecha_fin__gte=inicio,
    ).exclude(estado__in=['COMPLETADA', 'CANCELADA']).distinct().count()
    if not n:
        return None
    return _aviso(
        'actividades_hoy', n,
        'Actividades para hoy',
        'Tus actividades del calendario de hoy.',
        reverse('actividades:calendario_dashboard'),
        'calendar-days', 'amber',
    )


def _equipos_por_vencer(user):
    """Calibración, verificación o mantenimiento vencido o en los próximos 7 días (HU-LIMS-71)."""
    from proyectos.equipos import vencimientos

    filas = vencimientos(hasta_dias=7)
    equipos = {f[0].pk for f in filas}
    if not equipos:
        return None
    vencidos = sum(1 for f in filas if f[4] < 0)
    return _aviso(
        'equipos_por_vencer', len(equipos),
        'Equipos con calibración o mantenimiento por vencer',
        f'{vencidos} fecha(s) ya vencida(s).' if vencidos else 'Vence en los próximos 7 días.',
        reverse('proyectos:programa_equipos'),
        'gauge', 'amber',
    )


def _calidad_pendiente(user):
    """No conformidades abiertas y quejas sin cerrar (HU-LIMS-72/73)."""
    from calidad.models import NoConformidad, Queja

    n_nc = NoConformidad.objects.exclude(estado=NoConformidad.ESTADO_CERRADA).count()
    n_q = Queja.objects.exclude(estado=Queja.ESTADO_CERRADA).count()
    if not (n_nc or n_q):
        return None
    return _aviso(
        'calidad_pendiente', n_nc + n_q,
        'No conformidades y quejas abiertas',
        f'{n_nc} no conformidad(es) · {n_q} queja(s).',
        reverse('calidad:inicio') + ('?vista=quejas' if n_q and not n_nc else ''),
        'shield-alert', 'rose',
    )


# (permiso que hace falta, función que arma el aviso)
_FUENTES = (
    ('cotizaciones.ver', _cotizaciones_pendientes),
    ('cotizaciones.ver', _solicitudes_web),
    ('proyectos.ver', _proyectos_vencidos),
    ('ensayos.registrar', _ensayos_por_registrar),
    ('informes.aprobar', _resultados_por_revisar),
    ('calendario.ver', _actividades_hoy),
    ('equipos.ver', _equipos_por_vencer),
    ('calidad.gestionar', _calidad_pendiente),
)


def avisos_de(user):
    """Lista de avisos con cantidad > 0 que el usuario puede ver."""
    avisos = []
    for permiso, fuente in _FUENTES:
        if not trabajador_tiene_permiso(user, permiso):
            continue
        aviso = fuente(user)
        if aviso:
            avisos.append(aviso)
    return avisos
