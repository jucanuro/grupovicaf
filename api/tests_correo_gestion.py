"""Pruebas de la paridad con el correo de escritorio en la API (api/correo_gestion.py y lo nuevo de api/correo.py).

[Decisión Gerente 2026-12-05]: la app tiene todas las funciones del correo web. Las reglas son las
mismas de la web (correo.acciones, correo.gestion…): aquí se prueba que la API las respeta, sobre
todo el acceso (404 cuenta ajena, 403 solo lectura) y la bitácora.
"""
from datetime import timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from django.utils import timezone

from clientes.models import Cliente
from correo.mensajeria import carpeta, crear_mensaje
from correo.models import (
    Asignacion, Carpeta, Etiqueta, EventoMensaje, Firma, Mensaje, NotaInterna, PlantillaRespuesta, TareaCorreo,
    VinculoHilo,
)
from servicios.models import Cotizacion, Servicio
from trabajadores.models import TrabajadorProfile
from trabajadores.testing import rol_con_permisos

from .tests_correo import BaseAPICorreo


class AccionesTests(BaseAPICorreo):
    def accion(self, usuario, **datos):
        return self.como(usuario).post(self.url('correo_acciones'), datos, format='json')

    def test_archivar_y_devolver_y_papelera_definitiva(self):
        hilo = self.m.hilo_id
        r = self.accion(self.gestor, accion='archivar', hilos=[hilo])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['detail'], 'Archivados.')
        self.m.refresh_from_db()
        self.assertEqual(self.m.carpeta.tipo, 'archivados')
        self.assertTrue(EventoMensaje.objects.filter(hilo_id=hilo, tipo=EventoMensaje.ARCHIVO).exists())

        self.accion(self.gestor, accion='eliminar', mensajes=[self.m.pk])
        self.m.refresh_from_db()
        self.assertEqual(self.m.carpeta.tipo, 'papelera')
        r = self.accion(self.gestor, accion='eliminar', mensajes=[self.m.pk])
        self.assertEqual(r.json()['detail'], 'Eliminados definitivamente.')
        self.assertFalse(Mensaje.objects.filter(pk=self.m.pk).exists())

    def test_spam_no_leido_y_fijar(self):
        hilo = self.m.hilo_id
        self.accion(self.gestor, accion='spam', hilos=[hilo])
        self.m.refresh_from_db()
        self.assertEqual(self.m.carpeta.tipo, 'spam')
        self.accion(self.gestor, accion='no_spam', mensajes=[self.m.pk])
        self.m.refresh_from_db()
        self.assertEqual(self.m.carpeta.tipo, 'entrada')
        self.accion(self.gestor, accion='no_leido', hilos=[hilo])
        self.m.refresh_from_db()
        self.assertFalse(self.m.leido)
        self.assertEqual(self.accion(self.gestor, accion='fijar', hilos=[hilo]).json()['detail'], 'Conversaciones fijadas.')
        self.m.hilo.refresh_from_db()
        self.assertTrue(self.m.hilo.fijado)

    def test_mover_a_carpeta_personal_de_la_misma_cuenta(self):
        r = self.como(self.gestor).post(self.url('correo_carpetas', 'informes'), {'nombre': 'Obras 2026'}, format='json')
        self.assertEqual(r.status_code, 201)
        destino = r.json()['id']
        r = self.accion(self.gestor, accion='mover', hilos=[self.m.hilo_id], destino=destino)
        self.assertEqual(r.json()['detail'], 'Movidos a Obras 2026.')
        # Carpeta de otra cuenta: no.
        otra = carpeta(self.lab, 'entrada')
        r = self.accion(self.gestor, accion='mover', mensajes=[self.m.pk], destino=otra.pk)
        self.assertEqual(r.status_code, 400)

    def test_lector_no_actua_y_ajeno_no_toca_nada(self):
        self.assertEqual(self.accion(self.lector, accion='archivar', hilos=[self.m.hilo_id]).status_code, 403)
        r = self.accion(self.ajeno, accion='archivar', hilos=[self.m.hilo_id])
        self.assertEqual(r.status_code, 400)  # «No seleccionaste ningún correo»: no ve los de Informes
        self.m.refresh_from_db()
        self.assertEqual(self.m.carpeta.tipo, 'entrada')

    def test_carpeta_personal_se_borra_y_sus_correos_vuelven(self):
        k = Carpeta.objects.create(cuenta=self.informes, tipo=Carpeta.PERSONAL, nombre='Temporal', orden=200)
        self.accion(self.gestor, accion='mover', mensajes=[self.m.pk], destino=k.pk)
        r = self.como(self.gestor).delete(self.url('correo_carpeta', 'informes', k.pk))
        self.assertEqual(r.status_code, 204)
        self.m.refresh_from_db()
        self.assertEqual(self.m.carpeta.tipo, 'entrada')
        entrada = carpeta(self.informes, 'entrada')
        self.assertEqual(self.como(self.gestor).delete(self.url('correo_carpeta', 'informes', entrada.pk)).status_code, 404)
        self.assertEqual(self.como(self.lector).post(self.url('correo_carpetas', 'informes'), {'nombre': 'X'},
                                                     format='json').status_code, 403)


class SeguimientoTests(BaseAPICorreo):
    def test_estado_prioridad_plazo_y_responsable(self):
        hilo = self.m.hilo_id
        vence = (timezone.now() + timedelta(days=2)).replace(microsecond=0)
        r = self.como(self.gestor).post(self.url('correo_seguimiento', hilo), {
            'usuario_id': self.jefe.pk, 'estado': 'en_proceso', 'prioridad': 'alta', 'vence_en': vence.isoformat(),
        }, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        a = r.json()['asignacion']
        self.assertEqual(a['asignado_a']['id'], self.jefe.pk)
        self.assertEqual((a['estado'], a['estado_nombre'], a['prioridad']), ('en_proceso', 'En proceso', 'alta'))
        self.assertFalse(a['vencido'])
        tipos = set(EventoMensaje.objects.filter(hilo_id=hilo).values_list('tipo', flat=True))
        self.assertTrue({EventoMensaje.ASIGNO, EventoMensaje.ESTADO, EventoMensaje.PRIORIDAD, EventoMensaje.PLAZO} <= tipos)

        # Quitar el responsable deja el estado y el plazo.
        r = self.como(self.gestor).post(self.url('correo_seguimiento', hilo), {'usuario_id': None}, format='json')
        self.assertIsNone(r.json()['asignacion']['asignado_a'])
        self.assertEqual(Asignacion.objects.get(hilo_id=hilo).estado, 'en_proceso')

    def test_responsable_que_no_gestiona_400_y_lector_403(self):
        hilo = self.m.hilo_id
        r = self.como(self.gestor).post(self.url('correo_seguimiento', hilo), {'usuario_id': self.ajeno.pk}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.como(self.lector).post(self.url('correo_seguimiento', hilo), {'estado': 'cerrado'},
                                                     format='json').status_code, 403)

    def test_vencido_y_filtros_de_la_bandeja(self):
        hilo = self.m.hilo
        Asignacion.objects.create(hilo=hilo, estado='pendiente', prioridad='alta',
                                  vence_en=timezone.now() - timedelta(hours=1))
        e, _ = Etiqueta.objects.update_or_create(nombre='Rotura de probetas', defaults={'color': '#B91C1C'})
        hilo.etiquetas.add(e)
        api = self.como(self.gestor)
        fila = api.get(self.url('correo_hilos', 'informes', self.entrada.pk)).json()['resultados'][0]
        self.assertTrue(fila['vencido'])
        self.assertEqual(fila['etiquetas'], [{'id': e.pk, 'nombre': 'Rotura de probetas', 'color': '#B91C1C'}])
        self.assertIsNone(fila['asignacion']['asignado_a'])
        self.assertEqual(fila['mensaje_id'], self.m.pk)
        self.assertFalse(fila['borrador'])
        for filtro, n in (({'vencidos': '1'}, 1), ({'prioridad': 'baja'}, 0), ({'etiqueta': e.pk}, 1),
                          ({'asignado': 'ninguno'}, 1), ({'asignado': 'yo'}, 0)):
            r = api.get(self.url('correo_hilos', 'informes', self.entrada.pk), filtro)
            self.assertEqual(r.json()['total'], n, filtro)

    def test_hilo_trae_todo_el_panel_de_la_web(self):
        hilo = self.m.hilo
        NotaInterna.objects.create(hilo=hilo, autor=self.jefe, texto='Llamar al ingeniero')
        TareaCorreo.objects.create(hilo=hilo, titulo='Enviar oferta', responsable=self.gestor)
        PlantillaRespuesta.objects.update_or_create(nombre='Confirmar recepción', defaults={'cuerpo': '<p>{saludo}, recibimos su pedido.</p>', 'activa': True})
        d = self.como(self.gestor).get(self.url('correo_hilo', hilo.pk)).json()
        self.assertEqual(d['notas'][0]['texto'], 'Llamar al ingeniero')
        self.assertFalse(d['notas'][0]['puede_borrar'])  # la escribió otro y el gestor no administra
        self.assertEqual(d['tareas'][0]['titulo'], 'Enviar oferta')
        self.assertEqual(d['plantillas_rapidas'][0]['texto'], 'Confirmar recepción')
        self.assertIn('entrada', {k['tipo'] for k in d['carpetas']})
        self.assertTrue(any(e['tipo'] == EventoMensaje.ABRIO for e in d['eventos']))
        self.assertFalse(d['puede_cotizar'])
        self.assertIn('plazo_cuenta_horas', d)


class EtiquetasNotasTareasTests(BaseAPICorreo):
    def test_etiquetas(self):
        e, _ = Etiqueta.objects.get_or_create(nombre='Queja')
        api = self.como(self.gestor)
        self.assertIn('Queja', [x['nombre'] for x in api.get(self.url('correo_etiquetas')).json()])
        r = api.put(self.url('correo_hilo_etiquetas', self.m.hilo_id), {'ids': [e.pk], 'nueva': 'Urgente'}, format='json')
        self.assertEqual(sorted(x['nombre'] for x in r.json()), ['Queja', 'Urgente'])
        self.assertEqual(self.m.hilo.etiquetas.count(), 2)
        self.assertEqual(self.como(self.lector).put(self.url('correo_hilo_etiquetas', self.m.hilo_id), {'ids': []},
                                                    format='json').status_code, 403)

    def test_notas_solo_las_borra_su_autor_o_quien_administra(self):
        hilo = self.m.hilo_id
        r = self.como(self.gestor).post(self.url('correo_notas', hilo), {'texto': 'Pidió descuento'}, format='json')
        self.assertEqual(r.status_code, 201)
        nota = r.json()['id']
        nota_jefe = NotaInterna.objects.create(hilo_id=hilo, autor=self.jefe, texto='Ok')
        self.assertEqual(self.como(self.gestor).delete(self.url('correo_nota', hilo, nota_jefe.pk)).status_code, 403)
        self.assertEqual(self.como(self.jefe).delete(self.url('correo_nota', hilo, nota)).status_code, 204)
        self.assertEqual(self.como(self.gestor).post(self.url('correo_notas', hilo), {'texto': '  '},
                                                     format='json').status_code, 400)

    def test_tareas(self):
        hilo = self.m.hilo_id
        vence = timezone.now() + timedelta(days=1)
        r = self.como(self.gestor).post(self.url('correo_tareas', hilo), {
            'titulo': 'Mandar la oferta', 'responsable_id': self.jefe.pk, 'vence_en': vence.isoformat(), 'prioridad': 'alta',
        }, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        t = r.json()
        self.assertEqual((t['titulo'], t['responsable']['id'], t['prioridad'], t['hecha']),
                         ('Mandar la oferta', self.jefe.pk, 'alta', False))
        r = self.como(self.gestor).post(self.url('correo_tarea', hilo, t['id']), {'hecha': True}, format='json')
        self.assertTrue(r.json()['hecha'])
        # Sin título: el asunto; responsable ajeno a la cuenta: quien la crea.
        t2 = self.como(self.gestor).post(self.url('correo_tareas', hilo), {'responsable_id': self.ajeno.pk},
                                         format='json').json()
        self.assertEqual(t2['titulo'], self.m.hilo.asunto)
        self.assertEqual(t2['responsable']['id'], self.gestor.pk)
        filas = self.como(self.gestor).get(self.url('correo_vencimientos')).json()
        self.assertEqual([f['tipo'] for f in filas], [])  # la de fecha ya está hecha y la otra no tiene fecha


class VinculosCotizacionTests(BaseAPICorreo):
    def setUp(self):
        super().setUp()
        rol = rol_con_permisos('Comercial', 'correo.ver', 'cotizaciones.ver', 'cotizaciones.crear', 'clientes.ver')
        TrabajadorProfile.objects.filter(user=self.gestor).update(rol=rol)
        self.cliente = Cliente.objects.create(ruc='20601234567', razon_social='Constructora Andina SAC',
                                              correo_contacto='compras@andina.example')
        self.cot = Cotizacion.objects.create(cliente=self.cliente, numero_oferta='COT-2026-0042')
        self.probetas = Servicio.objects.create(codigo_facturacion='EC001', nombre='Compresión de probetas',
                                                precio_base=Decimal('25'))

    def test_vincular_por_codigo_y_quitar(self):
        hilo = self.m.hilo_id
        api = self.como(self.gestor)
        r = api.post(self.url('correo_vinculos', hilo), {'tipo': 'cotizacion', 'codigo': 'cot-2026-0042'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['codigo'], 'COT-2026-0042')
        self.assertIn('/servicios/', r.json()['url'])
        r = api.post(self.url('correo_vinculos', hilo), {'tipo': 'cotizacion', 'codigo': 'NO-EXISTE'}, format='json')
        self.assertEqual(r.status_code, 400)
        v = VinculoHilo.objects.get(hilo_id=hilo)
        self.assertEqual(api.get(self.url('correo_hilo', hilo)).json()['vinculos'][0]['tipo'], 'cotizacion')
        self.assertEqual(api.delete(self.url('correo_vinculo', hilo, v.pk)).status_code, 204)

    def test_propuesta_y_enlace_al_lims(self):
        hilo = self.m.hilo_id
        api = self.como(self.gestor)
        p = api.get(self.url('correo_cotizacion', hilo)).json()
        self.assertIn('items', p)
        self.assertIn('por_revisar', p)
        r = api.post(self.url('correo_cotizacion', hilo), {
            'cliente_id': self.cliente.pk, 'persona_contacto': 'Ana', 'items': [{'servicio_id': self.probetas.pk, 'cantidad': 12}],
        }, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        url = urlparse(r.json()['url'])
        self.assertEqual(url.path, '/servicios/cotizaciones/crear/')
        self.assertIn('desde_correo', parse_qs(url.query))
        self.assertTrue(self.como(self.gestor).get(self.url('correo_hilo', hilo)).json()['puede_cotizar'])
        # Sin cotizaciones.crear: 403 (el jefe gestiona pero su rol no cotiza).
        self.assertEqual(self.como(self.jefe).get(self.url('correo_cotizacion', hilo)).status_code, 403)
        self.assertEqual(self.como(self.jefe).get(self.url('correo_clientes')).status_code, 403)
        r = self.como(self.gestor).get(self.url('correo_clientes'), {'q': 'andina'})
        self.assertEqual(r.status_code, 200, r.content)
        clientes = r.json()
        self.assertEqual(clientes[0]['razon_social'], 'Constructora Andina SAC')

    def test_cotizaciones_para_adjuntar_y_contacto(self):
        api = self.como(self.gestor)
        self.assertEqual(api.get(self.url('correo_cotizaciones'), {'q': '0042'}).json()[0]['numero'], 'COT-2026-0042')
        ficha = api.get(self.url('correo_contacto'), {'correo': 'ana@cliente.example'}).json()
        self.assertEqual(ficha['total'], 1)
        self.assertEqual(ficha['historial'][0]['hilo_id'], self.m.hilo_id)
        self.assertEqual(api.get(self.url('correo_contacto'), {'correo': 'x'}).status_code, 404)
        # El ajeno no ve correos de Informes.
        self.assertEqual(self.como(self.ajeno).get(self.url('correo_contacto'), {'correo': 'ana@cliente.example'})
                         .json()['total'], 0)


class BorradorRespuestaTests(BaseAPICorreo):
    def test_responder_como_borrador_con_plantilla_firma_y_cita(self):
        PlantillaRespuesta.objects.update_or_create(nombre='Confirmar recepción', defaults={'cuerpo': '<p>{saludo}, recibimos su pedido.</p>', 'activa': True})
        plantilla = PlantillaRespuesta.objects.get(nombre='Confirmar recepción')
        firma = Firma.objects.create(nombre='Gina', html='<p>Gina Gestora · VICAF</p>', usuario=self.gestor)
        api = self.como(self.gestor)
        r = api.post(self.url('correo_borradores'), {'responder_a': self.m.pk, 'modo': 'responder',
                                                     'plantilla': plantilla.pk}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        b = r.json()
        self.assertEqual(b['modo'], 'responder')
        self.assertEqual(b['para'], [{'nombre': 'Ana Cliente', 'correo': 'ana@cliente.example'}])
        self.assertTrue(b['asunto'].startswith('RE: '))
        self.assertIn('Estimado/a Ana, recibimos su pedido.', b['cuerpo_texto'])
        self.assertEqual(b['original']['id'], self.m.pk)

        self.assertEqual([f['nombre'] for f in api.get(self.url('correo_firmas')).json()], ['Gina'])
        b = api.patch(self.url('correo_borrador', b['id']), {'firma_id': firma.pk}, format='json').json()
        self.assertIn('Gina Gestora', b['firma_html'])
        self.assertIn('recibimos su pedido', b['cuerpo_texto'])  # cambiar la firma no toca el texto
        b = api.patch(self.url('correo_borrador', b['id']), {'firma_id': None}, format='json').json()
        self.assertEqual(b['firma_html'], '')

        with self.captureOnCommitCallbacks(execute=True):
            r = api.post(self.url('correo_borrador_enviar', b['id']))
        self.assertEqual(r.status_code, 202)
        enviado = Mensaje.objects.get(pk=b['id'])
        self.assertEqual(enviado.hilo_id, self.m.hilo_id)
        self.assertIn('escribió:', enviado.cuerpo_html)  # cita del original, como la web
        self.assertEqual(enviado.in_reply_to, self.m.message_id)

    def test_reenviar_como_borrador_lleva_los_adjuntos(self):
        b = self.como(self.gestor).post(self.url('correo_borradores'), {'responder_a': self.m.pk, 'modo': 'reenviar'},
                                        format='json').json()
        self.assertEqual(b['modo'], 'reenviar')
        self.assertEqual(b['para'], [])
        self.assertEqual([a['nombre'] for a in b['adjuntos']], ['planos.pdf'])

    def test_lector_no_responde_y_ajeno_404(self):
        self.assertEqual(self.como(self.lector).post(self.url('correo_borradores'), {'responder_a': self.m.pk},
                                                     format='json').status_code, 403)
        self.assertEqual(self.como(self.ajeno).post(self.url('correo_borradores'), {'responder_a': self.m.pk},
                                                    format='json').status_code, 404)

    def test_firma_de_otro_404_y_borradores_en_la_bandeja(self):
        ajena = Firma.objects.create(nombre='Otra', html='<p>x</p>', usuario=self.ajeno)
        api = self.como(self.gestor)
        b = api.post(self.url('correo_borradores'), {'cuenta': 'informes', 'asunto': 'Hola'}, format='json').json()
        self.assertEqual(api.patch(self.url('correo_borrador', b['id']), {'firma_id': ajena.pk}, format='json').status_code, 404)
        borradores = carpeta(self.informes, 'borradores')
        fila = api.get(self.url('correo_hilos', 'informes', borradores.pk)).json()['resultados'][0]
        self.assertTrue(fila['borrador'])
        self.assertEqual(fila['mensaje_id'], b['id'])

    def test_reintentar_envio_fallido(self):
        m = crear_mensaje(self.informes, 'enviados', de='informes@grupovicaf.com', asunto='x', html='<p>x</p>',
                          estado=Mensaje.FALLIDO, para=[{'nombre': '', 'correo': 'a@falla.invalid'}])
        api = self.como(self.gestor)
        self.assertEqual(api.post(self.url('correo_reintentar', self.m.pk)).status_code, 400)
        r = api.post(self.url('correo_reintentar', m.pk))
        self.assertEqual(r.status_code, 202)
        self.assertEqual(Mensaje.objects.get(pk=m.pk).estado_envio, Mensaje.EN_COLA)
        self.assertEqual(self.como(self.lector).post(self.url('correo_reintentar', m.pk)).status_code, 403)

    def test_enlace_de_adjunto_trae_el_visor(self):
        adjunto = self.m.adjuntos.get()
        d = self.como(self.gestor).get(self.url('correo_adjunto_enlace', adjunto.pk)).json()
        self.assertIn('/ver/', d['url_ver'])
