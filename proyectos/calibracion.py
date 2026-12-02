"""Corrección de temperatura y humedad por el certificado del termohigrómetro.

Regla (HU-LIMS-51, REQ-LIMS-R06 a R08): cada sensor tiene tres puntos del
certificado (lectura del equipo X, corrección C). El valor convencional es
Y = X + C. A y B salen de la regresión lineal de los puntos (igual que
PENDIENTE e INTERSECCION.EJE de Excel), y la lectura corregida es Y = A·X + B.

Sin dependencias de Django: se puede probar con unittest.
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class Punto:
    lectura: Decimal   # X: lo que marca el equipo en el certificado
    correccion: Decimal  # C: corrección del certificado

    @property
    def convencional(self):
        return self.lectura + self.correccion


@dataclass(frozen=True)
class Ajuste:
    a: Decimal  # pendiente
    b: Decimal  # intercepto

    def corregir(self, lectura):
        """Lectura corregida, Y = A·X + B. Sin redondear (el informe redondea)."""
        return self.a * Decimal(str(lectura)) + self.b


class CertificadoInsuficiente(ValueError):
    pass


def ajustar(puntos):
    """Regresión lineal por mínimos cuadrados: X = lectura, Y = convencional.

    Equivale a PENDIENTE(Y; X) e INTERSECCION.EJE(Y; X) de Excel.
    Exige al menos dos puntos con lecturas distintas.
    """
    puntos = list(puntos)
    if len(puntos) < 2:
        raise CertificadoInsuficiente("Hacen falta al menos 2 puntos de calibración.")
    xs = [Decimal(str(p.lectura)) for p in puntos]
    ys = [p.convencional for p in puntos]
    n = Decimal(len(puntos))
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        raise CertificadoInsuficiente("Todas las lecturas del certificado son iguales.")
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    a = sxy / sxx
    b = my - a * mx
    return Ajuste(a=a, b=b)


def redondear(valor, decimales=2):
    cuanto = Decimal(1).scaleb(-decimales)
    return Decimal(str(valor)).quantize(cuanto, rounding=ROUND_HALF_UP)
