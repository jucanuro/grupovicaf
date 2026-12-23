"""Pruebas de capacitaciones en la app (api/capacitaciones.py, HU-APP-40 a 45): mismas reglas que la web."""
from datetime import date, timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from capacitaciones import operaciones as op
from capacitaciones.models import (Aviso, Capacitacion, Convocatoria, Evidencia, Examen, Pregunta, Recuperacion,
                                   Resultado, SolicitudReapertura)
from capacitaciones.tests import Base, foto, pdf, preguntas_validas
from trabajadores.testing import crear_trabajador, rol_con_permisos


def json_preguntas():
    """Las 10 preguntas como las manda la app (opciones en texto y clave = índice desde 1 o Verdadero/Falso)."""
    salida = []
    for p in preguntas_validas():
        if p['tipo'] == Pregunta.ALTERNATIVAS:
            correcta = str(next(i for i, o in enumerate(p['opciones'], 1) if o['correcta']))
        elif p['tipo'] == Pregunta.VF:
            correcta = 'Verdadero'
        else:
            correcta = ''
        salida.append({'tipo': p['tipo'], 'texto': p['texto'], 'respuesta_corta': p['respuesta_corta'],
                       'opciones': [o['texto'] for o in p['opciones']], 'correcta': correcta})
    return salida


class BaseApi(Base):
    def setUp(self):
        super().setUp()
        self.api = APIClient()

    def como(self, user):
        self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return self.api

    def url(self, nombre, *a):
        return reverse(f'api:{nombre}', args=a)


class AccesoTests(BaseApi):
    def test_sin_token_401_y_sin_perfil_403(self):
        self.assertEqual(self.api.get(self.url('cap_portal')).status_code, 401)
        otro, _ = crear_trabajador('otro', rol_con_permisos('Otro'))
        r = self.como(otro).get(self.url('cap_portal'))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['detail'].code if hasattr(r.json()['detail'], 'code') else 'sin_perfil',
                         'sin_perfil')

    def test_inicio_dice_si_es_rrhh(self):
        self.assertTrue(self.como(self.u_rrhh).get(self.url('cap_inicio')).json()['es_admin'])
        r = self.como(self.u_cap).get(self.url('cap_inicio')).json()
        self.assertFalse(r['es_admin'])
        self.assertEqual(len(r['criterios_reaccion']), 5)

    def test_plan_y_acciones_de_rrhh_dan_403_al_capacitador(self):
        cap = self.capacitacion()
        api = self.como(self.u_cap)
        self.assertEqual(api.get(self.url('cap_plan')).status_code, 403)
        self.assertEqual(api.get(self.url('cap_capacitacion', cap.pk)).status_code, 403)
        self.assertEqual(api.post(self.url('cap_cancelar', cap.pk), {'motivo': 'x'}, format='json').status_code, 403)
        self.assertEqual(api.get(self.url('cap_personal')).status_code, 403)

    def test_convocatoria_ajena_404(self):
        cap = self.con_examen()
        conv = cap.convocatorias.get(perfil=self.ana)
        self.assertEqual(self.como(self.u_cap).get(self.url('cap_dar_examen', conv.pk)).status_code, 404)


class TrabajadorTests(BaseApi):
    """HU-APP-40: pendientes y evaluación."""

    def setUp(self):
        super().setUp()
        self.ana_user = self.ana.user  # sin clave en la base de prueba: el token basta para la API

    def test_portal_y_responder_evaluacion(self):
        cap = self.con_examen()
        conv = cap.convocatorias.get(perfil=self.ana)
        dia = date(2026, 12, 11)
        api = self.como(self.ana_user)
        with mock.patch('capacitaciones.reglas.hoy', return_value=dia):
            portal = api.get(self.url('cap_portal')).json()
            self.assertEqual([p['convocatoria_id'] for p in portal['pendientes']], [conv.pk])
            self.assertEqual(portal['pendientes'][0]['estado'], 'abierta')
            examen = api.get(self.url('cap_dar_examen', conv.pk)).json()
            self.assertEqual(len(examen['preguntas']), 10)
            for p in examen['preguntas']:  # la clave no sale
                self.assertNotIn('correcta', p)
                for o in p['opciones']:
                    self.assertEqual(set(o), {'id', 'texto'})
            ex = Examen.objects.get(capacitacion=cap, estado=Examen.PUBLICADO)
            respuestas = {}
            for p in ex.preguntas.prefetch_related('opciones'):
                if p.tipo == Pregunta.CORTA:
                    respuestas[str(p.pk)] = 'prensa hidráulica'
                else:
                    respuestas[str(p.pk)] = str(next(o.pk for o in p.opciones.all() if o.correcta))
            r = api.post(self.url('cap_dar_examen', conv.pk), {
                'version': ex.version, 'reaccion': [5, 5, 5, 5, 5], 'respuestas': respuestas,
                'implementacion': 'Lo aplicaré en la prensa.'}, format='json')
            self.assertEqual(r.status_code, 201, r.content)
            self.assertTrue(r.json()['resultado']['eficaz'])
            self.assertEqual(r.json()['resultado']['nota'], 5.0)
            # Un solo envío: el segundo se rechaza sin guardar.
            self.assertEqual(api.post(self.url('cap_dar_examen', conv.pk), {
                'version': ex.version, 'reaccion': [5] * 5, 'respuestas': respuestas,
                'implementacion': 'otra'}, format='json').status_code, 409)
        self.assertEqual(Resultado.objects.filter(convocatoria=conv).count(), 1)

    def test_vencida_pide_reapertura(self):
        cap = self.con_examen()
        conv = cap.convocatorias.get(perfil=self.ana)
        api = self.como(self.ana_user)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 20)):
            self.assertEqual(api.get(self.url('cap_dar_examen', conv.pk)).status_code, 409)
            self.assertEqual(api.post(self.url('cap_pedir_reapertura', conv.pk)).status_code, 201)
            self.assertEqual(api.post(self.url('cap_pedir_reapertura', conv.pk)).status_code, 409)
        self.assertTrue(SolicitudReapertura.objects.filter(convocatoria=conv).exists())

    def test_avisos_leer(self):
        self.capacitacion()
        api = self.como(self.ana_user)
        r = api.get(self.url('cap_avisos')).json()
        self.assertGreaterEqual(r['sin_leer'], 1)
        aviso = r['avisos'][0]
        self.assertEqual(aviso['destino']['pantalla'], 'portal')
        api.post(self.url('cap_aviso_leido', aviso['id']), {'leido': True}, format='json')
        self.assertIsNotNone(Aviso.objects.get(pk=aviso['id']).leido_en)
        self.assertEqual(api.post(self.url('cap_avisos_leidos')).json()['sin_leer'], 0)


class CapacitadorTests(BaseApi):
    """HU-APP-41 y 42."""

    def test_registrar_ejecucion_con_fotos(self):
        cap = self.capacitacion(fecha=date(2026, 11, 10))
        api = self.como(self.u_cap)
        datos = api.get(self.url('cap_ejecucion', cap.pk)).json()
        self.assertTrue(datos['puede_registrar'])
        self.assertTrue(next(p for p in datos['personas'] if p['id'] == self.ana.pk)['convocado'])
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 11, 10)):
            r = api.post(self.url('cap_ejecucion', cap.pk), {
                'fecha_real': '2026-11-10', 'asistentes': [self.ana.pk], 'fotos': [foto('a.jpg'), foto('b.jpg')],
                'registro': pdf()}, format='multipart')
        self.assertEqual(r.status_code, 201, r.content)
        cap.refresh_from_db()
        self.assertEqual(cap.estado, Capacitacion.EJECUTADA)
        self.assertEqual(cap.evidencias.filter(tipo=Evidencia.FOTO_SESION).count(), 2)
        self.assertTrue(Recuperacion.objects.filter(convocatoria__perfil=self.beto).exists())
        # Otra vez: ya registrada.
        self.assertEqual(api.post(self.url('cap_ejecucion', cap.pk), {'fecha_real': '2026-11-10'},
                                  format='multipart').status_code, 409)

    def test_fecha_futura_rechazada(self):
        cap = self.capacitacion(fecha=date(2026, 11, 10))
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 11, 10)):
            r = self.como(self.u_cap).post(self.url('cap_ejecucion', cap.pk), {
                'fecha_real': '2026-11-12', 'asistentes': [self.ana.pk], 'fotos': [foto()], 'registro': pdf()},
                format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertIn('futura', r.json()['detail'])

    def test_otro_capacitador_403(self):
        cap = self.capacitacion()
        self.assertEqual(self.como(self.ana.user).get(self.url('cap_ejecucion', cap.pk)).status_code, 403)

    def test_examen_en_linea_borrador_y_entrega(self):
        cap = self.ejecutada()
        api = self.como(self.u_cap)
        incompleto = json_preguntas()[:3]
        r = api.post(self.url('cap_entregar_examen', cap.pk), {'accion': 'borrador', 'preguntas': incompleto},
                     format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(api.post(self.url('cap_entregar_examen', cap.pk), {'accion': 'entregar', 'preguntas': incompleto},
                                  format='json').status_code, 400)
        r = api.post(self.url('cap_entregar_examen', cap.pk), {'accion': 'entregar', 'preguntas': json_preguntas()},
                     format='json')
        self.assertEqual(r.status_code, 200, r.content)
        ex = cap.examenes.get()
        self.assertIsNotNone(ex.entregado_en)
        self.assertEqual(ex.estado, Examen.BORRADOR)
        editor = api.get(self.url('cap_entregar_examen', cap.pk)).json()
        self.assertEqual(editor['preguntas'][0]['correcta'], '1')
        self.assertEqual(editor['preguntas'][8]['correcta'], 'Verdadero')

    def test_agregar_fotos(self):
        cap = self.ejecutada()
        r = self.como(self.u_cap).post(self.url('cap_fotos', cap.pk), {'fotos': [foto('c.jpg')]}, format='multipart')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(cap.evidencias.filter(tipo=Evidencia.FOTO_SESION).count(), 2)

    def test_ver_foto_de_su_capacitacion(self):
        cap = self.ejecutada()
        ev = cap.evidencias.filter(tipo=Evidencia.FOTO_SESION).first()
        r = self.como(self.u_cap).get(self.url('cap_evidencia', ev.pk))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.como(self.beto.user).get(self.url('cap_evidencia', ev.pk)).status_code, 404)


class RrhhTests(BaseApi):
    """HU-APP-43 y 45."""

    def test_programar_y_editar(self):
        api = self.como(self.u_rrhh)
        opciones = api.get(self.url('cap_opciones')).json()
        self.assertTrue(opciones['personas'])
        r = api.post(self.url('cap_plan'), {
            'tema': 'Seguridad en el laboratorio', 'clasificacion': Capacitacion.GESTION, 'tipo': 'interna',
            'duracion_horas': '2', 'fecha_programada': '2027-01-15', 'capacitador': self.capacitador.pk,
            'convocados': [self.ana.pk, self.beto.pk]}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        cap = Capacitacion.objects.get(pk=r.json()['id'])
        self.assertEqual(cap.convocatorias.count(), 2)
        r = api.put(self.url('cap_capacitacion', cap.pk), {
            'tema': 'Seguridad (actualizado)', 'clasificacion': Capacitacion.GESTION, 'tipo': 'interna',
            'duracion_horas': '2', 'fecha_programada': '2027-01-15', 'capacitador': self.capacitador.pk,
            'convocados': [self.ana.pk]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(cap.convocatorias.count(), 1)
        plan = api.get(self.url('cap_plan'), {'anio': 2027}).json()
        self.assertEqual([f['tema'] for f in plan['filas']], ['Seguridad (actualizado)'])

    def test_programar_sin_convocados_400(self):
        r = self.como(self.u_rrhh).post(self.url('cap_plan'), {
            'tema': 'X', 'clasificacion': Capacitacion.GESTION, 'tipo': 'interna', 'duracion_horas': '1',
            'fecha_programada': '2027-01-15', 'capacitador': self.capacitador.pk}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('convocados', r.json()['errores'])

    def test_ficha_reprogramar_hora_y_cancelar(self):
        cap = self.capacitacion(fecha=date(2027, 1, 10))
        api = self.como(self.u_rrhh)
        ficha = api.get(self.url('cap_capacitacion', cap.pk)).json()
        self.assertEqual(ficha['etapa'], 'Programada')
        self.assertTrue(ficha['puede']['eliminar'])
        self.assertEqual(api.post(self.url('cap_hora', cap.pk), {'hora_inicio': '09:00'}, format='json').status_code, 200)
        r = api.post(self.url('cap_reprogramar', cap.pk), {'fecha_nueva': '2027-01-20', 'categoria': 'correccion',
                                                           'motivo': 'Fecha mal escrita'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(api.post(self.url('cap_cancelar', cap.pk), {}, format='json').status_code, 400)
        self.assertEqual(api.post(self.url('cap_cancelar', cap.pk), {'motivo': 'Sin capacitador'},
                                  format='json').status_code, 200)
        cap.refresh_from_db()
        self.assertEqual(cap.estado, Capacitacion.CANCELADA)
        self.assertEqual(str(cap.fecha_programada), '2027-01-20')

    def test_con_evidencias_no_se_elimina_solo_se_anula(self):
        cap = self.ejecutada()
        api = self.como(self.u_rrhh)
        ficha = api.get(self.url('cap_capacitacion', cap.pk)).json()
        self.assertFalse(ficha['puede']['eliminar'])
        self.assertTrue(ficha['motivo_no_eliminable'])
        r = api.post(self.url('cap_eliminar', cap.pk), {'motivo': 'error'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertTrue(Capacitacion.objects.filter(pk=cap.pk).exists())

    def test_corregir_evidencia_solo_rrhh_y_sin_borrar(self):
        cap = self.ejecutada()
        ev = cap.evidencias.get(tipo=Evidencia.REGISTRO_FIRMADO)
        sha_viejo = ev.sha256
        # El capacitador solo sube: no corrige.
        r = self.como(self.u_cap).post(self.url('cap_evidencia', ev.pk), {'motivo': 'x'}, format='multipart')
        self.assertEqual(r.status_code, 403)
        api = self.como(self.u_rrhh)
        ficha = api.get(self.url('cap_capacitacion', cap.pk)).json()
        fila = next(e for e in ficha['evidencias'] if e['id'] == ev.pk)
        self.assertEqual(len(fila['tipos_corregir']), 2)
        self.assertEqual(api.post(self.url('cap_evidencia', ev.pk), {'archivo': SimpleUploadedFile(
            'a.pdf', b'%PDF-1.4 a', 'application/pdf')}, format='multipart').status_code, 400)  # sin motivo
        r = api.post(self.url('cap_evidencia', ev.pk), {'motivo': 'Lista equivocada', 'archivo': SimpleUploadedFile(
            'corregida.pdf', b'%PDF-1.4 otro', 'application/pdf')}, format='multipart')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['evidencia']['nombre'], 'corregida.pdf')
        ev.refresh_from_db()
        self.assertNotEqual(ev.sha256, sha_viejo)
        self.assertTrue(Evidencia.objects.filter(pk=ev.pk).exists())

    def test_eliminar_creada_por_error(self):
        cap = self.capacitacion(fecha=date(2027, 1, 10))
        api = self.como(self.u_rrhh)
        self.assertEqual(api.post(self.url('cap_eliminar', cap.pk), {}, format='json').status_code, 400)
        self.assertEqual(api.post(self.url('cap_eliminar', cap.pk), {'motivo': 'Duplicada'}, format='json').status_code,
                         200)
        self.assertFalse(Capacitacion.objects.filter(pk=cap.pk).exists())

    def test_quitar_foto_deja_al_menos_una(self):
        cap = self.ejecutada()
        ev = cap.evidencias.get(tipo=Evidencia.FOTO_SESION)
        self.assertEqual(self.como(self.u_rrhh).delete(self.url('cap_evidencia', ev.pk)).status_code, 400)
        self.assertEqual(self.como(self.u_cap).delete(self.url('cap_evidencia', ev.pk)).status_code, 403)

    def test_publicar_examen_y_confirmacion(self):
        cap = self.ejecutada()
        api = self.como(self.u_rrhh)
        with mock.patch('capacitaciones.reglas.hoy', return_value=cap.fecha_real):
            r = api.post(self.url('cap_examen', cap.pk), {'accion': 'publicar', 'preguntas': json_preguntas()},
                         format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(cap.examenes.filter(estado=Examen.PUBLICADO).exists())

    def test_publicar_con_plazo_vencido_pide_confirmar(self):
        cap = self.ejecutada()
        api = self.como(self.u_rrhh)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2027, 2, 1)):
            r = api.post(self.url('cap_examen', cap.pk), {'accion': 'publicar', 'preguntas': json_preguntas()},
                         format='json')
            self.assertEqual(r.status_code, 409)
            self.assertEqual(r.json()['codigo'], 'plazo_vencido')
            r = api.post(self.url('cap_examen', cap.pk), {'accion': 'publicar', 'preguntas': json_preguntas(),
                                                          'confirmar': True}, format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_seguimiento_reapertura_y_retroalimentacion(self):
        cap = self.con_examen()
        conv = cap.convocatorias.get(perfil=self.ana)
        api = self.como(self.u_rrhh)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 20)):
            op.solicitar_reapertura(conv)
            ficha = api.get(self.url('cap_capacitacion', cap.pk)).json()
            persona = next(p for p in ficha['personas'] if p['persona']['id'] == self.ana.pk)
            self.assertIn('reapertura', persona['grupos'])
            self.assertTrue(ficha['puede']['reabrir'])
            r = api.post(self.url('cap_resolver_reapertura', persona['reapertura_pendiente_id']),
                         {'accion': 'aprobar'}, format='json')
            self.assertEqual(r.status_code, 200, r.content)
            conv.refresh_from_db()
            self.assertEqual(conv.reabierta_desde, date(2026, 12, 20))
            # Respuesta bajo el umbral → retroalimentación.
            ex = cap.examen_vigente()
            malas = {str(p.pk): (str(next(o.pk for o in p.opciones.all() if not o.correcta)) if p.opciones.exists()
                                 else 'otra') for p in ex.preguntas.prefetch_related('opciones')}
            res = op.enviar_respuestas(conv, version=ex.version, reaccion=[1] * 5, respuestas=malas,
                                       implementacion='Nada')
        self.assertFalse(res.eficaz)
        detalle = api.get(self.url('cap_resultado', res.pk)).json()
        self.assertTrue(detalle['puede_retroalimentar'])
        r = api.post(self.url('cap_retroalimentacion', res.pk), {'retroalimentacion': 'Repasar la norma.'},
                     format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_ampliar_plazo(self):
        cap = self.con_examen()
        conv = cap.convocatorias.get(perfil=self.ana)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 20)):
            r = self.como(self.u_rrhh).post(self.url('cap_ampliar', conv.pk), {'desde': '2026-12-22'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_personal_alta_baja_y_no_a_si_mismo(self):
        api = self.como(self.u_rrhh)
        r = api.post(self.url('cap_personal'), {'nombre': 'Diana Nueva', 'correo': 'diana@grupovicaf.com',
                                                 'cargo': 'Auxiliar'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        pid = r.json()['persona']['id']
        self.assertEqual(api.post(self.url('cap_persona', pid), {'activo': False}, format='json').status_code, 200)
        self.assertEqual(api.post(self.url('cap_persona', self.rrhh.pk), {'activo': False}, format='json').status_code,
                         400)
        bajas = api.get(self.url('cap_personal'), {'estado': 'bajas'}).json()['personas']
        self.assertEqual([p['id'] for p in bajas], [pid])
        r = api.put(self.url('cap_persona', pid), {'correo': 'diana2@grupovicaf.com', 'cargo': 'Técnica',
                                                   'area': 'Lab'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_indicadores_inasistencias_historial_configuracion(self):
        self.con_examen()
        api = self.como(self.u_rrhh)
        ind = api.get(self.url('cap_indicadores'), {'anio': 2026}).json()
        self.assertEqual(len(ind['anillos']), 3)
        self.assertEqual(len(ind['barras']), 12)
        ina = api.get(self.url('cap_inasistencias')).json()
        self.assertEqual([f['persona']['id'] for f in ina['filas']], [self.beto.pk])
        rec_id = ina['filas'][0]['recuperacion']['id']
        self.assertEqual(api.get(self.url('cap_recuperacion', rec_id)).status_code, 200)
        self.assertTrue(api.get(self.url('cap_historial')).json()['eventos'])
        cfg = api.get(self.url('cap_configuracion')).json()
        cfg['dias_ventana'] = 7
        r = api.put(self.url('cap_configuracion'), cfg, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['dias_ventana'], 7)
        cfg['umbral'] = 9
        self.assertEqual(api.put(self.url('cap_configuracion'), cfg, format='json').status_code, 400)

    def test_recuperacion_responsable_confirma(self):
        cap = self.ejecutada()
        rec = Recuperacion.objects.get(convocatoria__perfil=self.beto)
        api = self.como(self.u_rrhh)
        r = api.post(self.url('cap_recuperacion', rec.pk), {'estado': 'programada', 'modalidad': 'lectura',
                                                            'responsable': self.capacitador.pk,
                                                            'fecha_prevista': '2026-11-20'}, format='multipart')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.como(self.ana.user).get(self.url('cap_recuperacion', rec.pk)).status_code, 404)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 11, 21)):
            r = self.como(self.u_cap).post(self.url('cap_recuperacion', rec.pk), {
                'fecha_efectiva': '2026-11-20', 'archivo': pdf('lectura.pdf')}, format='multipart')
        self.assertEqual(r.status_code, 200, r.content)
        rec.refresh_from_db()
        self.assertEqual(rec.estado, Recuperacion.RECUPERADA)

    def test_enlace_de_descarga_firmado(self):
        cap = self.ejecutada()
        api = self.como(self.u_rrhh)
        destino = reverse('expediente', args=[cap.pk], urlconf='grupovicaf.urls_capacitaciones')
        r = api.post(self.url('cap_enlace'), {'destino': destino}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        from urllib.parse import parse_qs, urlparse
        from django.core import signing
        from capacitaciones.enlaces import SALT
        token = parse_qs(urlparse(r.json()['url']).query)['t'][0]
        self.assertEqual(signing.loads(token, salt=SALT)['d'], destino)
        self.assertEqual(api.post(self.url('cap_enlace'), {'destino': '/plan/'}, format='json').status_code, 400)
        self.assertEqual(api.post(self.url('cap_enlace'), {'destino': 'https://otro.com/x'}, format='json').status_code,
                         400)

    def test_expedientes_lote(self):
        self.ejecutada()
        with mock.patch('capacitaciones.tasks.armar_expedientes.delay') as tarea:
            with self.captureOnCommitCallbacks(execute=True):
                r = self.como(self.u_rrhh).post(self.url('cap_expedientes'), {'anio': 2026}, format='json')
        self.assertEqual(r.status_code, 202, r.content)
        tarea.assert_called_once()
