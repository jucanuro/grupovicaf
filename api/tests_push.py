"""Avisos push de correo nuevo (HU-APP-09). Firebase va simulado: nunca sale a la red."""
from unittest import mock

from django.test import override_settings

from correo.mensajeria import crear_mensaje
from correo.models import Mensaje

from .models import DispositivoMovil
from .tests_correo import BaseAPICorreo

CON_FCM = override_settings(FCM_CREDENCIALES='/no/existe/fcm.json')


class DispositivosTests(BaseAPICorreo):
    def test_registrar_y_quitar(self):
        api = self.como(self.gestor)
        r = api.post(self.url('dispositivos'), {'token': 'tok-1'}, format='json')
        self.assertEqual(r.json(), {'registrado': True, 'avisos_activos': False})
        self.assertTrue(DispositivoMovil.objects.filter(usuario=self.gestor, token='tok-1', activo=True).exists())
        # El mismo celular con otra persona: el token pasa a ella.
        self.como(self.lector).post(self.url('dispositivos'), {'token': 'tok-1'}, format='json')
        self.assertEqual(DispositivoMovil.objects.get(token='tok-1').usuario, self.lector)
        # Quitar solo borra lo propio.
        self.como(self.gestor).delete(self.url('dispositivos'), {'token': 'tok-1'}, format='json')
        self.assertTrue(DispositivoMovil.objects.filter(token='tok-1').exists())
        r = self.como(self.lector).delete(self.url('dispositivos'), {'token': 'tok-1'}, format='json')
        self.assertEqual(r.status_code, 204)
        self.assertFalse(DispositivoMovil.objects.exists())

    def test_requiere_token_y_sesion(self):
        self.assertEqual(self.api.post(self.url('dispositivos'), {'token': 'x'}, format='json').status_code, 401)
        self.assertEqual(self.como(self.gestor).post(self.url('dispositivos'), {}, format='json').status_code, 400)


class AvisoTests(BaseAPICorreo):
    def setUp(self):
        super().setUp()
        for usuario, token in ((self.gestor, 'g'), (self.lector, 'l'), (self.ajeno, 'a'), (self.sin_modulo, 's')):
            DispositivoMovil.objects.create(usuario=usuario, token=token)

    def llega(self, carpeta='entrada', **extra):
        with self.captureOnCommitCallbacks(execute=True):
            return crear_mensaje(self.informes, carpeta, de='ana@cliente.example', de_nombre='Ana Cliente',
                                 asunto='Resultados listos?', texto='Cuerpo privado', **extra)

    @CON_FCM
    @mock.patch('api.push.enviar', return_value='ok')
    def test_avisa_a_quien_ve_la_cuenta_sin_el_cuerpo(self, enviar):
        m = self.llega()
        tokens = sorted(c.args[0] for c in enviar.call_args_list)
        self.assertEqual(tokens, ['g', 'l'])  # ajeno no ve Informes; sin_modulo no tiene correo.ver
        _, titulo, texto, datos = enviar.call_args_list[0].args
        self.assertEqual((titulo, texto), ('Ana Cliente', 'Resultados listos?'))
        self.assertEqual(datos, {'tipo': 'correo', 'hilo_id': m.hilo_id, 'cuenta': 'informes'})
        self.assertNotIn('Cuerpo privado', str(enviar.call_args_list))

    @CON_FCM
    @mock.patch('api.push.enviar', return_value='ok')
    def test_no_avisa_spam_enviados_ni_leidos(self, enviar):
        self.llega(carpeta='spam')
        self.llega(leido=True)
        with self.captureOnCommitCallbacks(execute=True):
            crear_mensaje(self.informes, 'enviados', de='informes@grupovicaf.com', asunto='x', texto='y',
                          estado=Mensaje.ENVIADO)
        enviar.assert_not_called()

    @mock.patch('api.push.enviar', return_value='ok')
    def test_apagado_sin_firebase(self, enviar):
        self.llega()
        enviar.assert_not_called()

    @CON_FCM
    @mock.patch('api.push.enviar', return_value='invalido')
    def test_token_muerto_se_apaga(self, enviar):
        self.llega()
        self.assertFalse(DispositivoMovil.objects.get(token='g').activo)
        enviar.reset_mock()
        self.llega()
        self.assertEqual(enviar.call_count, 0)

    @CON_FCM
    def test_envio_real_arma_el_mensaje_de_fcm(self):
        respuesta = mock.Mock(status_code=200, text='{}')
        with mock.patch('api.push._token_de_acceso', return_value=('acc', 'vicaf-app')), \
                mock.patch('requests.post', return_value=respuesta) as post:
            from . import push
            self.assertEqual(push.enviar('tok', 'Ana', 'Asunto', {'hilo_id': 7}), 'ok')
        url = post.call_args.args[0]
        cuerpo = post.call_args.kwargs['json']['message']
        self.assertEqual(url, 'https://fcm.googleapis.com/v1/projects/vicaf-app/messages:send')
        self.assertEqual(cuerpo['notification'], {'title': 'Ana', 'body': 'Asunto'})
        self.assertEqual(cuerpo['android']['notification']['tag'], 'hilo-7')
        self.assertEqual(post.call_args.kwargs['headers'], {'Authorization': 'Bearer acc'})
        with mock.patch('api.push._token_de_acceso', return_value=('acc', 'p')), \
                mock.patch('requests.post', return_value=mock.Mock(status_code=404, text='UNREGISTERED')):
            self.assertEqual(push.enviar('tok', 'a', 'b', {}), 'invalido')
