"""Corrección de T y HR con el certificado del termohigrómetro (HU-LIMS-51,
REQ-LIMS-R06 a R08 y R10).

Forma de los datos del certificado (CertificadoCalibracion.datos, tipo TMG):
    {"temperatura": [{"lectura": "19.5", "correccion": "-0.08"}, ... x3],
     "humedad":     [{"lectura": "75.0", "correccion": "0.30"}, ... x3]}

Sin dependencias de Django: se prueba con unittest.
"""
from decimal import Decimal

from .calibracion import CertificadoInsuficiente, Punto, ajustar, redondear


class SinCertificado(ValueError):
    """REQ-LIMS-R10: el termohigrómetro no tiene puntos de calibración vigentes."""


def puntos_de(lista):
    return [
        Punto(Decimal(str(p['lectura'])), Decimal(str(p['correccion'])))
        for p in (lista or [])
    ]


def ajustes_ambiente(datos):
    """(ajuste de T, ajuste de HR) a partir de los datos del certificado."""
    try:
        return (
            ajustar(puntos_de(datos.get('temperatura'))),
            ajustar(puntos_de(datos.get('humedad'))),
        )
    except (CertificadoInsuficiente, KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise SinCertificado(
            "El termohigrómetro no tiene puntos de calibración válidos para T y HR."
        ) from exc


def corregir_ambiente(ajuste_t, ajuste_hr, temperatura, humedad):
    """(T corregida, HR corregida) con 2 decimales, como en el FOR-039."""
    return (
        redondear(ajuste_t.corregir(temperatura), 2),
        redondear(ajuste_hr.corregir(humedad), 2),
    )


def prensa_de(datos):
    """CertificadoPrensa de incertidumbre.py a partir de los datos del certificado (R11)."""
    from .incertidumbre import CertificadoPrensa
    try:
        tabla = tuple(sorted((float(f['carga_kn']), float(f['u_pct'])) for f in datos['tabla']))
        if len(tabla) < 2:
            raise ValueError("tabla corta")
        return CertificadoPrensa(tabla=tabla, resolucion_kn=float(datos['resolucion_kn']))
    except (KeyError, TypeError, ValueError) as exc:
        raise SinCertificado("El certificado de la prensa no tiene una tabla válida.") from exc


def vernier_de(datos):
    """CertificadoVernier de incertidumbre.py a partir de los datos del certificado (R12)."""
    from .incertidumbre import CertificadoVernier
    try:
        return CertificadoVernier(
            x=float(datos['x']), a=float(datos['a']), y=float(datos['y']), b=float(datos['b']),
            c=float(datos['c']), d=float(datos['d']), k=float(datos['k']),
            resolucion_mm=float(datos['resolucion_mm']),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise SinCertificado("El certificado del vernier no tiene los coeficientes completos.") from exc
