"""Incertidumbre expandida de la resistencia por probeta (FOR-152, HU-LIMS-54).

Replica la hoja Inc.(i) del libro VCF-INF-2026-5160 (ver
proc/referencias/VCF-LIMS_ANALISIS_excel-rotura_v1.md, §7) y aplica las
correcciones de la sección 6-bis de proc/VCF-LIMS_HU_CU_rotura-probetas_v2.md.

Unidades internas: D y L en cm, A en cm², P en kN, resistencia en kN/cm²;
al final se pasa a kg/cm² con 101,97.

Sin dependencias de Django: se prueba con unittest.

Pendientes del laboratorio (⚠ E-09 y E-10): por defecto se usan los mismos
números del Excel (t = 1,84 y redondeo a 2 decimales). Las variantes de la
sección 6-bis (2 cifras significativas, grados de libertad) quedan detrás de
`metodo_estricto=True` hasta que el jefe de laboratorio las confirme.
"""
import math
from dataclasses import dataclass
from decimal import Decimal

from .calibracion import redondear

KG_CM2_POR_KN_CM2 = 101.97
T_STUDENT_68_V1 = 1.84          # tabla G.2, 68,27 %, v = 1 (usada por el Excel)
RESOLUCION_VERNIER_MM = 0.02
RESOLUCION_PRENSA_KN = 0.01

# Tabla de la prensa PRC-001 (certificado 2025-08-13): carga nominal kN → U % (k = 2).
TABLA_PRENSA_PRC_001 = [
    (101, 0.41), (200, 0.23), (300, 0.29), (400, 0.13), (500, 0.096),
    (600, 0.087), (700, 0.082), (800, 0.079), (900, 0.08), (995, 0.077),
]


class FueraDeRangoCalibracion(ValueError):
    """La carga cae fuera de la tabla del certificado (E-03, DP-LIMS-29 A)."""


@dataclass(frozen=True)
class CertificadoPrensa:
    tabla: tuple          # ((kN, U%), ...) ordenada por kN
    resolucion_kn: float = RESOLUCION_PRENSA_KN


@dataclass(frozen=True)
class CertificadoVernier:
    x: float = 11.7       # µm
    a: float = 2
    y: float = 0.01
    b: float = 2
    c: float = 2
    d: float = 0.5
    k: float = 2
    resolucion_mm: float = RESOLUCION_VERNIER_MM


@dataclass(frozen=True)
class Resultado:
    u_repro: float
    u_vernier_cal: float
    u_resol_diam: float
    u_diametro: float
    u_area: float
    u_prensa_cal: float
    u_prensa_res: float
    u_fuerza: float
    u_rep: float
    coef_fuerza: float
    coef_area: float
    uc: float
    U: float              # kg/cm²
    aportes: dict         # % de cada fuente sobre Σ|c·u|


def interpolar_u_prensa(certificado, carga_kn):
    """U % a la carga P, por interpolación lineal (PRONOSTICO.LINEAL del Excel).

    Si la carga cae justo en un punto de la tabla, se promedian los dos tramos
    que lo tienen en su borde (igual que la hoja).
    """
    tabla = list(certificado.tabla)
    p = float(carga_kn)
    if p < tabla[0][0] or p > tabla[-1][0]:
        raise FueraDeRangoCalibracion(
            f"La carga {p:g} kN está fuera del rango calibrado "
            f"({tabla[0][0]}–{tabla[-1][0]} kN)."
        )
    tramos = []
    for (x1, y1), (x2, y2) in zip(tabla, tabla[1:]):
        if x1 <= p <= x2:
            tramos.append(y1 + (y2 - y1) * (p - x1) / (x2 - x1))
    return sum(tramos) / len(tramos)


def calcular_incertidumbre(*, d1_mm, d2_mm, carga_kn, area_mm2, u_rep_kgcm2,
                           prensa, vernier=CertificadoVernier(), metodo_estricto=False):
    """U expandida (kg/cm²) de una probeta.

    d1_mm, d2_mm: diámetros medidos. carga_kn: carga máxima. area_mm2: área
    calculada por calculos_compresion (π = 3,1416). u_rep_kgcm2: repetibilidad
    del estudio vigente (ya en kg/cm²).
    """
    d1, d2 = float(d1_mm) / 10, float(d2_mm) / 10          # cm
    d_prom = (d1 + d2) / 2
    a_cm2 = float(area_mm2) / 100
    p = float(carga_kn)

    # 1. Área: reproducibilidad del diámetro, calibración y resolución del vernier.
    s = abs(d1 - d2) / math.sqrt(2)                                # DESVEST muestral de 2 valores
    u_repro = s * T_STUDENT_68_V1 / math.sqrt(2)
    # Calibración del vernier: sqrt(X^2 + (Y·L)^2) µm con L en mm (fórmula del certificado).
    d_mm = d_prom * 10
    incert_um = (vernier.x ** vernier.a + vernier.y ** vernier.b * d_mm ** vernier.c) ** vernier.d
    u_vernier_cal = (incert_um * 0.0001) / vernier.k               # cm, luego ÷ k
    u_resol_diam = (vernier.resolucion_mm / math.sqrt(12)) / 10
    u_diametro = math.sqrt(u_vernier_cal ** 2 + u_resol_diam ** 2 + u_repro ** 2)
    u_area = 1.5708 * d_prom * u_diametro                          # cm² (π/2 con 1,5708, como la hoja)

    # 2. Fuerza: calibración de la prensa (% de la carga) y resolución.
    u_pct = interpolar_u_prensa(prensa, p)
    u_prensa_cal = u_pct * p / 200                                  # /100 por % y /2 por k
    u_prensa_res = prensa.resolucion_kn / math.sqrt(12)
    u_fuerza = math.sqrt(u_prensa_cal ** 2 + u_prensa_res ** 2)

    # 3. Combinación: f = P/A en kN/cm²; repetibilidad en kN/cm².
    u_rep = u_rep_kgcm2 / KG_CM2_POR_KN_CM2
    coef_fuerza = 1 / a_cm2
    coef_area = -p / (a_cm2 ** 2)
    c_u = [abs(coef_fuerza * u_fuerza), abs(coef_area * u_area), u_rep]
    uc_kn = math.sqrt(c_u[0] ** 2 + c_u[1] ** 2 + c_u[2] ** 2)
    uc = uc_kn * KG_CM2_POR_KN_CM2
    U = 2 * uc

    total = sum(c_u)
    aportes = {
        'fuerza': c_u[0] / total * 100,
        'area': c_u[1] / total * 100,
        'repetibilidad': c_u[2] / total * 100,
    }

    if metodo_estricto:
        # ⚠ E-09/E-10 pendientes: 2 cifras significativas.
        U_red = float(f"{U:.2g}")
    else:
        U_red = float(redondear(U, 2))

    return Resultado(
        u_repro=u_repro, u_vernier_cal=u_vernier_cal, u_resol_diam=u_resol_diam,
        u_diametro=u_diametro, u_area=u_area, u_prensa_cal=u_prensa_cal,
        u_prensa_res=u_prensa_res, u_fuerza=u_fuerza, u_rep=u_rep,
        coef_fuerza=coef_fuerza, coef_area=coef_area, uc=uc, U=U_red, aportes=aportes,
    )
