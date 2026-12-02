"""Edad de la probeta (HU-LIMS-50, REQ-LIMS-R02 a R05, DP-27 A).

Edad = fecha-hora de ensayo − fecha-hora de moldeo.
- 3 días o más: días enteros (horas «-»).
- Menos de 3 días: horas enteras (días «-»). Exige hora de moldeo y de ensayo.

Sin dependencias de Django: se prueba con unittest.
"""
import datetime
from dataclasses import dataclass
from typing import Optional

DIAS_LIMITE_HORAS = 3


class HorasRequeridas(ValueError):
    """Edad menor a 3 días sin hora de moldeo o de ensayo."""


@dataclass(frozen=True)
class Edad:
    dias: Optional[int]   # None si la edad es menor a 3 días
    horas: Optional[int]  # None si la edad es de 3 días o más

    @property
    def texto(self):
        if self.horas is not None:
            return f"{self.horas} h"
        return f"{self.dias} d"


def exige_hora_moldeo(edad_solicitada_dias):
    """REQ-LIMS-R02: si la edad solicitada es menor a 3 días, se pide la hora de moldeo."""
    return edad_solicitada_dias is not None and edad_solicitada_dias < DIAS_LIMITE_HORAS


def calcular_edad(fecha_moldeo, hora_moldeo, fecha_ensayo, hora_ensayo):
    """Devuelve Edad, o None si falta la fecha de moldeo o de ensayo.

    Lanza HorasRequeridas si la edad es menor a 3 días y falta alguna hora.
    """
    if fecha_moldeo is None or fecha_ensayo is None:
        return None
    if fecha_ensayo < fecha_moldeo:
        raise ValueError("La fecha de ensayo es anterior a la de moldeo.")

    if hora_moldeo is None or hora_ensayo is None:
        if (fecha_ensayo - fecha_moldeo).days < DIAS_LIMITE_HORAS:
            raise HorasRequeridas(
                "La edad es menor a 3 días: hacen falta la hora de moldeo y la hora de ensayo."
            )
        return Edad(dias=(fecha_ensayo - fecha_moldeo).days, horas=None)

    inicio = datetime.datetime.combine(fecha_moldeo, hora_moldeo)
    fin = datetime.datetime.combine(fecha_ensayo, hora_ensayo)
    if fin < inicio:
        raise ValueError("El ensayo es anterior al moldeo.")
    diferencia = fin - inicio
    if diferencia >= datetime.timedelta(days=DIAS_LIMITE_HORAS):
        return Edad(dias=diferencia.days, horas=None)
    return Edad(dias=None, horas=int(diferencia.total_seconds() // 3600))


# CA-58.1 (ASTM 8.3, INS-001 tabla 03): (edad nominal en horas, tolerancia en horas).
TOLERANCIAS = [(24, 0.5), (72, 2), (168, 6), (672, 20), (2160, 48)]


def aviso_tolerancia(edad_solicitada_dias, fecha_moldeo, hora_moldeo, fecha_ensayo, hora_ensayo):
    """Texto de aviso si la edad real queda fuera de la tolerancia, o '' si cumple o no se puede medir.

    Solo se mide con fecha y hora de moldeo y de ensayo. Otras edades: ± 2 %.
    """
    if None in (edad_solicitada_dias, fecha_moldeo, hora_moldeo, fecha_ensayo, hora_ensayo):
        return ''
    inicio = datetime.datetime.combine(fecha_moldeo, hora_moldeo)
    fin = datetime.datetime.combine(fecha_ensayo, hora_ensayo)
    real_h = (fin - inicio).total_seconds() / 3600
    nominal_h = edad_solicitada_dias * 24
    tol = next((t for n, t in TOLERANCIAS if n == nominal_h), nominal_h * 0.02)
    if abs(real_h - nominal_h) <= tol:
        return ''
    return (f"La edad real ({real_h:.1f} h) está fuera de la tolerancia de la edad solicitada "
            f"({nominal_h} h ± {tol:g} h).")
