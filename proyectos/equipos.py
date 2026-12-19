"""Equipos del laboratorio: hoja de vida y programa de calibración (HU-LIMS-71).

- Cada verificación o mantenimiento conforme corre la próxima fecha según la frecuencia del equipo.
- Una verificación o mantenimiento no conforme deja el equipo «fuera de servicio» y abre una
  no conformidad (HU-LIMS-72).
- Los avisos salen 30, 15, 7 y 1 día antes y el mismo día (tarea diaria de Celery) y en la campana.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Equipo, EventoEquipo, _sumar_meses

DIAS_AVISO = 30
DIAS_QUE_AVISAN = (30, 15, 7, 1, 0)


@transaction.atomic
def registrar_evento(equipo, evento, perfil):
    """Guarda el evento y actualiza el equipo. Devuelve la NC abierta, si hubo."""
    evento.equipo = equipo
    evento.registrado_por = perfil
    evento.save()
    campos = []
    no_conforme = evento.resultado == EventoEquipo.RESULTADO_NO_CONFORME
    if evento.tipo == EventoEquipo.TIPO_VERIFICACION and not no_conforme and equipo.frecuencia_verificacion_meses:
        equipo.proxima_verificacion = _sumar_meses(evento.fecha, equipo.frecuencia_verificacion_meses)
        campos.append('proxima_verificacion')
    if evento.tipo == EventoEquipo.TIPO_MANTENIMIENTO and not no_conforme and equipo.frecuencia_mantenimiento_meses:
        equipo.proximo_mantenimiento = _sumar_meses(evento.fecha, equipo.frecuencia_mantenimiento_meses)
        campos.append('proximo_mantenimiento')
    if evento.tipo == EventoEquipo.TIPO_ESTADO and evento.estado_nuevo:
        equipo.estado = evento.estado_nuevo
        campos.append('estado')
    nc = None
    if no_conforme:
        equipo.estado = Equipo.ESTADO_FUERA
        campos.append('estado')
        from calidad.servicios import abrir_nc
        nc = abrir_nc(
            origen='equipo', perfil=perfil, equipo=equipo,
            descripcion=(f"{evento.get_tipo_display()} no conforme del equipo {equipo.codigo} · {equipo.nombre} "
                         f"el {evento.fecha:%d/%m/%Y}. {evento.descripcion}").strip(),
        )
    if campos:
        equipo.save(update_fields=sorted(set(campos)))
    return nc


def vencimientos(hasta_dias=DIAS_AVISO, hoy=None):
    """[(equipo, clave, etiqueta, fecha, días)] de lo vencido o por vencer en `hasta_dias`, lo más urgente primero."""
    hoy = hoy or timezone.localdate()
    limite = hoy + timedelta(days=hasta_dias)
    filas = []
    for e in Equipo.objects.filter(activo=True).select_related('responsable__user'):
        for clave, etiqueta, fecha in e.proximas_fechas():
            if fecha <= limite:
                filas.append((e, clave, etiqueta, fecha, (fecha - hoy).days))
    return sorted(filas, key=lambda f: f[3])


def programa_anual(anio):
    """{mes (1-12): [(equipo, etiqueta, fecha)]} de las fechas programadas en `anio`."""
    meses = {m: [] for m in range(1, 13)}
    for e in Equipo.objects.filter(activo=True).order_by('codigo'):
        frecuencias = {
            'calibracion': e.frecuencia_calibracion_meses,
            'verificacion': e.frecuencia_verificacion_meses,
            'mantenimiento': e.frecuencia_mantenimiento_meses,
        }
        for clave, etiqueta, fecha in e.proximas_fechas():
            # La próxima fecha y, con frecuencia, las siguientes del mismo año.
            for _ in range(24):
                if fecha.year > anio:
                    break
                if fecha.year == anio:
                    meses[fecha.month].append((e, etiqueta, fecha))
                if not frecuencias[clave]:
                    break
                fecha = _sumar_meses(fecha, frecuencias[clave])
    for lista in meses.values():
        lista.sort(key=lambda f: f[2])
    return meses
