"""Destinatarios del mensaje: un clic despliega Para/CC/CCO completos con «Copiar» (pedido de Raquel, 2026-12-11)."""
from django.test import override_settings

from .presentacion import destinatarios_de
from .tests_plataforma import HOST, BasePlataforma, ruta

PARA = [{'nombre': 'Oscar Puma', 'correo': 'oscar.puma@pcc.com.pe'},
        {'nombre': '', 'correo': 'albert.tineo@pcc.com.pe'},
        {'nombre': '', 'correo': 'patricia.cubas@pcc.com.pe'}]
CC = [{'nombre': 'Frank', 'correo': 'frank@grupovicaf.com'}]


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class DestinatariosTests(BasePlataforma):
    def setUp(self):
        super().setUp()
        self.m.para = PARA
        self.m.cc = CC
        self.m.cco = []
        self.m.save(update_fields=['para', 'cc', 'cco'])

    def test_agrupa_y_arma_el_texto_para_copiar(self):
        grupos = destinatarios_de(self.m)
        self.assertEqual([g['tipo'] for g in grupos], ['Para', 'CC'])
        self.assertEqual(grupos[0]['copiar'],
                         'oscar.puma@pcc.com.pe, albert.tineo@pcc.com.pe, patricia.cubas@pcc.com.pe')
        self.assertEqual(grupos[1]['copiar'], 'frank@grupovicaf.com')

    def test_cco_aparece_si_hay(self):
        self.m.cco = [{'nombre': '', 'correo': 'oculto@x.com'}]
        self.assertEqual(destinatarios_de(self.m)[-1]['tipo'], 'CCO')

    def test_la_lectura_despliega_todos_fuera_del_resumen_del_mensaje(self):
        self.entrar(self.gestor)
        respuesta = self.client.get(ruta('bandeja_cuenta', 'informes'), {'h': self.m.hilo_id}, HTTP_HOST=HOST)
        html = respuesta.content.decode()
        self.assertContains(respuesta, 'data-msj-dest')
        # Cada dirección completa, aunque la línea resumida se corte con «…».
        for d in PARA + CC:
            self.assertIn(d['correo'], html)
        self.assertContains(respuesta, 'data-copiar="oscar.puma@pcc.com.pe, albert.tineo@pcc.com.pe, patricia.cubas@pcc.com.pe"')
        # El bloque va después del <summary> del mensaje: un clic no pliega el mensaje.
        cabeza = html.index('class="mensaje__cabeza"')
        fin_cabeza = html.index('</summary>', cabeza)
        self.assertGreater(html.index('data-msj-dest'), fin_cabeza)
