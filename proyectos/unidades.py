"""Unidades de carga y de f'c (HU-LIMS-56 CA-56.2, HU-LIMS-57 CA-57.4). Sin dependencias de Django."""
from decimal import ROUND_HALF_UP, Decimal

# Valor de 1 unidad expresado en kN. [Propuesto]: las unidades que pueden traer las prensas.
KN_POR_UNIDAD = {
    'kN': Decimal('1'),
    'kgf': Decimal('0.00980665'),
    'tf': Decimal('9.80665'),
    'lbf': Decimal('0.00444822'),
}
UNIDADES_CARGA = [(u, u) for u in KN_POR_UNIDAD]

KGCM2_POR_MPA = Decimal('10.1972')  # misma constante del cálculo de resistencia


def carga_a_kn(valor, unidad):
    """Carga leída en `unidad` → kN con 2 decimales (como se guarda)."""
    if unidad not in KN_POR_UNIDAD:
        raise ValueError(f"Unidad de carga desconocida: {unidad}")
    return (Decimal(str(valor)) * KN_POR_UNIDAD[unidad]).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def fc_en_unidad(fc_kgcm2, unidad):
    """(valor, texto de unidad) del f'c en la unidad en que lo dio el cliente."""
    if fc_kgcm2 is None:
        return None, ''
    if unidad == 'mpa':
        return (Decimal(str(fc_kgcm2)) / KGCM2_POR_MPA).quantize(Decimal('1'), rounding=ROUND_HALF_UP), 'MPa'
    return Decimal(str(fc_kgcm2)).quantize(Decimal('1'), rounding=ROUND_HALF_UP), 'kg/cm²'


def porcentaje_en_unidad(resistencia_kgcm2, resistencia_mpa, fc_kgcm2, unidad):
    """% de f'c entero, calculado en la misma unidad en que se imprime el f'c (CA-57.4, corrige E-07)."""
    if fc_kgcm2 is None or not Decimal(str(fc_kgcm2)):
        return None
    if unidad == 'mpa':
        fc, _ = fc_en_unidad(fc_kgcm2, 'mpa')
        if resistencia_mpa is None or not fc:
            return None
        return int((Decimal(str(resistencia_mpa)) / fc * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    if resistencia_kgcm2 is None:
        return None
    return int((Decimal(str(resistencia_kgcm2)) / Decimal(str(fc_kgcm2)) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
