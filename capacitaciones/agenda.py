"""Cada capacitación aparece en el calendario del LIMS (Agenda), en el calendario de equipo «Capacitaciones».

Es una actividad del sistema (clase CAPACITACION, `origen_modelo='capacitacion'`): no se edita a mano en la
Agenda, se mueve sola al reprogramar, pasa a «Completada» al registrar la ejecución y a «Cancelada» al cancelar.
Participan el capacitador (responsable) y los convocados (invitados), así que la ven ellos y quien la programó,
según las reglas de visibilidad del calendario (actividades/visibilidad.py).
"""
from datetime import datetime, time, timedelta

from django.utils import timezone

CALENDARIO = 'Capacitaciones'
COLOR = '#d97706'
ORIGEN = 'capacitacion'


def _calendario():
    from actividades.models import CalendarioCategoria
    cal, _ = CalendarioCategoria.objects.get_or_create(
        nombre=CALENDARIO, tipo=CalendarioCategoria.TIPO_EQUIPO,
        defaults={'color': COLOR, 'icono': 'graduation-cap', 'activo': True})
    return cal


def _rango(cap):
    """(inicio, fin, todo_el_dia). Sin hora definida, la actividad ocupa el día (la hora se pone después)."""
    tz = timezone.get_current_timezone()
    if cap.hora_inicio is None:
        inicio = datetime.combine(cap.fecha_programada, time(0, 0))
        return timezone.make_aware(inicio, tz), timezone.make_aware(inicio + timedelta(hours=23, minutes=59), tz), True
    inicio = datetime.combine(cap.fecha_programada, cap.hora_inicio)
    fin = inicio + timedelta(minutes=max(30, round(float(cap.duracion_horas or 1) * 60)))
    return timezone.make_aware(inicio, tz), timezone.make_aware(fin, tz), False


def actividad_de(cap):
    from actividades.models import CalendarioActividad
    return CalendarioActividad.objects.filter(origen_modelo=ORIGEN, origen_id=cap.pk).first()


def sincronizar(cap, actor=None):
    """Crea o actualiza la actividad de la Agenda con la fecha, hora, estado y participantes actuales."""
    from actividades.models import CalendarioActividad, CalendarioParticipante

    from .models import Capacitacion
    from .operaciones import enlace
    from .tasks import base_url
    inicio, fin, todo_el_dia = _rango(cap)
    estado = {Capacitacion.PROGRAMADA: 'PROGRAMADA', Capacitacion.EJECUTADA: 'COMPLETADA',
              Capacitacion.CANCELADA: 'CANCELADA'}[cap.estado]
    datos = {
        'titulo': f'Capacitación: {cap.tema}'[:255],
        'descripcion': (f'{cap.get_clasificacion_display() or "Capacitación"} · {cap.get_tipo_display()} · '
                        f'{cap.duracion_horas:g} h · Capacitador: {cap.nombre_capacitador}\n'
                        f'{base_url()}{enlace("capacitacion", cap.pk)}'),
        'tipo': 'SISTEMA', 'clase': 'CAPACITACION', 'estado': estado, 'categoria': _calendario(),
        'fecha_inicio': inicio, 'fecha_fin': fin, 'todo_el_dia': todo_el_dia, 'es_automatica': True,
        'permite_edicion_manual': False,
    }
    act = actividad_de(cap)
    if act is None:
        act = CalendarioActividad.objects.create(origen_modelo=ORIGEN, origen_id=cap.pk,
                                                 creado_por=actor if getattr(actor, 'pk', None) else None, **datos)
    else:
        for campo, valor in datos.items():
            setattr(act, campo, valor)
        if getattr(actor, 'pk', None):
            act.actualizado_por = actor
        if estado == 'COMPLETADA' and act.fecha_completada is None:
            act.fecha_completada = timezone.now()
        if estado == 'CANCELADA' and act.fecha_cancelada is None:
            act.fecha_cancelada = timezone.now()
        act.save()
    deseados = {}
    for conv in cap.convocatorias.select_related('perfil__trabajador'):
        deseados[conv.perfil.trabajador_id] = 'INVITADO'
    if cap.capacitador_id:
        deseados[cap.capacitador.trabajador_id] = 'RESPONSABLE'
    actuales = {p.trabajador_id: p for p in act.participantes.all()}
    for tid, p in actuales.items():
        if tid not in deseados:
            p.delete()
        elif p.rol != deseados[tid]:
            p.rol = deseados[tid]
            p.save(update_fields=['rol'])
    CalendarioParticipante.objects.bulk_create([
        CalendarioParticipante(actividad=act, trabajador_id=tid, rol=rol)
        for tid, rol in deseados.items() if tid not in actuales])
    return act
