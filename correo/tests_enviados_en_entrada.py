"""Los correos enviados no deben aparecer en la Bandeja de entrada (pedido del Gerente 2026-12-23).

SES reescribe el Message-ID: cuando la cuenta va en Para, CC o CCO de su propio correo, la copia vuelve por
Cloudflare con otro Message-ID y otro .eml, y antes entraba como recibida a la Bandeja de entrada.
"""
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import RequestFactory, override_settings
from django.utils import timezone

from .envio import construir_mime, id_de_respuesta
from .avisos import resumen_avisos
from .mensajeria import crear_mensaje
from .models import AccesoCuenta, Carpeta, CuentaCorreo, EventoMensaje, Mensaje
from .cuentas import cuentas_de
from .presentacion import filas_de_hilos, panel_cuentas
from .recepcion import RecepcionEML
from .tasks import enviar_mensaje, procesar_evento_ses
from .tests_correo_real import eml
from .tests_plataforma import BasePlataforma

SES_ID = '0100018c2f9a7b1e-6d1c8f0a-1111-2222-3333-444455556666-000000'


def copia_de_ses(mensaje, message_id=f'<{SES_ID}@email.amazonses.com>'):
    """El .eml tal como SES lo entrega a una cuenta VICAF: el nuestro con el Message-ID de SES."""
    mime = construir_mime(mensaje)
    del mime['Message-ID']
    mime['Message-ID'] = message_id
    mime['Received'] = 'from a8-30.smtp-out.amazonses.com'
    return mime.as_bytes()


@override_settings(CORREO_ENVIO='smtp', CORREO_SMTP_HOST='email-smtp.us-east-1.amazonaws.com',
                   CORREO_SMTP_PUERTO=587, CORREO_SMTP_TLS=False, CORREO_SMTP_USUARIO='', CORREO_SES_CONFIG_SET='')
class EnviadosNoVuelvenAEntradaTests(BasePlataforma):
    def saliente(self, *, cc=(), cco=(), asunto='Informe de ensayo COT-001'):
        return crear_mensaje(
            self.informes, 'salida', de='informes@grupovicaf.com', de_nombre='Informes VICAF',
            para=[{'nombre': 'Ana Cliente', 'correo': 'ana@cliente.example'}], cc=list(cc), cco=list(cco),
            asunto=asunto, html='<p>Adjunto el informe</p>', estado=Mensaje.EN_COLA,
        )

    def enviar_por_ses(self, mensaje):
        with mock.patch('correo.envio.smtplib.SMTP') as smtp:
            conexion = smtp.return_value.__enter__.return_value
            conexion.data.return_value = (250, f'Ok {SES_ID}'.encode())
            conexion.send_message.side_effect = lambda *a, **k: (conexion.data(b'...'), {})[1]
            self.assertEqual(enviar_mensaje(mensaje.pk), Mensaje.ENVIADO)
        mensaje.refresh_from_db()
        return mensaje

    def propios_en_entrada(self, cuenta):
        return Mensaje.objects.filter(cuenta=cuenta, carpeta__tipo=Carpeta.ENTRADA, de=cuenta.direccion)

    def test_guarda_el_message_id_que_devuelve_ses(self):
        m = self.enviar_por_ses(self.saliente())
        self.assertEqual(m.id_proveedor, SES_ID)
        self.assertEqual(m.carpeta.tipo, 'enviados')

    def test_copia_a_si_misma_no_entra_a_la_bandeja_de_entrada(self):
        yo = {'nombre': '', 'correo': 'informes@grupovicaf.com'}
        m = self.enviar_por_ses(self.saliente(cc=[yo, {'nombre': '', 'correo': 'laboratorio@grupovicaf.com'}]))
        creados = RecepcionEML().recibir(copia_de_ses(m), ['informes@grupovicaf.com', 'laboratorio@grupovicaf.com'])
        # Informes ya lo tiene en Enviados; Laboratorio iba en CC y sí lo recibe.
        self.assertEqual([c.cuenta for c in creados], [self.lab])
        self.assertEqual(creados[0].carpeta.tipo, 'entrada')
        self.assertFalse(self.propios_en_entrada(self.informes).exists())
        self.assertEqual(Mensaje.objects.filter(cuenta=self.informes, asunto=m.asunto).count(), 1)

    def test_copia_oculta_a_si_misma_sin_id_de_ses_se_reconoce_por_asunto_y_hora(self):
        m = self.saliente(cco=[{'nombre': '', 'correo': 'informes@grupovicaf.com'}])
        Mensaje.objects.filter(pk=m.pk).update(estado_envio=Mensaje.ENVIADO)
        m.refresh_from_db()
        creados = RecepcionEML().recibir(copia_de_ses(m, '<otro-id@eu-west-1.amazonses.com>'),
                                         ['informes@grupovicaf.com'])
        self.assertEqual(creados, [])
        self.assertFalse(self.propios_en_entrada(self.informes).exists())

    def test_enviado_desde_otro_programa_va_a_enviados(self):
        crudo = eml(de='Informes VICAF <informes@grupovicaf.com>', para='ana@cliente.example',
                    asunto='Enviado desde Outlook', message_id='<outlook-1@grupovicaf.com>')
        [m] = RecepcionEML().recibir(crudo, ['informes@grupovicaf.com'])
        self.assertEqual((m.carpeta.tipo, m.estado_envio, m.leido), ('enviados', Mensaje.ENVIADO, True))

    def test_un_correo_de_otra_cuenta_vicaf_si_entra(self):
        crudo = eml(de='Laboratorio <laboratorio@grupovicaf.com>', para='informes@grupovicaf.com',
                    asunto='Pase interno', message_id='<interno-1@grupovicaf.com>')
        [m] = RecepcionEML().recibir(crudo)
        self.assertEqual((m.cuenta, m.carpeta.tipo, m.estado_envio), (self.informes, 'entrada', Mensaje.RECIBIDO))

    @override_settings(CORREO_FILTRAR_SUPLANTACION=True, CORREO_DOMINIOS=['grupovicaf.com'])
    def test_suplantacion_de_la_propia_cuenta_no_se_esconde_en_enviados(self):
        crudo = eml(de='informes@grupovicaf.com', para='informes@grupovicaf.com', asunto='Pague esta factura',
                    message_id='<falso@estafa.example>')
        [m] = RecepcionEML().recibir(crudo)
        self.assertEqual((m.carpeta.tipo, m.estado_envio), ('spam', Mensaje.RECIBIDO))

    def test_respuesta_del_cliente_al_id_de_ses_vuelve_al_mismo_hilo(self):
        m = self.enviar_por_ses(self.saliente(asunto='Entrega de resultados'))
        respuesta = eml(asunto='Gracias por los resultados', message_id='<resp-1@cliente.example>',
                        in_reply_to=f'<{SES_ID}@email.amazonses.com>')
        [r] = RecepcionEML().recibir(respuesta)
        self.assertEqual(r.hilo_id, m.hilo_id)
        self.assertEqual(r.carpeta.tipo, 'entrada')

    def test_rebote_de_ses_se_reconoce_por_su_message_id(self):
        m = self.enviar_por_ses(self.saliente())
        evento = {'eventType': 'Bounce', 'mail': {'messageId': SES_ID},
                  'bounce': {'bounceType': 'Permanent',
                             'bouncedRecipients': [{'emailAddress': 'ana@cliente.example'}]}}
        self.assertEqual(procesar_evento_ses.apply(args=(evento,)).get(), 'rebote')
        m.refresh_from_db()
        self.assertEqual(m.estado_envio, Mensaje.FALLIDO)

    def test_lee_el_id_de_la_respuesta_del_data(self):
        self.assertEqual(id_de_respuesta(f'Ok {SES_ID}'.encode()), SES_ID)
        self.assertEqual(id_de_respuesta(b'Ok <abc123def456@eu-west-1.amazonses.com>'), 'abc123def456')
        self.assertEqual(id_de_respuesta(b'2.0.0 Ok: queued as 4F1A2B'), '')
        self.assertEqual(id_de_respuesta(None), '')


class ReubicarEnviadosTests(BasePlataforma):
    def setUp(self):
        super().setUp()
        ahora = timezone.now() - timedelta(days=2)
        datos = dict(de='informes@grupovicaf.com', para=[{'nombre': '', 'correo': 'ana@cliente.example'}],
                     html='<p>Hola</p>')
        self.enviado = crear_mensaje(self.informes, 'enviados', asunto='Cotización 12', fecha=ahora,
                                     estado=Mensaje.ENVIADO, message_id='<nuestro-1@grupovicaf.com>', **datos)
        # La copia que volvió por SES (otro Message-ID) y quedó en la Bandeja de entrada.
        self.copia = crear_mensaje(self.informes, 'entrada', asunto='Cotización 12', fecha=ahora,
                                   message_id='<ses-1@email.amazonses.com>', **datos)
        # Salió desde Outlook con copia a sí misma: no hay original.
        self.externo = crear_mensaje(self.informes, 'entrada', asunto='Desde Outlook', fecha=ahora,
                                     message_id='<outlook-9@grupovicaf.com>', **datos)
        self.dudoso = crear_mensaje(self.informes, 'entrada', asunto='Sin firma', fecha=ahora,
                                    message_id='<raro@x.example>', sin_verificar=True, **datos)

    def correr(self, *args):
        salida = StringIO()
        call_command('reubicar_enviados', *args, stdout=salida)
        return salida.getvalue()

    def test_sin_aplicar_solo_informa(self):
        salida = self.correr()
        self.assertIn('1 a Enviados y 1 copias a la Papelera por mover', salida)
        self.copia.refresh_from_db()
        self.assertEqual(self.copia.carpeta.tipo, 'entrada')

    def test_aplicar_mueve_sin_borrar_y_deja_bitacora(self):
        total = Mensaje.objects.count()
        self.correr('--aplicar')
        for m in (self.copia, self.externo, self.dudoso, self.enviado, self.m):
            m.refresh_from_db()
        self.assertEqual(self.copia.carpeta.tipo, 'papelera')
        self.assertEqual((self.externo.carpeta.tipo, self.externo.estado_envio), ('enviados', Mensaje.ENVIADO))
        self.assertEqual(self.dudoso.carpeta.tipo, 'entrada')
        self.assertEqual(self.enviado.carpeta.tipo, 'enviados')
        self.assertEqual(self.m.carpeta.tipo, 'entrada')  # lo recibido de un cliente no se toca
        self.assertEqual(Mensaje.objects.count(), total)
        self.assertTrue(EventoMensaje.objects.filter(mensaje=self.externo, tipo=EventoMensaje.MOVIO).exists())
        # Idempotente
        self.assertIn('0 a Enviados y 0 copias', self.correr('--aplicar'))


class EntreCuentasPropiasTests(BasePlataforma):
    """Quien gestiona informes@ y tiene su cuenta personal: lo que se manda a sí misma no le sale como recibido."""

    def setUp(self):
        super().setUp()
        self.gina = CuentaCorreo.objects.create(direccion='gina@grupovicaf.com', nombre='Gina', slug='gina', personal=True)
        AccesoCuenta.objects.create(usuario=self.gestor, cuenta=self.gina, rol=AccesoCuenta.GESTIONA)

    def enviar(self, cuenta, para, asunto, por):
        m = crear_mensaje(cuenta, 'enviados', de=cuenta.direccion, para=[{'nombre': '', 'correo': para}],
                          asunto=asunto, html='<p>Hola</p>', estado=Mensaje.ENVIADO, creado_por=por)
        return RecepcionEML().recibir(copia_de_ses(m, f'<{asunto.replace(" ", "")}-ses@email.amazonses.com>'))

    def asuntos_en_entrada(self, usuario):
        peticion = RequestFactory().get('/')
        peticion.user = usuario
        filas, _ = filas_de_hilos(peticion, {'carpeta__tipo': 'entrada'}, '/')
        return [f['mensaje'].asunto for f in filas]

    def test_de_su_cuenta_personal_a_informes_no_le_aparece_a_ella(self):
        [copia] = self.enviar(self.gina, 'informes@grupovicaf.com', 'Valorizacion 002', self.gestor)
        self.assertEqual((copia.cuenta, copia.enviado_por, copia.leido), (self.informes, self.gestor, False))
        self.assertNotIn('Valorizacion 002', self.asuntos_en_entrada(self.gestor))
        self.assertIn('Valorizacion 002', self.asuntos_en_entrada(self.lector))  # el resto de informes@ sí lo ve

    def test_de_informes_a_su_cuenta_personal_queda_leido_y_oculto(self):
        [copia] = self.enviar(self.informes, 'gina@grupovicaf.com', 'Duplicidad de pago', self.gestor)
        self.assertEqual((copia.cuenta, copia.enviado_por, copia.leido), (self.gina, self.gestor, True))
        self.assertNotIn('Duplicidad de pago', self.asuntos_en_entrada(self.gestor))

    def test_contadores_no_cuentan_lo_propio(self):
        self.enviar(self.gina, 'informes@grupovicaf.com', 'Contador', self.gestor)
        self.assertEqual(cuentas_de(self.gestor).get(pk=self.informes.pk).no_leidos, 1)  # solo el de setUp
        self.assertEqual(cuentas_de(self.lector).get(pk=self.informes.pk).no_leidos, 2)
        entrada = next(c for c in next(c for c in panel_cuentas(self.gestor) if c.pk == self.informes.pk).lista_carpetas
                       if c.tipo == 'entrada')
        self.assertEqual(entrada.contador, 1)

    def test_lo_que_envio_otra_persona_si_le_aparece(self):
        self.enviar(self.informes, 'gina@grupovicaf.com', 'Aviso de Luis', self.lector)
        self.assertIn('Aviso de Luis', self.asuntos_en_entrada(self.gestor))

    def test_la_conversacion_sigue_visible_con_lo_que_le_escribieron(self):
        [copia] = self.enviar(self.gina, 'informes@grupovicaf.com', 'Consulta', self.gestor)
        crear_mensaje(self.informes, 'entrada', de='ana@cliente.example', asunto='RE: Consulta', hilo=copia.hilo,
                      fecha=copia.fecha - timedelta(minutes=1), html='<p>Respuesta</p>')
        filas = self.asuntos_en_entrada(self.gestor)
        self.assertIn('RE: Consulta', filas)
        self.assertNotIn('Consulta', filas)

    @override_settings(ROOT_URLCONF='grupovicaf.urls_correo')
    def test_avisos_no_cuentan_lo_propio(self):
        [copia] = self.enviar(self.gina, 'informes@grupovicaf.com', 'Sin aviso', self.gestor)
        self.assertNotIn(copia.pk, [f['id'] for f in resumen_avisos(self.gestor, desde=0)['nuevos']])
        self.assertIn(copia.pk, [f['id'] for f in resumen_avisos(self.lector, desde=0)['nuevos']])

    def test_comando_anota_lo_ya_recibido(self):
        m = crear_mensaje(self.gina, 'enviados', de='gina@grupovicaf.com', asunto='Viejo', estado=Mensaje.ENVIADO,
                          para=[{'nombre': '', 'correo': 'informes@grupovicaf.com'}], creado_por=self.gestor)
        viejo = crear_mensaje(self.informes, 'entrada', de='gina@grupovicaf.com', asunto='Viejo', fecha=m.fecha,
                              message_id='<viejo-ses@email.amazonses.com>')
        call_command('reubicar_enviados', stdout=StringIO())
        viejo.refresh_from_db()
        self.assertIsNone(viejo.enviado_por)
        call_command('reubicar_enviados', '--aplicar', stdout=StringIO())
        viejo.refresh_from_db()
        self.assertEqual((viejo.enviado_por, viejo.carpeta.tipo), (self.gestor, 'entrada'))
