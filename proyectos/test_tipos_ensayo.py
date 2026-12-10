"""Tipos de muestra por ensayo para el prellenado de «Asignar ensayos» (proyectos/tipos_ensayo.py)."""
from django.test import SimpleTestCase

from .tipos_ensayo import siglas_para


class SiglasParaTests(SimpleTestCase):
    def test_familias_del_tarifario(self):
        self.assertEqual(siglas_para('EC001'), ['C'])     # compresión de probetas de concreto
        self.assertEqual(siglas_para('ES001'), ['S'])     # humedad de suelos
        self.assertEqual(siglas_para('es002'), ['S'])     # sin importar mayúsculas
        self.assertEqual(siglas_para('EA002'), ['AG'])    # humedad de agregados
        self.assertEqual(siglas_para('ER003'), ['R'])

    def test_codigo_exacto_gana_y_sin_preferencia(self):
        self.assertEqual(siglas_para('EQ004'), ['S', 'AGU'])
        self.assertEqual(siglas_para('EQ007'), [])        # químico sin tipo definido
        self.assertEqual(siglas_para('EUA001'), [])       # albañilería: sin tipo en el catálogo
        self.assertEqual(siglas_para(''), [])
        self.assertEqual(siglas_para(None), [])
