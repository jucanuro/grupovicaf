"""«Resultados de ensayo» / Mis ensayos (HU-LIMS-43, HU-APP-30): la lista que comparten la web y la app.

[Decisión Gerente 2026-12-10] Salió de `views_compresion.mis_ensayos_compresion` para que la app
(`api/programa.py`) muestre lo mismo: pestañas Pendientes / Terminados con su conteo, pendientes por
fecha de entrega y terminados por el día en que se terminaron (más recientes primero), «En curso»,
«Por revisar» para quien aprueba (salvo lo suyo) y el técnico solo ve lo suyo.
"""
from django.db.models import Count, Q
from django.utils import timezone

from trabajadores.models import TrabajadorProfile
from trabajadores.permissions import trabajador_tiene_permiso, ve_todos_los_ensayos

from .models import DetalleSolicitudEnsayo, FotoEnsayo, ResultadoEnsayo

LIMITE = 200


def detalles_visibles(user):
    qs = DetalleSolicitudEnsayo.objects.all()
    if not ve_todos_los_ensayos(user):
        qs = qs.filter(tecnico_asignado__user=user)
    return qs


def _perfil(user):
    try:
        return user.trabajadorprofile
    except TrabajadorProfile.DoesNotExist:
        return None


def _ensayo_de(detalle):
    try:
        return detalle.resultado
    except ResultadoEnsayo.DoesNotExist:
        return None


def listar(user, vista='pendientes', filtro_recepcion=''):
    """Devuelve un dict con `detalles` (anotados), conteos, `vista` y `filtro_recepcion` normalizados."""
    vista = 'terminados' if vista == 'terminados' else 'pendientes'
    base = detalles_visibles(user)
    if str(filtro_recepcion).isdigit():
        base = base.filter(muestra__recepcion_id=int(filtro_recepcion))
    else:
        filtro_recepcion = ''
    terminado = Q(resultado__estado__in=ResultadoEnsayo.ESTADOS_CERRADOS)
    n_terminados = base.filter(terminado).count()
    n_pendientes = base.exclude(terminado).count()
    detalles = (
        base.select_related('muestra', 'solicitud', 'resultado', 'tecnico_asignado')
        .annotate(n_fotos=Count('resultado__fotos'))
    )
    if vista == 'terminados':
        detalles = detalles.filter(terminado).order_by('-resultado__terminado_en', '-fecha_entrega_programada', 'muestra__codigo_laboratorio')
    else:
        detalles = detalles.exclude(terminado).order_by('fecha_entrega_programada', 'muestra__codigo_laboratorio')

    detalles = list(detalles.select_related('servicio_cotizado__servicio')[:LIMITE])
    puede_revisar = trabajador_tiene_permiso(user, 'informes.aprobar')
    perfil_actual = _perfil(user)
    for d in detalles:
        e = _ensayo_de(d)
        d.plantilla = e.plantilla if e else ResultadoEnsayo.plantilla_para(d)
        d.total_fotos = FotoEnsayo.total_requerido(d.plantilla)
        # «En curso»: ya hay algo guardado (también por el guardado automático) y falta terminar.
        d.en_curso = bool(e and not e.terminado and not e.observacion_revision)
        # Quien aprueba abre un ensayo terminado en la pantalla de revisión (marcar y devolver), salvo el suyo.
        d.por_revisar = bool(
            puede_revisar and e and e.estado == ResultadoEnsayo.ESTADO_TERMINADO
            and not (perfil_actual and e.tecnico_id == perfil_actual.pk))
        # Pendientes se agrupan por fecha de entrega; los terminados, por el día en que se terminaron.
        d.fecha_grupo = d.fecha_entrega_programada
        if vista == 'terminados' and e and e.terminado_en:
            d.fecha_grupo = timezone.localtime(e.terminado_en).date()
    en_curso = [d for d in detalles if d.en_curso] if vista != 'terminados' else []
    return {
        'detalles': detalles,
        'en_curso': en_curso,
        'n_en_curso': len(en_curso),
        'n_pendientes': n_pendientes,
        'n_terminados': n_terminados,
        'filtro_recepcion': filtro_recepcion,
        'vista': vista,
    }


def estado_visible(d, hoy):
    """La etiqueta de la fila, en el mismo orden que la plantilla web."""
    e = _ensayo_de(d)
    if d.por_revisar:
        return 'por_revisar', 'Por revisar'
    if e and e.terminado:
        return ('aprobado', 'Aprobado') if e.aprobado else ('terminado', 'Terminado')
    if e and e.observacion_revision:
        return 'devuelta', 'Devuelta'
    if d.en_curso:
        return 'en_curso', 'En curso · Continuar'
    if d.fecha_entrega_programada and d.fecha_entrega_programada < hoy:
        return 'atrasado', 'Atrasado'
    return 'pendiente', 'Pendiente'
