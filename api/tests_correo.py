"""Pruebas del correo en la app móvil (VCF-APP, /api/v1/correo/).

Usa las mismas cuentas y personas que las pruebas del correo web
(correo.tests_plataforma.BasePlataforma): gestor y jefe gestionan Informes,
lector solo lee Informes, ajeno solo ve Laboratorio y sin_modulo no tiene
el permiso correo.ver.
"""
from unittest import mock
from urllib.parse import urlparse

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from correo.enlaces import adjunto_de_token
from correo.mensajeria import carpeta, crear_mensaje
from correo.models import Asignacion, EventoMensaje, Firma, Mensaje
from correo.tests_plataforma import BasePlataforma
from trabajadores.models import TrabajadorProfile


class BaseAPICorreo(BasePlataforma):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.entrada = carpeta(self.informes, 'entrada')

    def como(self, usuario):
        self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(usuario).access_token}')
        return self.api

    def url(self, nombre, *args):
        return reverse(f'api:{nombre}', args=args)

    def responder(self, usuario, hilo_id, **datos):
        datos.setdefault('texto', 'Con gusto le enviamos la oferta.')
        with self.captureOnCommitCallbacks(execute=True):
            return self.como(usuario).post(self.url('correo_responder', hilo_id), datos, format='json')


class AccesoTests(BaseAPICorreo):
    def test_sin_token_401(self):
        self.assertEqual(self.api.get(self.url('correo_cuentas')).status_code, 401)

    def test_no_acepta_la_sesion_web(self):
        self.api.force_login(self.gestor)
        self.assertEqual(self.api.get(self.url('correo_cuentas')).status_code, 401)

    def test_clave_temporal_403(self):
        TrabajadorProfile.objects.filter(user=self.gestor).update(debe_cambiar_clave=True)
        r = self.como(self.gestor).get(self.url('correo_cuentas'))
        self.assertEqual(r.status_code, 403)

    def test_cuenta_ajena_404_y_no_revela_que_existe(self):
        r = self.como(self.ajeno).get(self.url('correo_hilos', 'informes', self.entrada.pk))
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.como(self.ajeno).get(self.url('correo_hilo', self.m.hilo_id)).status_code, 404)
        adjunto = self.m.adjuntos.get()
        self.assertEqual(self.como(self.ajeno).get(self.url('correo_adjunto_enlace', adjunto.pk)).status_code, 404)
        self.assertEqual(self.responder(self.ajeno, self.m.hilo_id).status_code, 404)

    def test_sin_permiso_correo_ver_no_ve_nada(self):
        r = self.como(self.sin_modulo).get(self.url('correo_cuentas'))
        self.assertEqual(r.json(), [])
        self.assertEqual(self.como(self.sin_modulo).get(self.url('correo_hilo', self.m.hilo_id)).status_code, 404)

    def test_carpeta_de_otra_cuenta_404(self):
        de_lab = carpeta(self.lab, 'entrada')
        r = self.como(self.gestor).get(self.url('correo_hilos', 'informes', de_lab.pk))
        self.assertEqual(r.status_code, 404)

    def test_lector_no_responde_ni_marca_ni_asigna(self):
        hilo = self.m.hilo_id
        self.assertEqual(self.responder(self.lector, hilo).status_code, 403)
        api = self.como(self.lector)
        self.assertEqual(api.post(self.url('correo_leido', hilo), {'leido': False}, format='json').status_code, 403)
        self.assertEqual(api.post(self.url('correo_atendido', hilo), {}, format='json').status_code, 403)
        self.assertEqual(api.post(self.url('correo_asignar', hilo), {'usuario_id': None}, format='json').status_code, 403)
        self.assertFalse(Mensaje.objects.exclude(estado_envio=Mensaje.RECIBIDO).exists())

    def test_solo_en_el_sitio_del_laboratorio(self):
        from django.test import override_settings
        with override_settings(ROOT_URLCONF='grupovicaf.urls_web'):
            r = self.como(self.gestor).get('/api/v1/correo/cuentas/')
        self.assertEqual(r.status_code, 404)


class LecturaTests(BaseAPICorreo):
    def test_cuentas_con_rol_carpetas_y_no_leidos(self):
        r = self.como(self.lector).get(self.url('correo_cuentas'))
        self.assertEqual(r.status_code, 200)
        (cuenta,) = r.json()
        self.assertEqual((cuenta['slug'], cuenta['rol'], cuenta['puede_gestionar']), ('informes', 'lectura', False))
        self.assertEqual(cuenta['no_leidos'], 1)
        entrada = next(c for c in cuenta['carpetas'] if c['tipo'] == 'entrada')
        self.assertEqual((entrada['id'], entrada['no_leidos']), (self.entrada.pk, 1))

    def test_bandeja_por_hilos_paginada(self):
        for i in range(30):
            crear_mensaje(self.informes, 'entrada', de=f'c{i}@cliente.example', asunto=f'Pedido {i}', texto='Hola')
        api = self.como(self.gestor)
        url = self.url('correo_hilos', 'informes', self.entrada.pk)
        r = api.get(url).json()
        self.assertEqual((r['pagina'], r['paginas'], r['por_pagina'], r['total']), (1, 2, 20, 31))
        self.assertEqual((r['desde'], r['hasta'], r['hay_mas']), (1, 20, True))
        self.assertEqual(len(r['resultados']), 20)
        self.assertEqual(r['resultados'][0]['asunto'], 'Pedido 29')  # más reciente primero
        r2 = api.get(url, {'p': 2}).json()
        self.assertEqual((len(r2['resultados']), r2['desde'], r2['hasta'], r2['hay_mas']), (11, 21, 31, False))
        self.assertFalse({f['id'] for f in r['resultados']} & {f['id'] for f in r2['resultados']})
        self.assertEqual(len(api.get(url, {'por_pagina': 50}).json()['resultados']), 31)
        self.assertEqual(api.get(url, {'por_pagina': 500}).json()['por_pagina'], 50)
        self.assertEqual(api.get(url, {'por_pagina': 'x'}).json()['por_pagina'], 20)
        fila = r2['resultados'][-1]
        self.assertEqual(fila['id'], self.m.hilo_id)
        self.assertEqual(fila['de'], {'nombre': 'Ana Cliente', 'correo': 'ana@cliente.example'})
        self.assertEqual(fila['extracto'], 'Necesitamos ensayar 12 probetas de concreto.')
        self.assertTrue(fila['no_leido'] and fila['adjuntos'])
        self.assertEqual(fila['tipos_adjunto'], ['PDF'])
        self.assertIsNone(fila['asignacion'])

    def test_leer_hilo_lo_marca_leido_y_registra_que_lo_abrio(self):
        r = self.como(self.lector).get(self.url('correo_hilo', self.m.hilo_id))
        self.assertEqual(r.status_code, 200)
        datos = r.json()
        self.assertEqual(datos['cuenta']['slug'], 'informes')
        self.assertFalse(datos['puede_gestionar'])
        (m,) = datos['mensajes']
        self.assertTrue(m['nuevo'])
        self.assertIn('12 probetas', m['cuerpo_html'])
        self.assertEqual(m['adjuntos'][0]['nombre'], 'planos.pdf')
        self.assertNotIn('eml', m)
        self.m.refresh_from_db()
        self.assertTrue(self.m.leido)
        self.assertTrue(EventoMensaje.objects.filter(hilo=self.m.hilo, tipo=EventoMensaje.ABRIO, usuario=self.lector).exists())
        self.assertFalse(self.como(self.lector).get(self.url('correo_hilo', self.m.hilo_id)).json()['mensajes'][0]['nuevo'])

    def test_html_limpio_sin_scripts_ni_imagenes_remotas(self):
        malo = crear_mensaje(
            self.informes, 'entrada', de='x@cliente.example', asunto='Raro',
            html='<p onclick="robar()">Hola</p><script>alert(1)</script>'
                 '<img src="https://rastreo.example/pixel.gif"><a href="javascript:alert(1)">clic</a>',
        )
        m = self.como(self.gestor).get(self.url('correo_hilo', malo.hilo_id)).json()['mensajes'][0]
        html = m['cuerpo_html']
        for prohibido in ('<script', 'onclick', 'javascript:', 'src="https://rastreo.example'):
            self.assertNotIn(prohibido, html)
        self.assertTrue(m['imagenes_remotas_bloqueadas'])

    def test_aviso_de_posible_suplantacion(self):
        dudoso = crear_mensaje(self.informes, 'entrada', de='gerente@falso.example', asunto='Urgente', texto='Paga ya',
                               sin_verificar=True)
        m = self.como(self.gestor).get(self.url('correo_hilo', dudoso.hilo_id)).json()['mensajes'][0]
        self.assertTrue(m['sin_verificar'])

    def test_imagen_del_cuerpo_cid_con_enlace_absoluto_firmado(self):
        con_imagen = crear_mensaje(
            self.informes, 'entrada', de='x@cliente.example', asunto='Foto', html='<p><img src="cid:foto1"></p>',
            adjuntos=[('foto.png', 'image/png', b'\x89PNG', '<foto1>', True)],
        )
        m = self.como(self.gestor).get(self.url('correo_hilo', con_imagen.hilo_id)).json()['mensajes'][0]
        self.assertIn('src="http://email.localhost', m['cuerpo_html'])
        self.assertEqual(m['adjuntos'], [])  # las incrustadas no salen como adjunto

    def test_enlace_de_adjunto_firmado(self):
        adjunto = self.m.adjuntos.get()
        r = self.como(self.lector).get(self.url('correo_adjunto_enlace', adjunto.pk))
        self.assertEqual(r.status_code, 200)
        datos = r.json()
        self.assertEqual((datos['nombre'], datos['expira_en']), ('planos.pdf', 300))
        url = urlparse(datos['url'])
        self.assertEqual(url.hostname, 'email.localhost')
        self.assertEqual(adjunto_de_token(url.path.rstrip('/').split('/')[-1]), adjunto.pk)


class AccionesTests(BaseAPICorreo):
    def test_marcar_no_leido_y_leido(self):
        api = self.como(self.gestor)
        r = api.post(self.url('correo_leido', self.m.hilo_id), {'leido': True}, format='json')
        self.assertEqual(r.json(), {'leido': True, 'mensajes': 1})
        self.m.refresh_from_db()
        self.assertTrue(self.m.leido)
        api.post(self.url('correo_leido', self.m.hilo_id), {'leido': False}, format='json')
        self.m.refresh_from_db()
        self.assertFalse(self.m.leido)

    def test_asignar_y_atendido_quedan_en_la_bitacora(self):
        api = self.como(self.gestor)
        r = api.post(self.url('correo_asignar', self.m.hilo_id), {'usuario_id': self.jefe.pk}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['asignacion']['asignado_a']['nombre'], 'Jorge Jefe')
        r = api.post(self.url('correo_atendido', self.m.hilo_id), {'atendido': True}, format='json')
        self.assertEqual(r.json()['asignacion']['estado'], 'atendido')
        # Repetir no cambia nada (la app puede reintentar sin miedo).
        api.post(self.url('correo_atendido', self.m.hilo_id), {'atendido': True}, format='json')
        self.assertEqual(EventoMensaje.objects.filter(hilo=self.m.hilo, tipo=EventoMensaje.ATENDIO).count(), 1)
        self.assertTrue(EventoMensaje.objects.filter(hilo=self.m.hilo, tipo=EventoMensaje.ASIGNO).exists())
        api.post(self.url('correo_atendido', self.m.hilo_id), {'atendido': False}, format='json')
        self.assertEqual(Asignacion.objects.get(hilo=self.m.hilo).estado, Asignacion.PENDIENTE)
        r = api.post(self.url('correo_asignar', self.m.hilo_id), {'usuario_id': None}, format='json')
        self.assertEqual(r.json(), {'asignacion': None})

    def test_no_asigna_a_quien_no_gestiona_la_cuenta(self):
        for usuario in (self.lector, self.ajeno):
            r = self.como(self.gestor).post(self.url('correo_asignar', self.m.hilo_id), {'usuario_id': usuario.pk}, format='json')
            self.assertEqual(r.status_code, 400)
        self.assertFalse(Asignacion.objects.exists())


class ResponderTests(BaseAPICorreo):
    def test_responder_igual_que_la_web(self):
        Firma.objects.create(nombre='Firma', html='<p>Gina · Grupo VICAF</p>', usuario=self.gestor, para_respuestas=True)
        r = self.responder(self.gestor, self.m.hilo_id)
        self.assertEqual(r.status_code, 202, r.content)
        datos = r.json()
        self.assertEqual(datos['para'], [{'nombre': 'Ana Cliente', 'correo': 'ana@cliente.example'}])
        self.assertEqual(datos['asunto'], 'RE: Cotización de compresión de probetas')
        enviado = Mensaje.objects.get(pk=datos['id'])
        self.assertEqual(enviado.estado_envio, Mensaje.ENVIADO)  # Celery en modo eager en pruebas
        self.assertEqual(enviado.carpeta.tipo, 'enviados')
        self.assertEqual(enviado.hilo_id, self.m.hilo_id)
        self.assertEqual(enviado.de, 'informes@grupovicaf.com')
        self.assertEqual(enviado.in_reply_to, '<orig-1@cliente.example>')
        self.assertEqual(enviado.creado_por, self.gestor)
        self.assertIn('Con gusto le enviamos la oferta.', enviado.cuerpo_html)
        self.assertIn('Gina · Grupo VICAF', enviado.cuerpo_html)
        self.assertIn('<blockquote', enviado.cuerpo_html)
        self.assertIn('12 probetas', enviado.cuerpo_html)
        self.assertTrue(EventoMensaje.objects.filter(hilo=self.m.hilo, tipo=EventoMensaje.RESPONDIO,
                                                     usuario=self.gestor).exists())

    def test_responder_a_todos_y_destinatarios_propios(self):
        con_cc = crear_mensaje(
            self.informes, 'entrada', de='ana@cliente.example', asunto='Con copia', texto='Hola',
            para=[{'nombre': '', 'correo': 'informes@grupovicaf.com'}, {'nombre': '', 'correo': 'b@cliente.example'}],
            cc=[{'nombre': '', 'correo': 'c@cliente.example'}],
        )
        r = self.responder(self.gestor, con_cc.hilo_id, modo='responder_todos').json()
        self.assertEqual([p['correo'] for p in r['para']], ['ana@cliente.example', 'b@cliente.example'])
        self.assertEqual([p['correo'] for p in r['cc']], ['c@cliente.example'])
        r = self.responder(self.gestor, con_cc.hilo_id, mensaje_id=con_cc.pk, para=['otra@cliente.example'], cc=[]).json()
        self.assertEqual(([p['correo'] for p in r['para']], r['cc']), (['otra@cliente.example'], []))

    def test_reenviar_pide_destinatario_y_conserva_adjuntos(self):
        r = self.responder(self.gestor, self.m.hilo_id, modo='reenviar')
        self.assertEqual(r.status_code, 400)
        self.assertIn('para', r.json())
        r = self.responder(self.gestor, self.m.hilo_id, modo='reenviar', para=['obra@cliente.example'])
        self.assertEqual(r.status_code, 202)
        reenviado = Mensaje.objects.get(pk=r.json()['id'])
        self.assertTrue(reenviado.asunto.startswith('RV: '))
        self.assertEqual(list(reenviado.adjuntos.values_list('nombre', flat=True)), ['planos.pdf'])

    def test_reenviar_sin_comentario(self):
        r = self.responder(self.gestor, self.m.hilo_id, modo='reenviar', texto='', para=['obra@cliente.example'])
        self.assertEqual(r.status_code, 202)
        self.assertIn('Mensaje reenviado', Mensaje.objects.get(pk=r.json()['id']).cuerpo_html)

    def test_html_de_la_app_se_sanitiza(self):
        r = self.responder(self.gestor, self.m.hilo_id, texto='', html='<p>Listo</p><script>alert(1)</script>')
        enviado = Mensaje.objects.get(pk=r.json()['id'])
        self.assertIn('Listo', enviado.cuerpo_html)
        self.assertNotIn('<script', enviado.cuerpo_html)

    def test_texto_plano_se_escapa(self):
        r = self.responder(self.gestor, self.m.hilo_id, texto='Precio <b>especial</b>\n\nSaludos')
        enviado = Mensaje.objects.get(pk=r.json()['id'])
        self.assertIn('&lt;b&gt;especial', enviado.cuerpo_html)

    def test_validaciones(self):
        self.assertEqual(self.responder(self.gestor, self.m.hilo_id, texto='').status_code, 400)
        r = self.responder(self.gestor, self.m.hilo_id, para=['no-es-correo'])
        self.assertEqual(r.status_code, 400)
        self.assertIn('para', r.json())
        self.assertEqual(self.responder(self.gestor, self.m.hilo_id, modo='otro').status_code, 400)
        # mensaje_id de otro hilo
        self.assertEqual(self.responder(self.gestor, self.m.hilo_id, mensaje_id=self.m_lab.pk).status_code, 404)
        self.assertFalse(Mensaje.objects.exclude(estado_envio=Mensaje.RECIBIDO).exists())

    def test_reintento_con_la_misma_clave_no_envia_dos_veces(self):
        a = self.responder(self.gestor, self.m.hilo_id, clave='5f2c-uuid-1').json()
        b = self.responder(self.gestor, self.m.hilo_id, clave='5f2c-uuid-1').json()
        self.assertEqual(a['id'], b['id'])
        self.assertEqual(Mensaje.objects.filter(estado_envio=Mensaje.ENVIADO).count(), 1)

    def test_rebote_queda_como_fallido_en_el_hilo(self):
        r = self.responder(self.gestor, self.m.hilo_id, para=['nadie@falla.invalid'])
        enviado = Mensaje.objects.get(pk=r.json()['id'])
        self.assertEqual(enviado.estado_envio, Mensaje.FALLIDO)
        mensajes = self.como(self.gestor).get(self.url('correo_hilo', self.m.hilo_id)).json()['mensajes']
        self.assertEqual(mensajes[-1]['estado_envio'], 'fallido')
        self.assertNotIn('ultimo_error', mensajes[-1])

    def test_no_expone_credenciales_ni_cabeceras_de_envio(self):
        self.responder(self.gestor, self.m.hilo_id)
        texto = self.como(self.gestor).get(self.url('correo_hilo', self.m.hilo_id)).content.decode()
        for prohibido in ('SMTP', 'smtp', 'password', 'eml', 'message_id', 'Message-ID'):
            self.assertNotIn(prohibido, texto)

    def test_no_responde_desde_un_borrador(self):
        borrador = crear_mensaje(self.informes, 'borradores', de='informes@grupovicaf.com', asunto='Borrador',
                                 texto='a medias', estado=Mensaje.BORRADOR, hilo=self.m.hilo)
        self.assertEqual(self.responder(self.gestor, self.m.hilo_id, mensaje_id=borrador.pk).status_code, 404)
        self.assertNotIn(borrador.pk, [m['id'] for m in self.como(self.gestor).get(
            self.url('correo_hilo', self.m.hilo_id)).json()['mensajes']])



class RedactarTests(BaseAPICorreo):
    """v1.1: correo nuevo con adjuntos (HU-APP-06)."""

    def crear(self, usuario=None, **datos):
        datos.setdefault('cuenta', 'informes')
        return self.como(usuario or self.gestor).post(self.url('correo_borradores'), datos, format='json')

    def test_crear_guardar_adjuntar_y_enviar(self):
        Firma.objects.create(nombre='F', html='<p>Gina · VICAF</p>', usuario=self.gestor, para_nuevos=True)
        r = self.crear(para=['obra@cliente.example'], asunto='Programación de recojo', texto='Hola,\n\nPasamos el jueves.')
        self.assertEqual(r.status_code, 201, r.content)
        b = r.json()
        self.assertEqual((b['cuenta'], b['de'], b['asunto']), ('informes', 'informes@grupovicaf.com', 'Programación de recojo'))
        self.assertIn('Pasamos el jueves.', b['cuerpo_texto'])
        self.assertNotIn('Gina', b['cuerpo_texto'])
        self.assertIn('Gina · VICAF', b['firma_html'])
        api = self.como(self.gestor)

        r = api.patch(self.url('correo_borrador', b['id']), {'texto': 'Pasamos el viernes.', 'cc': ['jefe@cliente.example']},
                      format='json').json()
        self.assertEqual((r['cuerpo_texto'], r['cc'][0]['correo']), ('Pasamos el viernes.', 'jefe@cliente.example'))
        self.assertIn('Gina · VICAF', r['firma_html'])  # editar el texto no borra la firma

        archivo = SimpleUploadedFile('foto.jpg', b'\xff\xd8\xff jpeg', content_type='image/jpeg')
        r = api.post(self.url('correo_borrador_adjuntos', b['id']), {'archivo': archivo}, format='multipart')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['adjuntos'][0]['nombre'], 'foto.jpg')

        with self.captureOnCommitCallbacks(execute=True):
            r = api.post(self.url('correo_borrador_enviar', b['id']))
        self.assertEqual(r.status_code, 202)
        enviado = Mensaje.objects.get(pk=b['id'])
        self.assertEqual((enviado.estado_envio, enviado.carpeta.tipo), (Mensaje.ENVIADO, 'enviados'))
        self.assertIn('viernes', enviado.cuerpo_html)
        self.assertIn('Gina · VICAF', enviado.cuerpo_html)
        self.assertTrue(enviado.tiene_adjuntos)
        self.assertTrue(EventoMensaje.objects.filter(hilo=enviado.hilo, tipo=EventoMensaje.ENVIO).exists())
        # Ya no es borrador
        self.assertEqual(api.get(self.url('correo_borrador', b['id'])).status_code, 404)

    def test_permisos(self):
        self.assertEqual(self.crear(self.lector).status_code, 403)
        self.assertEqual(self.crear(self.ajeno).status_code, 404)
        self.assertEqual(self.crear(cuenta='').status_code, 400)
        b = self.crear().json()
        for usuario, codigo in ((self.lector, 403), (self.ajeno, 404)):
            api = self.como(usuario)
            self.assertEqual(api.get(self.url('correo_borrador', b['id'])).status_code, codigo)
            self.assertEqual(api.post(self.url('correo_borrador_enviar', b['id'])).status_code, codigo)
            self.assertEqual(api.delete(self.url('correo_borrador', b['id'])).status_code, codigo)
        # Un mensaje recibido no se edita como borrador.
        self.assertEqual(self.como(self.gestor).patch(self.url('correo_borrador', self.m.pk), {'asunto': 'x'},
                                                      format='json').status_code, 404)

    def test_enviar_sin_destinatario_y_limite_de_adjuntos(self):
        b = self.crear(asunto='Sin nadie').json()
        api = self.como(self.gestor)
        self.assertEqual(api.post(self.url('correo_borrador_enviar', b['id'])).status_code, 400)
        with mock.patch('api.correo.MAX_BYTES', 10):
            archivo = SimpleUploadedFile('grande.pdf', b'x' * 20, content_type='application/pdf')
            r = api.post(self.url('correo_borrador_adjuntos', b['id']), {'archivo': archivo}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(api.post(self.url('correo_borrador_adjuntos', b['id']), {}, format='multipart').status_code, 400)

    def test_quitar_adjunto_y_descartar(self):
        b = self.crear().json()
        api = self.como(self.gestor)
        archivo = SimpleUploadedFile('a.pdf', b'%PDF', content_type='application/pdf')
        adj = api.post(self.url('correo_borrador_adjuntos', b['id']), {'archivo': archivo}, format='multipart').json()['adjuntos'][0]
        r = api.delete(self.url('correo_borrador_adjunto', b['id'], adj['id']))
        self.assertEqual(r.json()['adjuntos'], [])
        self.assertEqual(api.delete(self.url('correo_borrador_adjunto', b['id'], adj['id'])).status_code, 404)
        self.assertEqual(api.delete(self.url('correo_borrador', b['id'])).status_code, 204)
        self.assertFalse(Mensaje.objects.filter(pk=b['id']).exists())

    def test_html_se_sanitiza(self):
        b = self.crear(html='<p>Hola</p><script>alert(1)</script>').json()
        self.assertNotIn('<script', Mensaje.objects.get(pk=b['id']).cuerpo_html)


class BuscarYContactosTests(BaseAPICorreo):
    def test_busca_solo_en_mis_cuentas(self):
        r = self.como(self.gestor).get(self.url('correo_buscar'), {'q': 'probetas'}).json()
        self.assertEqual([x['mensaje_id'] for x in r['resultados']], [self.m.pk])
        self.assertEqual(r['resultados'][0]['cuenta'], 'informes')
        r = self.como(self.gestor).get(self.url('correo_buscar'), {'q': 'Proctor'}).json()
        self.assertEqual(r['resultados'], [])  # está en Laboratorio, que no es suya
        r = self.como(self.ajeno).get(self.url('correo_buscar'), {'q': 'Proctor'}).json()
        self.assertEqual(r['total'], 1)

    def test_sin_filtros_no_lista_todo(self):
        r = self.como(self.gestor).get(self.url('correo_buscar')).json()
        self.assertEqual((r['total'], r['resultados']), (0, []))

    def test_filtro_adjunto(self):
        crear_mensaje(self.informes, 'entrada', de='z@cliente.example', asunto='Sin nada', texto='hola')
        r = self.como(self.gestor).get(self.url('correo_buscar'), {'adjunto': '1'}).json()
        self.assertEqual([x['mensaje_id'] for x in r['resultados']], [self.m.pk])

    def test_contactos_recientes(self):
        r = self.como(self.gestor).get(self.url('correo_contactos'), {'q': 'ana'})
        self.assertEqual(r.status_code, 200)
        self.assertIn('ana@cliente.example', [c['correo'] for c in r.json()])
        self.assertNotIn('obra@otra.example', [c['correo'] for c in self.como(self.gestor).get(
            self.url('correo_contactos')).json()])


class DeshacerEnvioTests(BaseAPICorreo):
    """HU-LIMS-62: la app deshace el envío igual que la web (vuelve a Borradores con todo)."""

    def test_enviar_borrador_y_deshacer(self):
        api = self.como(self.gestor)
        b = api.post(self.url('correo_borradores'), {'cuenta': 'informes', 'para': ['obra@cliente.example'],
                                                     'asunto': 'Informe', 'texto': 'Va el informe.'}, format='json').json()
        archivo = SimpleUploadedFile('informe.pdf', b'%PDF', content_type='application/pdf')
        api.post(self.url('correo_borrador_adjuntos', b['id']), {'archivo': archivo}, format='multipart')
        r = api.post(self.url('correo_borrador_enviar', b['id']))  # sin on_commit: sigue en la cola
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.json()['deshacer_segundos'], 10)

        r = api.post(self.url('correo_deshacer_envio', b['id']))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['id'], b['id'])
        self.assertIn('Va el informe.', r.json()['cuerpo_texto'])
        self.assertEqual([a['nombre'] for a in r.json()['adjuntos']], ['informe.pdf'])
        self.assertEqual(api.get(self.url('correo_borrador', b['id'])).status_code, 200)
        self.assertEqual(api.post(self.url('correo_deshacer_envio', b['id'])).status_code, 409)

    def test_respuesta_rapida_se_deshace_y_queda_como_borrador(self):
        api = self.como(self.gestor)
        r = api.post(self.url('correo_responder', self.m.hilo_id), {'texto': 'Le confirmo.'}, format='json')
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.json()['deshacer_segundos'], 10)
        pk = r.json()['id']
        self.assertEqual(self.como(self.jefe).post(self.url('correo_deshacer_envio', pk)).status_code, 409)
        self.assertEqual(self.como(self.ajeno).post(self.url('correo_deshacer_envio', pk)).status_code, 404)
        r = self.como(self.gestor).post(self.url('correo_deshacer_envio', pk))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['modo'], 'responder')
        self.assertNotIn('Necesitamos ensayar', r.json()['cuerpo_texto'])

    def test_ya_enviado_no_se_deshace(self):
        r = self.responder(self.gestor, self.m.hilo_id)  # con on_commit: sale enseguida
        r = self.como(self.gestor).post(self.url('correo_deshacer_envio', r.json()['id']))
        self.assertEqual(r.status_code, 409)
