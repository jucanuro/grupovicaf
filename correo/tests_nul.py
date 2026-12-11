from django.test import SimpleTestCase

from correo.mensajeria import _sin_nul


class SinNulTests(SimpleTestCase):
    def test_quita_nul_de_textos_listas_y_diccionarios(self):
        self.assertEqual(_sin_nul('a\x00b'), 'ab')
        self.assertEqual(_sin_nul([{'nombre': 'x\x00', 'correo': 'y@z.com'}]),
                         [{'nombre': 'x', 'correo': 'y@z.com'}])
        self.assertEqual(_sin_nul(('a\x00',)), ('a',))
        self.assertEqual(_sin_nul(5), 5)
