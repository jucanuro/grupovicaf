"""Pruebas de la corrección T/HR y de la incertidumbre FOR-152.

Los valores esperados son los del libro VCF-INF-2026-5160 (hojas Datos e Inc.(1), Inc.(2)).
Se ejecutan sin Django: python -m unittest proyectos.test_calibracion_incertidumbre
"""
import unittest
from decimal import Decimal as D

from proyectos.calibracion import CertificadoInsuficiente, Punto, ajustar
from proyectos.incertidumbre import (
    CertificadoPrensa, FueraDeRangoCalibracion, TABLA_PRENSA_PRC_001,
    calcular_incertidumbre, interpolar_u_prensa,
)

PRENSA = CertificadoPrensa(tabla=tuple(TABLA_PRENSA_PRC_001))
# Repetibilidad del libro: σ = 4,8643 kg/cm² con 3 grupos → u = σ/√3 = 2,8084 kg/cm².
U_REP_LIBRO = 2.8084088900705226


class CalibracionTests(unittest.TestCase):
    def test_tmg006_humedad(self):
        # Excel: A_HR = 1,24804, B_HR = −13,57386
        aj = ajustar([Punto(D('38.3'), D('-3.3')), Punto(D('60.1'), D('-0.2')), Punto(D('82.3'), D('7.6'))])
        self.assertAlmostEqual(float(aj.a), 1.2480441310156745, places=9)
        self.assertAlmostEqual(float(aj.b), -13.573858158177451, places=6)

    def test_tmg006_temperatura_caso_del_libro(self):
        # Libro: T = 19,5 °C → 19,42; HR = 75,3 % → 80,40 (con los coeficientes de TMG-006)
        t = ajustar([Punto(D('15.2'), D('-0.2')), Punto(D('24.9'), D('0.1')), Punto(D('34.8'), D('0.2'))])
        self.assertAlmostEqual(float(t.corregir(D('19.5'))), 19.42196230868011, places=6)
        hr = ajustar([Punto(D('38.3'), D('-3.3')), Punto(D('60.1'), D('-0.2')), Punto(D('82.3'), D('7.6'))])
        self.assertAlmostEqual(float(hr.corregir(D('75.3'))), 80.40386490730282, places=6)

    def test_menos_de_dos_puntos_falla(self):
        with self.assertRaises(CertificadoInsuficiente):
            ajustar([Punto(D('20'), D('0'))])

    def test_lecturas_iguales_fallan(self):
        with self.assertRaises(CertificadoInsuficiente):
            ajustar([Punto(D('20'), D('0')), Punto(D('20'), D('1'))])


class PrensaTests(unittest.TestCase):
    def test_interpolacion_391_3_kn(self):
        # Excel Inc.(1): carga 391,3 kN → U % = 0,14392
        self.assertAlmostEqual(interpolar_u_prensa(PRENSA, 391.3), 0.14392, places=5)

    def test_fuera_de_rango(self):
        with self.assertRaises(FueraDeRangoCalibracion):
            interpolar_u_prensa(PRENSA, 90)
        with self.assertRaises(FueraDeRangoCalibracion):
            interpolar_u_prensa(PRENSA, 1000)


class IncertidumbreTests(unittest.TestCase):
    """Probetas 1 y 2 del libro 5160 (U = 8,99 y 6,27 kg/cm² en el Excel)."""

    def test_probeta_1_igual_al_excel(self):
        r = calcular_incertidumbre(d1_mm=149.16, d2_mm=150.42, carga_kn=391.3,
                                   area_mm2=17612.6440875, u_rep_kgcm2=U_REP_LIBRO, prensa=PRENSA)
        self.assertAlmostEqual(r.u_area, 2.727552339708358, places=6)
        self.assertAlmostEqual(r.u_fuerza, 0.2815942770910014, places=6)
        self.assertAlmostEqual(r.uc, 4.4969376491475925, places=6)
        self.assertEqual(r.U, 8.99)

    def test_probeta_2_igual_al_excel(self):
        r = calcular_incertidumbre(d1_mm=150.58, d2_mm=151.02, carga_kn=452.88,
                                   area_mm2=17848.6567875, u_rep_kgcm2=U_REP_LIBRO, prensa=PRENSA)
        self.assertEqual(r.U, 6.27)

    def test_aportes_suman_100(self):
        r = calcular_incertidumbre(d1_mm=149.16, d2_mm=150.42, carga_kn=391.3,
                                   area_mm2=17612.6440875, u_rep_kgcm2=U_REP_LIBRO, prensa=PRENSA)
        self.assertAlmostEqual(sum(r.aportes.values()), 100, places=6)

    def test_metodo_estricto_dos_cifras(self):
        # ⚠ E-09: con 2 cifras significativas 8,99 pasa a 9,0
        r = calcular_incertidumbre(d1_mm=149.16, d2_mm=150.42, carga_kn=391.3,
                                   area_mm2=17612.6440875, u_rep_kgcm2=U_REP_LIBRO, prensa=PRENSA,
                                   metodo_estricto=True)
        self.assertEqual(r.U, 9.0)


if __name__ == '__main__':
    unittest.main()
