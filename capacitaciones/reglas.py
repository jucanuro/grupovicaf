"""Reglas de evaluación del piloto aprobado por RR. HH. (worker/security.js), en Python y en el servidor.

- Ventana: abre el mismo día del mes siguiente a la ejecución (o a la recuperación), ajustado al último día si el
  mes es más corto, y dura `dias` calendario inclusivos. Fecha civil de Lima.
- Nota sobre 5 = peso% × promedio de reacción + (100 − peso)% × (5 × aciertos / 10), a dos decimales (mitad hacia
  arriba, como Math.round). Eficaz desde el umbral inclusive.
"""
import calendar
import unicodedata
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

PREGUNTAS = 10
MAX_OPCIONES = 6   # alternativas por pregunta (el piloto agrega con «+ Opción»)
CRITERIOS_REACCION = [
    ('claridad', 'Claridad del contenido'),
    ('utilidad', 'Utilidad para mi trabajo'),
    ('dominio', 'Dominio del facilitador'),
    ('tiempo', 'Manejo del tiempo'),
    ('materiales', 'Materiales'),
]
ESCALA = [(1, 'Nada satisfecho'), (2, 'Poco satisfecho'), (3, 'Satisfecho'), (4, 'Bastante satisfecho'),
          (5, 'Muy satisfecho')]


def hoy():
    """Fecha civil de Lima (TIME_ZONE del proyecto)."""
    return timezone.localdate()


def sumar_meses(fecha, meses):
    total = fecha.month - 1 + meses
    anio, mes = fecha.year + total // 12, total % 12 + 1
    return date(anio, mes, min(fecha.day, calendar.monthrange(anio, mes)[1]))


def ventana(base, *, meses=1, dias=5, desde=None):
    """(inicio, fin) de la ventana del examen. `desde` = reapertura o ampliación aprobada."""
    inicio = sumar_meses(base, meses)
    if desde and desde > inicio:
        inicio = desde
    return inicio, inicio + timedelta(days=dias - 1)


def nota(reaccion, aciertos, peso_reaccion=20):
    promedio = Decimal(sum(reaccion)) / Decimal(len(reaccion))
    conocimiento = Decimal(5) * Decimal(aciertos) / Decimal(PREGUNTAS)
    peso = Decimal(peso_reaccion)
    valor = (peso * promedio + (Decimal(100) - peso) * conocimiento) / Decimal(100)
    return valor.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def normalizar(texto):
    """Respuesta corta: Unicode NFC, espacios colapsados, sin mayúsculas."""
    return ' '.join(unicodedata.normalize('NFC', texto or '').split()).lower()
