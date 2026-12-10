"""«Medir y pesar todas»: reglas compartidas por el LIMS web y la API de la app (HU-LIMS-24/26, HU-APP-32).

[Decisión Gerente 2026-12-10] Como con las recepciones y las solicitudes, la lógica salió de
`views_compresion._autoguardar_medidas` / `_medidas_en_lote` para que la web y la app (`api/programa.py`)
usen la misma: mismos rangos, misma fecha mínima (la recepción más reciente del lote), no se crean
resultados vacíos, no se toca lo terminado y cada corrección queda en la trazabilidad.

`datos` es request.POST o un MultiValueDict de la API con los nombres del formulario web:
`fecha_ensayo` y `<campo>-<detalle_id>` (masa_g, d1, d2, l1, l2, l3).
"""
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from . import trazabilidad
from .models import ResultadoEnsayo

CAMPOS_MEDIDAS_LOTE = ['masa_g', 'd1', 'd2', 'l1', 'l2', 'l3']

# Rangos de captura razonables (mm, g, kN): evitan un 1020 por 102,0.
RANGOS_MEDIDAS = {
    'masa_g': (Decimal('100'), Decimal('50000')),
    'd1': (Decimal('20'), Decimal('400')),
    'd2': (Decimal('20'), Decimal('400')),
    'l1': (Decimal('20'), Decimal('800')),
    'l2': (Decimal('20'), Decimal('800')),
    'l3': (Decimal('20'), Decimal('800')),
    'carga_kn': (Decimal('0.1'), Decimal('5000')),
}


def etiquetas():
    return {f.name: str(f.verbose_name) for f in ResultadoEnsayo._meta.fields}


def leer_decimal(texto, etiqueta, rango):
    """Decimal del formulario (acepta coma) o None si está vacío. ValueError si no vale."""
    texto = (texto or '').strip().replace(',', '.')
    if not texto:
        return None
    try:
        valor = Decimal(texto)
    except InvalidOperation:
        raise ValueError(f"{etiqueta}: «{texto}» no es un número.")
    if not valor.is_finite():
        raise ValueError(f"{etiqueta}: «{texto}» no es un número.")
    minimo, maximo = rango
    if not (minimo <= valor <= maximo):
        raise ValueError(f"{etiqueta} debe estar entre {minimo} y {maximo}.")
    return valor


def fecha_minima(detalle):
    recepcion = detalle.solicitud.recepcion
    if recepcion and recepcion.fecha_recepcion:
        return timezone.localtime(recepcion.fecha_recepcion).date()
    return None


def leer_fecha_ensayo(texto_fecha, detalle):
    """(fecha o None, error o None) de ``fecha_ensayo``: no futura ni anterior a la recepción."""
    texto_fecha = (texto_fecha or '').strip()
    if not texto_fecha:
        return None, None
    try:
        fecha = date.fromisoformat(texto_fecha)
    except ValueError:
        return None, "La fecha de ensayo no es válida."
    if fecha > timezone.localdate():
        return None, "La fecha de ensayo no puede ser futura."
    minima = fecha_minima(detalle)
    if minima and fecha < minima:
        return None, f"La fecha de ensayo no puede ser anterior a la recepción ({minima:%d/%m/%Y})."
    return fecha, None


def _fecha_del_lote(datos, lineas):
    # La fecha no puede ser anterior a la recepción más reciente del lote.
    referencia = max(lineas, key=lambda d: fecha_minima(d) or date.min)
    return leer_fecha_ensayo(datos.get('fecha_ensayo'), referencia)


def autoguardar(user, lineas, datos):
    """Guarda en silencio lo ya escrito, probeta por probeta (HU-LIMS-26). Devuelve la lista de omitidos.

    Lo inválido se salta y se avisa; no se crean resultados vacíos ni se toca lo terminado.
    `lineas` llevan `ensayo` anotado (el ResultadoEnsayo o None).
    """
    nombres = etiquetas()
    omitidos = []
    fecha, error = _fecha_del_lote(datos, lineas)
    if error:
        omitidos.append(error)
        fecha = None
    solicitudes = {}
    with transaction.atomic():
        for d in lineas:
            if d.ensayo is not None and d.ensayo.terminado:
                continue
            valores = {}
            for campo in CAMPOS_MEDIDAS_LOTE:
                clave = f'{campo}-{d.pk}'
                if clave not in datos:
                    continue
                try:
                    valores[campo] = leer_decimal(datos.get(clave), nombres[campo], RANGOS_MEDIDAS[campo])
                except ValueError as exc:
                    omitidos.append(f"{d.muestra.codigo_laboratorio}: {exc}")
            if not valores:
                continue
            ensayo = d.ensayo
            if ensayo is None:
                if all(v is None for v in valores.values()):
                    continue  # nada escrito todavía: no se crea un resultado vacío
                ensayo = ResultadoEnsayo.objects.create(detalle=d, plantilla=ResultadoEnsayo.PLANTILLA_COMPRESION)
                d.ensayo = ensayo
                solicitudes[d.solicitud_id] = d.solicitud
            antes = trazabilidad.instantanea(ensayo, trazabilidad.CAMPOS_RESULTADO)
            for campo, valor in valores.items():
                setattr(ensayo, campo, valor)
            if fecha:
                ensayo.fecha_ensayo = fecha
            ensayo.save(update_fields=[*valores.keys(), 'fecha_ensayo', 'actualizado_en'])
            trazabilidad.anotar_cambios(ensayo, ensayo, antes, trazabilidad.CAMPOS_RESULTADO, user)
        for solicitud in solicitudes.values():
            solicitud.sincronizar_estado()
    return omitidos


def guardar(user, lineas, datos):
    """«Guardar medidas»: valida todo y, si no hay errores, guarda. Devuelve (guardadas, errores)."""
    nombres = etiquetas()
    errores = []
    fecha, error = _fecha_del_lote(datos, lineas)
    if error:
        errores.append(error)
    lecturas = {}
    for d in lineas:
        if d.ensayo is not None and d.ensayo.terminado:
            continue
        valores = {}
        for campo in CAMPOS_MEDIDAS_LOTE:
            try:
                valores[campo] = leer_decimal(datos.get(f'{campo}-{d.pk}'), nombres[campo], RANGOS_MEDIDAS[campo])
            except ValueError as exc:
                errores.append(f"{d.muestra.codigo_laboratorio}: {exc}")
        lecturas[d.pk] = valores
    if errores:
        return 0, errores
    guardadas = 0
    solicitudes = {}
    with transaction.atomic():
        for d in lineas:
            valores = lecturas.get(d.pk)
            if valores is None or not any(v is not None for v in valores.values()):
                continue
            ensayo = d.ensayo or ResultadoEnsayo.objects.create(
                detalle=d, plantilla=ResultadoEnsayo.PLANTILLA_COMPRESION,
            )
            antes = trazabilidad.instantanea(ensayo, trazabilidad.CAMPOS_RESULTADO)
            for campo, valor in valores.items():
                setattr(ensayo, campo, valor)
            if fecha:
                ensayo.fecha_ensayo = fecha
            ensayo.save(update_fields=[*CAMPOS_MEDIDAS_LOTE, 'fecha_ensayo', 'actualizado_en'])
            trazabilidad.anotar_cambios(ensayo, ensayo, antes, trazabilidad.CAMPOS_RESULTADO, user)
            solicitudes[d.solicitud_id] = d.solicitud
            guardadas += 1
        for solicitud in solicitudes.values():
            solicitud.sincronizar_estado()
    return guardadas, []


def fecha_actual(lineas, fecha_inicial=None):
    """La fecha que muestra el formulario: la ya guardada en el lote, la inicial o hoy."""
    fecha = next((d.ensayo.fecha_ensayo for d in lineas if d.ensayo and d.ensayo.fecha_ensayo), None)
    return fecha or fecha_inicial or timezone.localdate()
