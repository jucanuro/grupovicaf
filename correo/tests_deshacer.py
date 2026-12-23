"""HU-LIMS-62: «Deshacer» el envío durante unos segundos (como Gmail).

El envío espera `CORREO_DESHACER_SEGUNDOS` en la cola; mientras tanto quien lo
envió lo devuelve a Borradores con lo escrito y los adjuntos. En estas pruebas
los `on_commit` no corren (salvo que se pida), así que el mensaje queda en la
Bandeja de salida como en esos segundos reales.
"""
from unittest import mock

from django.test import override_settings

from .mensajeria import agregar_adjunto, crear_mensaje, nuevo_message_id
from .models import EventoMensaje, Mensaje
from .tasks import enviar_mensaje
from .tests_plataforma import BasePlataforma


class BaseDeshacer(BasePlataforma):
    def setUp(self):
        super().setUp()
        self.b = crear_mensaje(
            self.informes, 'borradores', de=self.informes.direccion, de_nombre='Informes',
            para=[{'nombre': '', 'correo': 'ana@cliente.example'}], asunto='Informe', html='<p>Adjunto el informe</p>',
            estado=Mensaje.BORRADOR, creado_por=self.gestor, message_id=nuevo_message_id(self.informes), leido=True)
        agregar_adjunto(self.b, 'informe.pdf', 'application/pdf', b'%PDF-1.4 informe')
        self.entrar(self.gestor)

    def enviar(self, **extra):
        datos = {'para': 'ana@cliente.example', 'asunto': 'Informe', 'cuerpo_html': '<p>Adjunto el informe</p>'}
        datos.update(extra)
        return self.post('borrador_enviar', self.b.pk, **datos)

    def deshacer(self, pk=None):
        from .tests_plataforma import HOST, ruta
        return self.client.post(ruta('borrador_deshacer', pk or self.b.pk), HTTP_HOST=HOST,
                                HTTP_X_REQUESTED_WITH='fetch')


class DeshacerWebTests(BaseDeshacer):
    def test_el_envio_espera_los_segundos_de_deshacer(self):
        with mock.patch('correo.tasks.enviar_mensaje.apply_async') as tarea, \
                self.captureOnCommitCallbacks(execute=True):
            self.enviar()
        self.b.refresh_from_db()
        tarea.assert_called_once_with((self.b.pk, self.b.fecha.isoformat()), countdown=10)
        self.assertEqual((self.b.estado_envio, self.b.carpeta.tipo), (Mensaje.EN_COLA, 'salida'))

    def test_el_aviso_de_la_bandeja_trae_deshacer(self):
        r = self.enviar()
        self.assertEqual(r.status_code, 302)
        r = self.client.get(r['Location'], HTTP_HOST=r.wsgi_request.get_host())
        self.assertContains(r, 'data-deshacer data-segundos="10"')
        self.assertContains(r, f'/redactar/{self.b.pk}/deshacer/')
        self.assertContains(r, 'Mensaje enviado.')

    def test_deshacer_vuelve_a_borradores_con_todo(self):
        self.enviar()
        r = self.deshacer()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['pk'], self.b.pk)
        self.b.refresh_from_db()
        self.assertEqual((self.b.estado_envio, self.b.carpeta.tipo), (Mensaje.BORRADOR, 'borradores'))
        self.assertIn('Adjunto el informe', self.b.cuerpo_html)
        self.assertEqual(list(self.b.adjuntos.values_list('nombre', flat=True)), ['informe.pdf'])
        self.assertEqual(self.b.cuerpo_antes_de_enviar, '')
        eventos = list(EventoMensaje.objects.filter(mensaje=self.b).values_list('tipo', flat=True))
        self.assertEqual(eventos, [EventoMensaje.DESHIZO])
        # Se abre de nuevo en el redactor y se puede volver a enviar.
        self.assertEqual(self.get('borrador', self.b.pk).status_code, 200)
        with self.captureOnCommitCallbacks(execute=True):
            self.enviar(cuerpo_html='<p>Ahora sí, con el informe</p>')
        self.b.refresh_from_db()
        self.assertEqual(self.b.estado_envio, Mensaje.ENVIADO)

    def test_deshacer_sin_fetch_abre_el_borrador(self):
        self.enviar()
        from .tests_plataforma import HOST, ruta
        r = self.client.post(ruta('borrador_deshacer', self.b.pk), HTTP_HOST=HOST)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].endswith(f'/redactar/{self.b.pk}/'))

    def test_la_respuesta_deshecha_no_duplica_la_cita(self):
        from .tests_plataforma import HOST, ruta
        r = self.get('redactar', responder=self.m.pk)
        pk = int(r['Location'].rstrip('/').split('/')[-1])
        self.client.post(ruta('borrador_enviar', pk), {'para': 'ana@cliente.example', 'cuerpo_html': '<p>Va la cotización</p>'},
                         HTTP_HOST=HOST)
        enviado = Mensaje.objects.get(pk=pk)
        self.assertIn('Necesitamos ensayar', enviado.cuerpo_html)  # la cita va al poner en la cola
        self.assertEqual(self.deshacer(pk).status_code, 200)
        b = Mensaje.objects.get(pk=pk)
        self.assertNotIn('Necesitamos ensayar', b.cuerpo_html)
        self.assertIn('Va la cotización', b.cuerpo_html)
        self.assertFalse(EventoMensaje.objects.filter(mensaje=b, tipo=EventoMensaje.RESPONDIO).exists())
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(ruta('borrador_enviar', pk), {'para': 'ana@cliente.example', 'cuerpo_html': '<p>Va la cotización</p>'},
                             HTTP_HOST=HOST)
        b.refresh_from_db()
        self.assertEqual(b.estado_envio, Mensaje.ENVIADO)
        self.assertEqual(b.cuerpo_html.count('Necesitamos ensayar'), 1)

    def test_ya_enviado_no_se_deshace(self):
        self.enviar()
        enviar_mensaje(self.b.pk)
        r = self.deshacer()
        self.assertEqual(r.status_code, 409)
        self.assertIn('ya se envió', r.json()['error'])
        self.b.refresh_from_db()
        self.assertEqual(self.b.estado_envio, Mensaje.ENVIADO)

    def test_la_tarea_vieja_no_envia_tras_deshacer_y_reenviar(self):
        self.enviar()
        self.b.refresh_from_db()
        turno_viejo = self.b.fecha.isoformat()
        self.deshacer()
        # La tarea del primer envío llega cuando ya no está en la cola: no hace nada.
        self.assertEqual(enviar_mensaje(self.b.pk, turno_viejo), 'nada que enviar')
        self.enviar()
        # Se volvió a enviar: la tarea vieja tampoco lo adelanta.
        self.assertEqual(enviar_mensaje(self.b.pk, turno_viejo), 'reemplazado por un envío posterior')
        self.b.refresh_from_db()
        self.assertEqual(self.b.estado_envio, Mensaje.EN_COLA)
        self.assertEqual(enviar_mensaje(self.b.pk, self.b.fecha.isoformat()), Mensaje.ENVIADO)

    def test_solo_quien_envio_puede_deshacer(self):
        self.enviar()
        self.entrar(self.jefe)  # administra la cuenta, pero no lo envió
        self.assertEqual(self.deshacer().status_code, 409)
        self.entrar(self.lector)
        self.assertEqual(self.deshacer().status_code, 403)
        self.entrar(self.ajeno)
        self.assertEqual(self.deshacer().status_code, 404)
        self.b.refresh_from_db()
        self.assertEqual(self.b.estado_envio, Mensaje.EN_COLA)

    def test_un_reintento_no_se_deshace(self):
        self.enviar()
        Mensaje.objects.filter(pk=self.b.pk).update(intentos=1)
        self.assertEqual(self.deshacer().status_code, 409)

    def test_desde_la_ventana_flotante(self):
        r = self.enviar(flotante='1')
        self.assertTemplateUsed(r, 'correo/redactar_flotante_listo.html')
        self.assertContains(r, f'data-deshacer="/redactar/{self.b.pk}/deshacer/"')
        self.assertContains(r, 'data-segundos="10"')
        self.assertContains(r, 'data-csrf=')

    @override_settings(CORREO_DESHACER_SEGUNDOS=0)
    def test_con_cero_segundos_no_hay_deshacer(self):
        r = self.enviar()
        r = self.client.get(r['Location'], HTTP_HOST=r.wsgi_request.get_host())
        self.assertNotContains(r, 'data-deshacer')
        self.assertContains(r, 'Bandeja de salida')
