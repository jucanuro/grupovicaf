"""HU-LIMS-56 (unidades de carga, estándar), HU-LIMS-57 (notas, unidad de f'c, reemplazo) y CA-58.1 (tolerancia de edad)."""
import datetime
import unittest
from decimal import Decimal

from django.template.loader import render_to_string
from django.urls import reverse

from . import test_compresion as tc
from .edad import aviso_tolerancia
from .textos_informe import curado_efectivo, notas_items
from .unidades import carga_a_kn, fc_en_unidad, porcentaje_en_unidad

D = datetime.date
H = datetime.time


class UnidadesTests(unittest.TestCase):
    def test_carga_a_kn(self):
        self.assertEqual(carga_a_kn('1000', 'kN'), Decimal('1000.00'))
        self.assertEqual(carga_a_kn('50000', 'kgf'), Decimal('490.33'))
        self.assertEqual(carga_a_kn('50', 'tf'), Decimal('490.33'))
        self.assertEqual(carga_a_kn('110000', 'lbf'), Decimal('489.30'))
        with self.assertRaises(ValueError):
            carga_a_kn('1', 'psi')

    def test_fc_en_mpa_y_porcentaje_en_la_misma_unidad(self):
        # E-07: el cliente dio 35 MPa; el % se calcula contra 35, no contra 356,9 kg/cm².
        self.assertEqual(fc_en_unidad(Decimal('356.90'), 'mpa'), (Decimal('35'), 'MPa'))
        self.assertEqual(fc_en_unidad(Decimal('420'), 'kgcm2'), (Decimal('420'), 'kg/cm²'))
        self.assertEqual(porcentaje_en_unidad(Decimal('420'), Decimal('41.19'), Decimal('356.90'), 'mpa'), 118)
        self.assertEqual(porcentaje_en_unidad(Decimal('462'), Decimal('45.31'), Decimal('420'), 'kgcm2'), 110)
        self.assertIsNone(porcentaje_en_unidad(Decimal('420'), None, None, 'kgcm2'))


class NotasTests(unittest.TestCase):
    def test_curado_automatico(self):
        self.assertEqual(curado_efectivo('', D(2026, 1, 1), D(2026, 1, 8)), 'laboratorio')
        self.assertEqual(curado_efectivo('', D(2026, 1, 8), D(2026, 1, 8)), 'cliente')
        self.assertEqual(curado_efectivo('cliente', D(2026, 1, 1), D(2026, 1, 8)), 'cliente')

    def test_notas_cambian_con_lo_marcado(self):
        base = dict(vicaf_muestreo=False, curado='', contramuestra=True, extraccion=False,
                    codigo_extraccion='', fecha_recepcion=D(2026, 1, 1), fecha_ensayo=D(2026, 1, 8))
        simple = notas_items(**base)
        self.assertEqual(len(simple), 3)
        self.assertIn('no ha participado', simple[0])
        con = notas_items(**{**base, 'vicaf_muestreo': True, 'extraccion': True, 'codigo_extraccion': 'VCF-EXT-1',
                             'contramuestra': False, 'curado': 'cliente'})
        self.assertIn('Alcance de la Acreditación', con[0])
        self.assertIn('responsable del proceso de curado', con[1])
        self.assertTrue(any('VCF-EXT-1' in n for n in con))
        self.assertFalse(any('contramuestra' in n for n in con))


class ToleranciaEdadTests(unittest.TestCase):
    def test_dentro_y_fuera_de_la_tolerancia(self):
        # 7 días ± 6 h.
        self.assertEqual(aviso_tolerancia(7, D(2026, 1, 1), H(8, 0), D(2026, 1, 8), H(12, 0)), '')
        self.assertIn('fuera de la tolerancia', aviso_tolerancia(7, D(2026, 1, 1), H(8, 0), D(2026, 1, 8), H(16, 0)))
        # 1 día ± 0,5 h.
        self.assertEqual(aviso_tolerancia(1, D(2026, 1, 1), H(8, 0), D(2026, 1, 2), H(8, 20)), '')
        self.assertIn('24', aviso_tolerancia(1, D(2026, 1, 1), H(8, 0), D(2026, 1, 2), H(9, 0)))

    def test_otras_edades_usan_2_por_ciento_y_sin_horas_no_se_mide(self):
        self.assertEqual(aviso_tolerancia(14, D(2026, 1, 1), H(8, 0), D(2026, 1, 15), H(14, 0)), '')   # 336 h ± 6,7
        self.assertNotEqual(aviso_tolerancia(14, D(2026, 1, 1), H(8, 0), D(2026, 1, 15), H(20, 0)), '')
        self.assertEqual(aviso_tolerancia(7, D(2026, 1, 1), None, D(2026, 1, 8), H(8, 0)), '')


class FaseBPantallasTests(tc.CompresionBase):
    def setUp(self):
        from datetime import date, timedelta
        super().setUp()
        self.hace_un_dia = (date.today() - timedelta(days=1)).isoformat()

    def terminar(self, **extra):
        self.client.force_login(self.user_tec)
        self.abrir_sesion()
        self.subir_las_cinco(self.mia)
        datos = {'accion': 'terminar', 'fecha_ensayo': self.hace_un_dia, 'observaciones': '',
                 **tc.TerminarTests.MEDIDAS_P1, **extra}
        self.client.post(self.url_registro(self.mia), datos)
        from .models import ResultadoEnsayo
        return ResultadoEnsayo.objects.get(detalle=self.mia)

    def test_carga_en_kgf_se_guarda_en_kn_con_el_valor_original(self):
        e = self.terminar(carga_unidad='kgf', carga_original='50000', carga_kn='')
        self.assertTrue(e.terminado)
        self.assertEqual(e.carga_kn, Decimal('490.33'))
        self.assertEqual((e.carga_unidad, e.carga_original), ('kgf', Decimal('50000.00')))

    def test_carga_en_kn_no_guarda_original(self):
        e = self.terminar()
        self.assertEqual((e.carga_unidad, e.carga_original), ('kN', None))

    def test_unidad_de_carga_invalida_no_termina(self):
        e = self.terminar(carga_unidad='psi', carga_original='10')
        self.assertFalse(e.terminado)

    def _marcar(self, usuario, **datos):
        self.client.force_login(usuario)
        url = reverse('proyectos:marcar_notas_informe', args=[self.mia.solicitud_id])
        return self.client.post(url, datos)

    def test_notas_solo_las_edita_quien_ve_todo(self):
        self.assertEqual(self._marcar(self.user_tec, vicaf_muestreo='1').status_code, 403)
        self.assertEqual(self._marcar(self.user_sup, vicaf_muestreo='1', curado='', unidad_fc='mpa',
                                      nota_contramuestra='1').status_code, 302)
        s = self.mia.solicitud
        s.refresh_from_db()
        self.assertTrue(s.vicaf_muestreo)
        self.assertEqual(s.unidad_fc, 'mpa')

    def test_reemplazo_y_extraccion_exigen_su_dato(self):
        self._marcar(self.user_sup, reemplaza_codigo='VCF-INF-1', reemplaza_motivo='', unidad_fc='kgcm2', curado='')
        s = self.mia.solicitud
        s.refresh_from_db()
        self.assertEqual(s.reemplaza_codigo, '')
        self._marcar(self.user_sup, nota_extraccion='1', codigo_extraccion='', unidad_fc='kgcm2', curado='')
        s.refresh_from_db()
        self.assertFalse(s.nota_extraccion)

    def test_el_informe_usa_mpa_notas_y_reemplazo(self):
        from .informe_editor import datos_informe
        e = self.terminar()
        self._marcar(self.user_sup, vicaf_muestreo='1', unidad_fc='mpa', curado='cliente', nota_contramuestra='1',
                     reemplaza_codigo='VCF-INF-2026-0001', reemplaza_motivo='Error en el ID del cliente')
        solicitud = e.detalle.solicitud
        solicitud.refresh_from_db()
        datos = datos_informe(solicitud)
        linea = datos['lineas'][str(e.detalle.pk)]
        self.assertEqual(linea['fc_unidad'], 'MPa')
        self.assertEqual(linea['fc_valor'], Decimal('41'))   # 420 kg/cm² → 41 MPa
        html = render_to_string('proyectos/informe_bloques/resultados.html', {'linea': linea, 'datos': datos})
        self.assertIn('41 MPa', html)
        caratula = render_to_string('proyectos/informe_bloques/caratula.html', {'datos': datos})
        self.assertIn('VCF-INF-2026-0001', caratula)
        self.assertIn('Error en el ID del cliente', caratula)
        self.assertTrue(any('Alcance de la Acreditación' in n for n in datos['notas_items']))
        self.assertTrue(any('responsable del proceso de curado' in n for n in datos['notas_items']))

    def test_estandar_de_la_probeta_sale_en_la_caratula_de_resultados(self):
        from .informe_editor import datos_informe
        from .models import MuestraDetalle
        e = self.terminar()
        MuestraDetalle.objects.filter(pk=self.mia.muestra_id).update(estandar_probeta='6x12')
        datos = datos_informe(e.detalle.solicitud)
        html = render_to_string('proyectos/informe_bloques/resultados.html',
                                {'linea': datos['lineas'][str(e.detalle.pk)], 'datos': datos})
        self.assertIn('6 × 12 pulg', html)
