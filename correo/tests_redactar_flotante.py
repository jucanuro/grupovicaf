"""HU-LIMS-60: redactar en ventana flotante (el mismo redactor dentro de un marco)."""
from .mensajeria import crear_mensaje, nuevo_message_id
from .models import Mensaje
from .tests_plataforma import BasePlataforma


class RedactarFlotanteTests(BasePlataforma):
    def setUp(self):
        super().setUp()
        self.b = crear_mensaje(
            self.informes, 'borradores', de=self.informes.direccion, de_nombre='Informes',
            para=[{'nombre': '', 'correo': 'ana@cliente.example'}], asunto='Enlace OneDrive', html='<p>hola</p>',
            estado=Mensaje.BORRADOR, creado_por=self.gestor, message_id=nuevo_message_id(self.informes), leido=True)
        self.entrar(self.gestor)

    def test_la_ventana_se_deja_enmarcar_solo_del_mismo_origen(self):
        r = self.get('borrador', self.b.pk, flotante='1')
        self.assertEqual(r.status_code, 200)
        self.assertTemplateUsed(r, 'correo/redactar_flotante.html')
        self.assertIn("frame-ancestors 'self'", r['Content-Security-Policy'])
        self.assertIn("script-src 'self'", r['Content-Security-Policy'])
        self.assertEqual(r['X-Frame-Options'], 'SAMEORIGIN')
        self.assertContains(r, 'data-redactar-flotante')
        self.assertContains(r, 'name="flotante" value="1"')
        # Sin lista ni barra de la app: solo el redactor.
        self.assertNotContains(r, 'class="lista"')

    def test_la_pantalla_de_siempre_sigue_sin_poder_enmarcarse(self):
        r = self.get('borrador', self.b.pk)
        self.assertTemplateUsed(r, 'correo/redactar.html')
        self.assertIn("frame-ancestors 'none'", r['Content-Security-Policy'])
        self.assertContains(r, 'data-redactar-a-flotante=')
        r = self.get('bandeja')
        self.assertIn("frame-ancestors 'none'", r['Content-Security-Policy'])

    def test_pantalla_completa_no_pasa_a_flotante(self):
        r = self.get('borrador', self.b.pk, completo='1')
        self.assertNotContains(r, 'data-redactar-a-flotante=')

    def test_responder_en_flotante_crea_el_borrador_y_sigue_en_flotante(self):
        r = self.get('redactar', responder=self.m.pk, flotante='1')
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].endswith('/?flotante=1'))

    def test_enviar_desde_la_ventana_avisa_a_la_bandeja(self):
        r = self.post('borrador_enviar', self.b.pk, flotante='1', para='ana@cliente.example', asunto='Enlace',
                      cuerpo_html='<p>https://1drv.ms/x</p>')
        self.assertEqual(r.status_code, 200)
        self.assertTemplateUsed(r, 'correo/redactar_flotante_listo.html')
        self.assertContains(r, 'data-accion="enviado"')
        self.assertIn("frame-ancestors 'self'", r['Content-Security-Policy'])
        self.b.refresh_from_db()
        self.assertNotEqual(self.b.estado_envio, Mensaje.BORRADOR)

    def test_error_al_enviar_vuelve_a_la_ventana(self):
        r = self.post('borrador_enviar', self.b.pk, flotante='1', para='', asunto='x', cuerpo_html='<p>x</p>')
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].endswith('/?flotante=1'))

    def test_descartar_desde_la_ventana(self):
        r = self.post('borrador_descartar', self.b.pk, flotante='1')
        self.assertContains(r, 'data-accion="descartado"')
        self.assertFalse(Mensaje.objects.filter(pk=self.b.pk).exists())

    def test_sin_flotante_todo_sigue_igual(self):
        r = self.post('borrador_descartar', self.b.pk)
        self.assertEqual(r.status_code, 302)


class EnlacesTests(BasePlataforma):
    """Un enlace pegado como texto sale como enlace (pedido de Raquel, 17/12)."""

    def test_url_suelta_pasa_a_enlace(self):
        from .views_redactar import enlazar_urls
        html = enlazar_urls('<p>Acceda aquí: https://1drv.ms/f/c/9710?e=cpCZv5. Gracias</p>')
        self.assertIn('<a href="https://1drv.ms/f/c/9710?e=cpCZv5">https://1drv.ms/f/c/9710?e=cpCZv5</a>. Gracias', html)

    def test_www_y_parentesis(self):
        from .views_redactar import enlazar_urls
        self.assertIn('<a href="https://www.grupovicaf.com">www.grupovicaf.com</a>)', enlazar_urls('(ver www.grupovicaf.com)'))

    def test_no_toca_los_enlaces_ni_los_atributos(self):
        from .views_redactar import enlazar_urls
        html = '<p><a href="https://a.example/x">https://a.example/x</a> <img src="https://b.example/i.png"></p>'
        self.assertEqual(enlazar_urls(html), html)

    def test_al_guardar_el_borrador_queda_con_el_enlace(self):
        b = crear_mensaje(
            self.informes, 'borradores', de=self.informes.direccion, de_nombre='Informes', para=[],
            asunto='x', html='<p>x</p>', estado=Mensaje.BORRADOR, creado_por=self.gestor,
            message_id=nuevo_message_id(self.informes), leido=True)
        self.entrar(self.gestor)
        self.post('borrador_guardar', b.pk, cuerpo_html='<p>Link: https://1drv.ms/f/abc&amp;d=1</p>')
        b.refresh_from_db()
        self.assertIn('href="https://1drv.ms/f/abc&amp;d=1"', b.cuerpo_html)
