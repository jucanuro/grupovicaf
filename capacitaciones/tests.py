"""Pruebas de capacitaciones (HU-LIMS-80 a 92). Cada clase cubre los criterios EARS de una HU."""
import re
import shutil
import tempfile
from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib.auth import authenticate
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from trabajadores.testing import crear_trabajador, rol_con_permisos

from . import acceso, archivos, operaciones as op, reglas
from .middleware import URLCONF
from .models import (Aviso, Capacitacion, CodigoAcceso, Convocatoria, EventoCapacitacion, Evidencia, Examen,
                     PerfilCapacitacion, Pregunta, Recuperacion, Resultado, SolicitudReapertura)

HOST = 'capacitaciones.localhost'
ALMACEN = tempfile.mkdtemp(prefix='cap_tests_')


def url(nombre, *args):
    return reverse(nombre, args=args, urlconf=URLCONF)


def foto(nombre='sesion.jpg'):
    return SimpleUploadedFile(nombre, b'\xff\xd8\xff' + b'0' * 200, content_type='image/jpeg')


def pdf(nombre='registro.pdf'):
    return SimpleUploadedFile(nombre, b'%PDF-1.4 prueba', content_type='application/pdf')


def preguntas_validas():
    salida = []
    for i in range(1, 11):
        if i == 9:
            salida.append({'tipo': Pregunta.VF, 'texto': 'La probeta se ensaya húmeda', 'respuesta_corta': '',
                           'opciones': [{'texto': 'Verdadero', 'correcta': True}, {'texto': 'Falso', 'correcta': False}]})
        elif i == 10:
            salida.append({'tipo': Pregunta.CORTA, 'texto': 'Norma del ensayo de compresión', 'respuesta_corta': 'Prensa hidráulica',
                           'opciones': []})
        else:
            salida.append({'tipo': Pregunta.ALTERNATIVAS, 'texto': f'Pregunta {i}', 'respuesta_corta': '',
                           'opciones': [{'texto': 'Correcta', 'correcta': True}, {'texto': 'Incorrecta', 'correcta': False},
                                        {'texto': '', 'correcta': False}]})
    return salida


@override_settings(CORREO_ALMACEN='local', CORREO_ALMACEN_DIR=ALMACEN, CAPACITACIONES_HOST=HOST,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', CORREO_ENVIO='simulado',
                   SITE_ROLE='lab', ROOT_URLCONF='grupovicaf.urls_lab')   # el CI también corre la suite con SITE_ROLE=web
class Base(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(ALMACEN, ignore_errors=True)

    def setUp(self):
        cache.clear()
        rol_rrhh = rol_con_permisos('RRHH', 'capacitaciones.administrar')
        rol_lab = rol_con_permisos('Tecnico')
        self.u_rrhh, t_rrhh = crear_trabajador('rrhh', rol_rrhh, 'Raquel RR. HH.')
        self.u_cap, t_cap = crear_trabajador('capacitador', rol_lab, 'Carlos Capacitador')
        self.rrhh = op.alta_persona(nombre='Raquel RR. HH.', correo='rrhh@grupovicaf.com', trabajador=t_rrhh)
        self.capacitador = op.alta_persona(nombre='Carlos', correo='carlos@grupovicaf.com', trabajador=t_cap)
        self.ana = op.alta_persona(nombre='Ana Técnica', correo='ana@grupovicaf.com', cargo='Técnica')
        self.beto = op.alta_persona(nombre='Beto Ayudante', correo='beto@grupovicaf.com')
        self.client.defaults['HTTP_HOST'] = HOST

    def entrar(self, perfil):
        self.client.force_login(perfil.user)

    def capacitacion(self, fecha=date(2026, 11, 10), convocados=None):
        cap = Capacitacion(tema='Ensayo de compresión ASTM C39', fecha_programada=fecha, capacitador=self.capacitador)
        return op.guardar_capacitacion(cap, convocados or [self.ana, self.beto], actor=self.u_rrhh)

    def ejecutada(self, fecha=date(2026, 11, 10), asistentes=None):
        cap = self.capacitacion(fecha)
        with mock.patch('capacitaciones.reglas.hoy', return_value=fecha):
            op.registrar_ejecucion(cap, fecha_real=fecha, asistentes=asistentes or [self.ana], fotos=[foto()],
                                   registro=pdf(), actor=self.u_cap)
        cap.refresh_from_db()
        return cap

    def con_examen(self, **kw):
        cap = self.ejecutada(**kw)
        with mock.patch('capacitaciones.reglas.hoy', return_value=cap.fecha_real):
            op.guardar_examen(cap, preguntas_validas(), publicar=True, actor=self.u_rrhh)
        return cap

    def respuestas_post(self, examen, buenas=10, reaccion=(4, 4, 4, 4, 4)):
        datos = {'version': examen.version, 'implementacion': 'Aplicaré el procedimiento.'}
        for i, n in enumerate(reaccion, 1):
            datos[f'reaccion_{i}'] = n
        for k, p in enumerate(examen.preguntas.prefetch_related('opciones')):
            acierta = k < buenas
            if p.tipo == Pregunta.CORTA:
                datos[f'p_{p.pk}'] = '  PRENSA   hidráulica ' if acierta else 'otra'
            else:
                datos[f'p_{p.pk}'] = str(next(o.pk for o in p.opciones.all() if o.correcta == acierta))
        return datos


class ReglasTests(TestCase):
    def test_ventana_mes_siguiente_cinco_dias_inclusivos(self):
        self.assertEqual(reglas.ventana(date(2026, 11, 10)), (date(2026, 12, 10), date(2026, 12, 14)))

    def test_ventana_ajusta_fin_de_mes(self):
        self.assertEqual(reglas.ventana(date(2027, 1, 31))[0], date(2027, 2, 28))
        self.assertEqual(reglas.ventana(date(2026, 12, 15))[0], date(2027, 1, 15))

    def test_reapertura_mueve_el_inicio(self):
        self.assertEqual(reglas.ventana(date(2026, 11, 10), desde=date(2027, 1, 5)),
                         (date(2027, 1, 5), date(2027, 1, 9)))

    def test_nota_del_piloto(self):
        self.assertEqual(reglas.nota([4] * 5, 8), Decimal('4.00'))
        self.assertEqual(reglas.nota([5] * 5, 10), Decimal('5.00'))
        self.assertEqual(reglas.nota([1, 2, 3, 4, 5], 7), Decimal('3.40'))

    def test_normaliza_respuesta_corta(self):
        self.assertEqual(reglas.normalizar('  ASTM   C39 '), reglas.normalizar('astm c39'))


class HostTests(Base):
    def test_host_de_capacitaciones_usa_su_urlconf_y_cabeceras(self):
        r = self.client.get('/ingresar/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['X-Robots-Tag'], 'noindex, nofollow')
        self.assertIn("frame-ancestors 'none'", r['Content-Security-Policy'])
        self.assertContains(r, 'Enviarme el código')

    def test_lims_no_cambia(self):
        r = self.client.get('/ingresar/', HTTP_HOST='localhost')
        self.assertEqual(r.status_code, 404)

    def test_sin_admin_en_capacitaciones(self):
        self.assertEqual(self.client.get('/admin/').status_code, 404)


class AccesoTests(Base):
    """HU-LIMS-80: código por correo, uso único, vencimiento, intentos, respuesta neutra."""

    def pedir(self, correo):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(url('ingresar'), {'correo': correo})

    def codigo_enviado(self):
        return re.search(r'\b(\d{6})\b', mail.outbox[-1].subject).group(1)

    def test_correo_desconocido_misma_respuesta_y_sin_envio(self):
        r = self.pedir('nadie@grupovicaf.com')
        self.assertRedirects(r, url('codigo'))
        self.assertEqual(len(mail.outbox), 0)
        r2 = self.pedir('ana@grupovicaf.com')
        self.assertRedirects(r2, url('codigo'))
        self.assertEqual(len(mail.outbox), 1)

    def test_envia_desde_capacitaciones_y_guarda_solo_hash(self):
        self.pedir('ANA@grupovicaf.com ')
        m = mail.outbox[0]
        self.assertIn('capacitaciones@grupovicaf.com', m.from_email)
        self.assertEqual(m.to, ['ana@grupovicaf.com'])
        codigo = self.codigo_enviado()
        guardado = CodigoAcceso.objects.get()
        self.assertNotIn(codigo, guardado.hash)
        self.assertEqual(len(guardado.hash), 64)

    def test_codigo_correcto_abre_sesion_y_es_de_un_uso(self):
        self.pedir('ana@grupovicaf.com')
        codigo = self.codigo_enviado()
        r = self.client.post(url('codigo'), {'codigo': codigo})
        self.assertRedirects(r, url('portal'))
        self.assertEqual(self.client.get(url('portal')).status_code, 200)
        self.assertTrue(EventoCapacitacion.objects.filter(accion='Ingreso con código').exists())
        self.client.logout()
        session = self.client.session
        session['cap_correo'] = 'ana@grupovicaf.com'
        session.save()
        r = self.client.post(url('codigo'), {'codigo': codigo})
        self.assertContains(r, 'no es válido')

    def test_codigo_nuevo_anula_el_anterior(self):
        self.pedir('ana@grupovicaf.com')
        primero = self.codigo_enviado()
        self.pedir('ana@grupovicaf.com')
        self.assertIsNone(acceso.validar_codigo('ana@grupovicaf.com', primero, self._req()))

    def test_vencido_no_sirve(self):
        self.pedir('ana@grupovicaf.com')
        codigo = self.codigo_enviado()
        CodigoAcceso.objects.update(vence=op.timezone.now() - op.timedelta(seconds=1))
        self.assertIsNone(acceso.validar_codigo('ana@grupovicaf.com', codigo, self._req()))

    def test_cinco_fallos_bloquean_y_anulan(self):
        self.pedir('ana@grupovicaf.com')
        codigo = self.codigo_enviado()
        malo = '000000' if codigo != '000000' else '111111'
        for _ in range(5):
            r = self.client.post(url('codigo'), {'codigo': malo})
        self.assertContains(r, 'Demasiados intentos')
        self.assertIsNone(acceso.validar_codigo('ana@grupovicaf.com', codigo, self._req()))

    def test_maximo_tres_pedidos_en_quince_minutos(self):
        for _ in range(5):
            self.pedir('ana@grupovicaf.com')
        self.assertEqual(len(mail.outbox), 3)

    def test_baja_no_recibe_codigo_ni_entra(self):
        op.cambiar_estado_persona(self.ana, False)
        self.pedir('ana@grupovicaf.com')
        self.assertEqual(len(mail.outbox), 0)
        self.entrar(self.ana)
        self.assertRedirects(self.client.get(url('portal')), url('ingresar'))

    def test_usuario_solo_capacitaciones_no_entra_al_lims(self):
        self.assertFalse(self.ana.user.has_usable_password())
        self.assertEqual(self.ana.trabajador.rol.nombre, op.ROL_SOLO_CAPACITACIONES)
        self.assertEqual(self.ana.trabajador.rol.permisos.count(), 0)
        self.assertIsNone(authenticate(username=self.ana.user.username, password=''))

    def _req(self):
        from django.test import RequestFactory
        return RequestFactory().post('/', REMOTE_ADDR='10.0.0.9')


class PersonalTests(Base):
    """HU-LIMS-81."""

    def test_correo_duplicado_rechazado(self):
        with self.assertRaises(ValidationError):
            op.alta_persona(nombre='Otra', correo='ANA@grupovicaf.com')

    def test_baja_conserva_historial_y_quita_de_no_dictadas(self):
        dictada = self.ejecutada()
        futura = self.capacitacion(date(2027, 3, 1))
        op.cambiar_estado_persona(self.ana, False)
        self.assertTrue(dictada.convocatorias.filter(perfil=self.ana).exists())
        self.assertFalse(futura.convocatorias.filter(perfil=self.ana).exists())

    def test_solo_rrhh_ve_personal(self):
        self.entrar(self.ana)
        self.assertEqual(self.client.get(url('personal')).status_code, 403)
        self.entrar(self.rrhh)
        self.assertContains(self.client.get(url('personal')), 'Ana Técnica')

    def test_alta_desde_pantalla(self):
        self.entrar(self.rrhh)
        r = self.client.post(url('persona_nueva'), {'nombre': 'Nuevo Ingreso', 'correo': 'nuevo@grupovicaf.com',
                                                    'cargo': 'Técnico', 'area': 'Laboratorio'})
        self.assertRedirects(r, url('personal'))
        self.assertTrue(PerfilCapacitacion.objects.filter(correo_acceso='nuevo@grupovicaf.com').exists())


class PlanTests(Base):
    """HU-LIMS-82 y 83."""

    def test_crear_convoca_y_avisa(self):
        self.entrar(self.rrhh)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(url('capacitacion_nueva'), {
                'tema': 'Seguridad en el laboratorio', 'tipo': 'interna', 'clasificacion': 'tecnica', 'hora_inicio': '09:00', 'duracion_horas': '2',
                'fecha_programada': '2027-01-20', 'capacitador': self.capacitador.pk, 'todos': 'on'})
        cap = Capacitacion.objects.get(tema='Seguridad en el laboratorio')
        self.assertRedirects(r, url('capacitacion', cap.pk))
        self.assertEqual(cap.convocatorias.count(), PerfilCapacitacion.objects.filter(activo=True).count())
        self.assertTrue(Aviso.objects.filter(perfil=self.ana, tipo='convocatoria').exists())
        self.assertTrue(Aviso.objects.filter(perfil=self.capacitador, tipo='capacitador').exists())
        self.assertTrue(any('convocaron' in m.subject for m in mail.outbox))

    def test_reprogramar_exige_motivo_y_guarda_trazabilidad(self):
        cap = self.capacitacion(date(2027, 1, 20))
        with self.assertRaises(ValidationError):
            op.reprogramar(cap, fecha_nueva=date(2027, 1, 27), categoria='carga', motivo='  ')
        op.reprogramar(cap, fecha_nueva=date(2027, 1, 27), categoria='carga', motivo='Carga de ensayos',
                       actor=self.u_rrhh)
        cap.refresh_from_db()
        rep = cap.reprogramaciones.get()
        self.assertEqual((rep.fecha_anterior, rep.fecha_nueva), (date(2027, 1, 20), date(2027, 1, 27)))
        self.assertEqual(cap.fecha_programada, date(2027, 1, 27))
        self.assertTrue(Aviso.objects.filter(perfil=self.ana, tipo='reprogramacion').exists())
        self.assertTrue(EventoCapacitacion.objects.filter(accion='Reprogramación').exists())

    def test_editar_no_cambia_fecha_sin_reprogramar(self):
        cap = self.capacitacion(date(2027, 1, 20))
        cap.fecha_programada = date(2027, 2, 1)
        with self.assertRaises(ValidationError):
            op.guardar_capacitacion(cap, [self.ana])

    def test_plan_vistas(self):
        self.capacitacion(date(2026, 11, 10))
        self.entrar(self.rrhh)
        for vista in ('lista', 'mes', 'anio'):
            r = self.client.get(url('plan'), {'anio': 2026, 'vista': vista, 'mes': 11})
            self.assertContains(r, 'Ensayo de compresión')

    def test_trabajador_no_ve_el_plan(self):
        self.entrar(self.ana)
        self.assertEqual(self.client.get(url('plan')).status_code, 403)


class EjecucionTests(Base):
    """HU-LIMS-84 y 85."""

    def test_capacitador_registra_desde_su_portal(self):
        cap = self.capacitacion(date(2026, 11, 10))
        self.entrar(self.capacitador)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 11, 10)):
            r = self.client.post(url('registrar_ejecucion', cap.pk), {
                'fecha_real': '2026-11-10', 'asistentes': [self.ana.pk, self.rrhh.pk],
                'fotos': [foto('a.jpg'), foto('b.jpg')], 'registro': pdf()})
        self.assertRedirects(r, url('portal'))
        cap.refresh_from_db()
        self.assertEqual(cap.estado, Capacitacion.EJECUTADA)
        self.assertTrue(cap.convocatorias.get(perfil=self.ana).asistio)
        beto = cap.convocatorias.get(perfil=self.beto)
        self.assertFalse(beto.asistio)
        self.assertEqual(beto.recuperacion.estado, Recuperacion.PENDIENTE)
        adicional = cap.convocatorias.get(perfil=self.rrhh)
        self.assertFalse(adicional.convocado)
        self.assertEqual(cap.evidencias.count(), 3)  # dos fotos de la sesión y el registro firmado
        self.assertEqual(cap.evidencias.filter(tipo=Evidencia.FOTO_SESION).count(), 2)

    def test_otro_no_registra(self):
        cap = self.capacitacion()
        self.entrar(self.ana)
        self.assertEqual(self.client.get(url('registrar_ejecucion', cap.pk)).status_code, 403)

    def test_fecha_futura_y_sin_foto_rechazadas(self):
        cap = self.capacitacion(date(2026, 11, 10))
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 11, 9)):
            with self.assertRaises(ValidationError):
                op.registrar_ejecucion(cap, fecha_real=date(2026, 11, 10), asistentes=[self.ana], fotos=[foto()],
                                       registro=pdf())
        with self.assertRaises(ValidationError):
            op.registrar_ejecucion(cap, fecha_real=date(2026, 11, 10), asistentes=[self.ana], fotos=[pdf('x.pdf')],
                                   registro=pdf())

    def test_recuperacion_abre_su_evaluacion_desde_la_fecha_efectiva(self):
        cap = self.con_examen()
        conv = cap.convocatorias.get(perfil=self.beto)
        self.assertEqual(op.situacion(conv)['estado'], op.NO_APLICA)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 11, 20)):
            with self.assertRaises(ValidationError):  # sin evidencia
                op.actualizar_recuperacion(conv.recuperacion, datos={
                    'estado': Recuperacion.RECUPERADA, 'fecha_efectiva': date(2026, 11, 20)})
            op.actualizar_recuperacion(conv.recuperacion, datos={
                'estado': Recuperacion.RECUPERADA, 'fecha_efectiva': date(2026, 11, 20), 'modalidad': 'video',
                'recurso_url': 'https://example.com/video'}, actor=self.u_rrhh)
        conv.refresh_from_db()
        info = op.situacion(conv, hoy=date(2026, 12, 20))
        self.assertEqual((info['inicio'], info['fin'], info['estado']),
                         (date(2026, 12, 20), date(2026, 12, 24), op.ABIERTA))
        self.assertFalse(conv.asistio)  # la falta original se conserva

    def test_responsable_confirma_desde_su_portal(self):
        cap = self.ejecutada()
        rec = cap.convocatorias.get(perfil=self.beto).recuperacion
        op.actualizar_recuperacion(rec, datos={'estado': Recuperacion.PROGRAMADA, 'responsable': self.capacitador,
                                               'modalidad': 'dictado'})
        self.entrar(self.capacitador)
        self.assertContains(self.client.get(url('portal')), 'Recuperación a cargo')
        r = self.client.post(url('recuperacion', rec.pk), {'fecha_efectiva': '2026-11-15', 'archivo': foto('ev.jpg')})
        self.assertRedirects(r, url('portal'))
        rec.refresh_from_db()
        self.assertEqual(rec.estado, Recuperacion.RECUPERADA)
        self.entrar(self.ana)
        self.assertEqual(self.client.get(url('recuperacion', rec.pk)).status_code, 404)


class ExamenTests(Base):
    """HU-LIMS-86, 87 y 88."""

    def test_publicar_exige_diez_preguntas_completas(self):
        cap = self.ejecutada()
        malas = preguntas_validas()[:9]
        with self.assertRaises(ValidationError):
            op.guardar_examen(cap, malas, publicar=True)
        sin_correcta = preguntas_validas()
        sin_correcta[0]['opciones'][0]['correcta'] = False
        with self.assertRaises(ValidationError):
            op.guardar_examen(cap, sin_correcta, publicar=True)
        borrador = op.guardar_examen(cap, malas, publicar=False)
        self.assertEqual(borrador.estado, Examen.BORRADOR)

    def test_editor_por_pantalla(self):
        cap = self.ejecutada()
        self.entrar(self.rrhh)
        datos = {'accion': 'publicar'}
        for i, p in enumerate(preguntas_validas(), 1):
            datos[f'tipo_{i}'] = p['tipo']
            datos[f'texto_{i}'] = p['texto']
            datos[f'corta_{i}'] = p['respuesta_corta']
            if p['tipo'] == Pregunta.VF:
                datos[f'correcta_{i}'] = 'Verdadero'
            elif p['tipo'] == Pregunta.ALTERNATIVAS:
                datos[f'opcion_{i}_1'], datos[f'opcion_{i}_2'] = 'Correcta', 'Incorrecta'
                datos[f'correcta_{i}'] = '1'
        r = self.client.post(url('examen', cap.pk), datos)
        # Ejecutada el 10/11 y hoy ya pasó su plazo (10 al 14/12): pide confirmar un plazo nuevo (piloto).
        self.assertContains(r, 'El plazo original ya venció')
        self.assertIsNone(cap.examen_vigente())
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 20)):
            r = self.client.post(url('examen', cap.pk), {**datos, 'confirmar': '1'})
            self.assertRedirects(r, url('capacitacion', cap.pk))
            info = op.situacion(cap.convocatorias.get(perfil=self.ana))
        self.assertEqual((info['estado'], info['inicio'], info['fin']), (op.ABIERTA, date(2026, 12, 20), date(2026, 12, 24)))
        self.assertEqual(cap.examen_vigente().preguntas.count(), 10)
        self.assertEqual(self.client.get(url('examen_previa', cap.pk)).status_code, 200)

    def abrir_y_responder(self, cap, perfil, buenas=8, hoy=date(2026, 12, 11)):
        conv = cap.convocatorias.get(perfil=perfil)
        self.entrar(perfil)
        with mock.patch('capacitaciones.reglas.hoy', return_value=hoy):
            pagina = self.client.get(url('dar_examen', conv.pk))
            r = self.client.post(url('dar_examen', conv.pk), self.respuestas_post(cap.examen_vigente(), buenas))
        return conv, pagina, r

    def test_nota_en_servidor_y_un_solo_envio(self):
        cap = self.con_examen()
        conv, pagina, r = self.abrir_y_responder(cap, self.ana)
        self.assertNotContains(pagina, 'hidráulica')  # la clave no sale al navegador
        self.assertNotContains(pagina, 'Correcta</span>')
        self.assertEqual(r.status_code, 302)
        res = Resultado.objects.get(convocatoria=conv)
        self.assertEqual((res.aciertos, res.nota, res.eficaz), (8, Decimal('4.00'), True))
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 11)):
            self.client.post(url('dar_examen', conv.pk), self.respuestas_post(cap.examen_vigente(), 10))
        self.assertEqual(Resultado.objects.filter(convocatoria=conv).count(), 1)
        with self.assertRaises(op.Conflicto):
            with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 11)):
                op.enviar_respuestas(conv, version=1, reaccion=[5] * 5, respuestas={}, implementacion='x')

    def test_respuesta_corta_normalizada_y_bajo_umbral(self):
        cap = self.con_examen()
        conv, _, _ = self.abrir_y_responder(cap, self.ana, buenas=10)
        self.assertEqual(Resultado.objects.get(convocatoria=conv).aciertos, 10)

    def test_fuera_de_ventana_no_se_responde(self):
        cap = self.con_examen()
        conv = cap.convocatorias.get(perfil=self.ana)
        self.entrar(self.ana)
        for dia in (date(2026, 12, 9), date(2026, 12, 15)):
            with mock.patch('capacitaciones.reglas.hoy', return_value=dia):
                self.client.post(url('dar_examen', conv.pk), self.respuestas_post(cap.examen_vigente()))
        self.assertFalse(Resultado.objects.exists())
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 14)):
            self.client.post(url('dar_examen', conv.pk), self.respuestas_post(cap.examen_vigente()))
        self.assertTrue(Resultado.objects.exists())  # el quinto día cuenta

    def test_no_ve_convocatoria_ajena(self):
        cap = self.con_examen()
        conv = cap.convocatorias.get(perfil=self.ana)
        self.entrar(self.beto)
        self.assertEqual(self.client.get(url('dar_examen', conv.pk)).status_code, 404)

    def test_version_vieja_rechazada(self):
        cap = self.con_examen()
        conv = cap.convocatorias.get(perfil=self.ana)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 11)):
            with self.assertRaises(op.Conflicto):
                op.enviar_respuestas(conv, version=7, reaccion=[5] * 5, respuestas={}, implementacion='x')

    def test_editar_examen_respondido_exige_confirmar_y_reinicia(self):
        cap = self.con_examen(asistentes=[self.ana, self.beto])
        conv, _, _ = self.abrir_y_responder(cap, self.ana)
        with self.assertRaises(op.NecesitaConfirmacion):
            op.guardar_examen(cap, preguntas_validas(), publicar=True)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 12)):
            nueva = op.guardar_examen(cap, preguntas_validas(), publicar=True, confirmar=True)
        self.assertEqual(nueva.version, 2)
        self.assertEqual(Examen.objects.get(capacitacion=cap, version=1).estado, Examen.ARCHIVADO)
        self.assertTrue(Resultado.objects.get(convocatoria=conv).anulado)
        conv.refresh_from_db()
        self.assertEqual(conv.reabierta_desde, date(2026, 12, 12))
        self.assertEqual(op.situacion(conv, hoy=date(2026, 12, 16))['estado'], op.ABIERTA)
        self.assertTrue(Aviso.objects.filter(perfil=self.ana, tipo='nueva_version').exists())

    def test_reapertura_pedida_y_aprobada(self):
        cap = self.con_examen()
        conv = cap.convocatorias.get(perfil=self.ana)
        self.entrar(self.ana)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 20)):
            self.assertContains(self.client.get(url('portal')), 'Solicitar reapertura')
            self.client.post(url('pedir_reapertura', conv.pk))
            self.client.post(url('pedir_reapertura', conv.pk))
        sol = SolicitudReapertura.objects.get()
        self.assertTrue(Aviso.objects.filter(perfil=self.rrhh, tipo='reapertura_solicitada').exists())
        self.entrar(self.rrhh)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 21)):
            self.client.post(url('resolver_reapertura', sol.pk), {'accion': 'aprobar'})
        conv.refresh_from_db()
        self.assertEqual(op.situacion(conv, hoy=date(2026, 12, 25))['estado'], op.ABIERTA)
        self.assertEqual(cap.fecha_real, Capacitacion.objects.get(pk=cap.pk).fecha_real)

    def test_detalle_de_rrhh(self):
        cap = self.con_examen()
        self.abrir_y_responder(cap, self.ana)
        self.entrar(self.rrhh)
        r = self.client.get(url('capacitacion', cap.pk))
        self.assertContains(r, '4,00')
        res = Resultado.objects.get()
        self.assertContains(self.client.get(url('resultado', res.pk)), 'Aplicaré el procedimiento')


class AvisosTests(Base):
    """HU-LIMS-90."""

    def test_ventanas_avisan_una_vez(self):
        cap = self.con_examen()
        with self.captureOnCommitCallbacks(execute=True):
            n1 = op.avisar_ventanas(hoy=date(2026, 12, 10))
            n2 = op.avisar_ventanas(hoy=date(2026, 12, 10))
        self.assertEqual((n1, n2), (1, 0))
        aviso = Aviso.objects.get(perfil=self.ana, tipo='examen_abierto')
        self.assertEqual(aviso.correo_estado, Aviso.ENVIADO)
        op.avisar_ventanas(hoy=date(2026, 12, 13))
        self.assertFalse(Aviso.objects.filter(perfil=self.ana, tipo='recordatorio').exists())
        op.avisar_ventanas(hoy=date(2026, 12, 14))  # recordatorio el último día (valor inicial del piloto)
        op.avisar_ventanas(hoy=date(2026, 12, 15))
        self.assertTrue(Aviso.objects.filter(perfil=self.ana, tipo='recordatorio').exists())
        self.assertTrue(Aviso.objects.filter(perfil=self.ana, tipo='vencido').exists())
        self.assertEqual(Aviso.objects.filter(capacitacion=cap, perfil=self.beto).exclude(
            tipo__in=['convocatoria', 'reprogramacion']).count(), 0)

    def test_correo_sin_clave_ni_notas(self):
        self.con_examen()
        with self.captureOnCommitCallbacks(execute=True):
            op.avisar_ventanas(hoy=date(2026, 12, 10))
        cuerpo = mail.outbox[-1].body
        self.assertIn('/portal/', cuerpo)
        self.assertNotIn('hidráulica', cuerpo)

    def test_campana_marca_leido_y_filtra(self):
        self.capacitacion()
        self.entrar(self.ana)
        aviso = Aviso.objects.get(perfil=self.ana)
        self.assertContains(self.client.get(url('avisos'), {'solo': 'sin_leer'}), aviso.titulo)
        self.client.post(url('aviso_leido', aviso.pk), {'volver': 'https://malo.example/'})
        aviso.refresh_from_db()
        self.assertIsNotNone(aviso.leido_en)
        self.assertNotContains(self.client.get(url('avisos'), {'solo': 'sin_leer'}), aviso.titulo)
        self.entrar(self.beto)
        self.assertEqual(self.client.post(url('aviso_leido', aviso.pk)).status_code, 404)

    def test_ejecucion_pendiente_al_capacitador(self):
        self.capacitacion(date(2026, 11, 10))
        op.avisar_ventanas(hoy=date(2026, 11, 12))
        self.assertTrue(Aviso.objects.filter(perfil=self.capacitador, tipo='ejecucion_pendiente').exists())


class EvidenciaTests(Base):
    def test_descarga_solo_autorizados(self):
        cap = self.ejecutada()
        ev = cap.evidencias.first()
        self.entrar(self.ana)
        self.assertEqual(self.client.get(url('evidencia', ev.pk)).status_code, 404)
        self.entrar(self.capacitador)
        self.assertEqual(self.client.get(url('evidencia', ev.pk)).status_code, 200)
        self.entrar(self.rrhh)
        r = self.client.get(url('evidencia', ev.pk))
        self.assertEqual(b''.join(r.streaming_content)[:3], b'\xff\xd8\xff')

    def test_historial_registra_actor(self):
        self.ejecutada()
        self.entrar(self.rrhh)
        self.assertContains(self.client.get(url('historial')), 'Registro de ejecución')


class AccesoDirectoTests(Base):
    """Icono «Capacitaciones» del LIMS: enlace firmado de un solo uso, como el correo."""

    def abrir_desde_lims(self, user):
        lims = self.client_class()
        lims.force_login(user)
        r = lims.get(reverse('capacitaciones:abrir', urlconf='grupovicaf.urls_lab'), HTTP_HOST='localhost')
        self.assertEqual(r.status_code, 302)
        return r['Location']

    def test_entra_sin_codigo_una_sola_vez(self):
        destino = self.abrir_desde_lims(self.u_cap)
        self.assertIn('/entrar/?t=', destino)
        ruta = destino[destino.index('/entrar/'):]
        r = self.client.get(ruta)
        self.assertRedirects(r, url('portal'), fetch_redirect_response=False)
        self.assertEqual(self.client.get(url('portal')).status_code, 200)
        self.assertTrue(EventoCapacitacion.objects.filter(accion='Ingreso desde el sistema').exists())
        otro = self.client_class(HTTP_HOST=HOST)
        self.assertRedirects(otro.get(ruta), url('ingresar'), fetch_redirect_response=False)

    def test_sin_perfil_va_al_ingreso(self):
        u, _ = crear_trabajador('sinperfil', rol_con_permisos('Otro'), 'Sin Perfil')
        self.assertIn('/ingresar/', self.abrir_desde_lims(u))

    def test_enlace_falso_no_entra(self):
        self.assertRedirects(self.client.get(url('entrar'), {'t': 'falso'}), url('ingresar'),
                             fetch_redirect_response=False)

    def test_baja_no_entra(self):
        destino = self.abrir_desde_lims(self.u_cap)
        op.cambiar_estado_persona(self.capacitador, False)
        self.client.get(destino[destino.index('/entrar/'):])
        self.assertRedirects(self.client.get(url('portal')), url('ingresar'), fetch_redirect_response=False)


class PortalListaTests(Base):
    def test_pendientes_en_lista_y_en_espera_no_cuenta(self):
        cap = self.con_examen()
        self.entrar(self.ana)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 1)):
            r = self.client.get(url('portal'))
        self.assertContains(r, 'class="linea cp"')
        self.assertContains(r, cap.tema)
        self.assertContains(r, 'Estás al día.')
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 11)):
            r = self.client.get(url('portal'))
        self.assertContains(r, 'Dar examen')
        self.assertContains(r, 'Tienes 1 pendiente.')


class ConvocarPorCorreoTests(Base):
    datos = {'tema': 'Uso de extintores', 'tipo': 'interna', 'clasificacion': 'tecnica', 'hora_inicio': '09:00', 'duracion_horas': '1', 'fecha_programada': '2027-01-20'}

    def test_convoca_por_correo_al_personal_registrado(self):
        self.entrar(self.rrhh)
        r = self.client.post(url('capacitacion_nueva'), {
            **self.datos, 'capacitador': self.capacitador.pk, 'convocados': [self.beto.pk],
            'por_correo': 'ANA@grupovicaf.com,\nana@grupovicaf.com carlos@grupovicaf.com'})
        cap = Capacitacion.objects.get(tema='Uso de extintores')
        self.assertRedirects(r, url('capacitacion', cap.pk), fetch_redirect_response=False)
        self.assertEqual(set(cap.convocatorias.values_list('perfil_id', flat=True)),
                         {self.ana.pk, self.beto.pk, self.capacitador.pk})

    def test_correo_desconocido_invalido_o_de_baja_no_guarda(self):
        op.cambiar_estado_persona(self.beto, False)
        self.entrar(self.rrhh)
        for texto, error in (('no-es-correo', 'no válido'), ('beto@grupovicaf.com', 'de baja'),
                             ('nadie@grupovicaf.com', 'No está en el personal')):
            r = self.client.post(url('capacitacion_nueva'), {**self.datos, 'capacitador': self.capacitador.pk,
                                                             'por_correo': texto})
            self.assertContains(r, error)
        self.assertFalse(Capacitacion.objects.filter(tema='Uso de extintores').exists())
        self.assertFalse(PerfilCapacitacion.objects.filter(correo_acceso='nadie@grupovicaf.com').exists())

    def test_formulario_muestra_correo_y_buscador(self):
        self.entrar(self.rrhh)
        r = self.client.get(url('capacitacion_nueva'))
        self.assertContains(r, 'data-tags-input')
        self.assertContains(r, 'data-correo="ana@grupovicaf.com"')
        self.assertContains(r, '<small>ana@grupovicaf.com</small>', html=False)


class Fase2Tests(Base):
    """Lo que pide el piloto en administración: retroalimentación, volver a dictar, reabrir, FOR-008, CSV,
    expedientes, indicadores, inasistencias y configuración."""

    def responder(self, cap, perfil, buenas, hoy=date(2026, 12, 11), reaccion=(4, 4, 4, 4, 4)):
        conv = cap.convocatorias.get(perfil=perfil)
        examen = cap.examen_vigente()
        respuestas = {}
        for k, p in enumerate(examen.preguntas.prefetch_related('opciones')):
            if p.tipo == Pregunta.CORTA:
                respuestas[str(p.pk)] = 'Prensa hidráulica' if k < buenas else 'otra'
            else:
                respuestas[str(p.pk)] = str(next(o.pk for o in p.opciones.all() if o.correcta == (k < buenas)))
        with mock.patch('capacitaciones.reglas.hoy', return_value=hoy):
            return op.enviar_respuestas(conv, version=examen.version, reaccion=list(reaccion), respuestas=respuestas,
                                        implementacion='Apliqué el procedimiento.')

    def test_retroalimentacion_solo_bajo_umbral_y_la_ve_el_trabajador(self):
        cap = self.con_examen(asistentes=[self.ana, self.beto])
        bajo = self.responder(cap, self.ana, buenas=5)
        alto = self.responder(cap, self.beto, buenas=10)
        with self.assertRaises(ValidationError):
            op.registrar_retroalimentacion(alto, 'Bien', actor=self.u_rrhh)
        self.entrar(self.rrhh)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 12)):
            self.assertContains(self.client.get(url('capacitacion', cap.pk)), 'Por retroalimentar · 1')
        self.client.post(url('retroalimentacion', bajo.pk), {'retroalimentacion': 'Repasar la norma con Carlos.'})
        bajo.refresh_from_db()
        self.assertEqual(bajo.retroalimentacion, 'Repasar la norma con Carlos.')
        self.assertTrue(Aviso.objects.filter(perfil=self.ana, tipo='retroalimentacion').exists())
        self.entrar(self.ana)
        self.assertContains(self.client.get(url('portal'), {'vista': 'resultados'}), 'Repasar la norma con Carlos.')

    def test_volver_a_dictar_solo_con_todas_las_respuestas(self):
        cap = self.con_examen(asistentes=[self.ana, self.beto])
        self.responder(cap, self.ana, buenas=4)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 12)):
            self.assertEqual(op.estado_capacitacion(cap)[0], 'En evaluación')
            self.responder(cap, self.beto, buenas=5, hoy=date(2026, 12, 12))
            etapa, promedio, n, total = op.estado_capacitacion(cap)
            self.assertEqual((etapa, n, total), ('Volver a dictar', 2, 2))
            self.entrar(self.rrhh)
            self.assertContains(self.client.get(url('capacitacion', cap.pk)), 'Volver a dictar')

    def test_reabrir_vencidas_conserva_notas(self):
        cap = self.con_examen(asistentes=[self.ana, self.beto])
        res = self.responder(cap, self.ana, buenas=9)
        conv_beto = cap.convocatorias.get(perfil=self.beto)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 20)):
            op.solicitar_reapertura(conv_beto)
            self.assertEqual(op.reabrir_vencidas(cap, actor=self.u_rrhh), 1)
            conv_beto.refresh_from_db()
            self.assertEqual(op.situacion(conv_beto)['estado'], op.ABIERTA)
        self.assertFalse(SolicitudReapertura.objects.filter(estado=SolicitudReapertura.PENDIENTE).exists())
        res.refresh_from_db()
        self.assertFalse(res.anulado)

    def test_formato_csv_y_expediente(self):
        import io
        import zipfile
        cap = self.con_examen(asistentes=[self.ana, self.beto])
        res = self.responder(cap, self.ana, buenas=8)
        self.entrar(self.rrhh)
        r = self.client.get(url('formato', res.pk))
        self.assertContains(r, 'VCF-RRHH-FOR-008')
        self.assertContains(r, 'EFICAZ')
        csv = self.client.get(url('resultados_csv', cap.pk)).content.decode('utf-8-sig')
        self.assertIn('"Ana Técnica";"ana@grupovicaf.com";"Eficaz"', csv)
        z = zipfile.ZipFile(io.BytesIO(self.client.get(url('expediente', cap.pk)).content))
        nombres = z.namelist()
        self.assertIn('Resumen.html', nombres)
        self.assertTrue(any(n.startswith('Evaluaciones/') for n in nombres))
        self.assertTrue(any(n.startswith('Examen/Publicado') for n in nombres))
        self.assertTrue(any(n.startswith('Evidencias/') for n in nombres))
        self.entrar(self.ana)
        self.assertEqual(self.client.get(url('expediente', cap.pk)).status_code, 403)
        self.assertEqual(self.client.get(url('formato', res.pk)).status_code, 403)

    def test_csv_sin_formulas(self):
        from .expedientes import csv_bytes
        self.assertIn(b"\"'=1+1\"", csv_bytes([['=1+1']]))

    def test_expedientes_por_lote_por_aviso(self):
        cap = self.ejecutada()
        self.entrar(self.rrhh)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url('expedientes_lote'), {'anio': '2026', 'vista': 'lista'})
        aviso = Aviso.objects.get(perfil=self.rrhh, tipo='expedientes_listos')
        r = self.client.get(aviso.enlace)
        self.assertEqual(r.status_code, 200)
        self.assertIn(f'VCF-{cap.pk}-', b''.join(r.streaming_content).decode('latin-1'))
        self.entrar(self.capacitador)
        self.assertIn(self.client.get(aviso.enlace).status_code, (403, 404))

    def test_indicadores_inasistencias_y_plan_csv(self):
        self.con_examen()  # Beto no asistió: queda una inasistencia pendiente
        self.entrar(self.rrhh)
        r = self.client.get(url('indicadores'), {'anio': 2026, 'metrica': 'held'})
        self.assertContains(r, 'Ejecuciones registradas')
        self.assertContains(r, 'Ensayo de compresión')
        r = self.client.get(url('inasistencias'))
        self.assertContains(r, 'Beto Ayudante')
        self.assertIn('Beto Ayudante', self.client.get(url('inasistencias_csv')).content.decode('utf-8-sig'))
        self.assertIn('Ensayo de compresión', self.client.get(url('plan_csv'), {'anio': 2026}).content.decode('utf-8-sig'))
        self.entrar(self.ana)
        self.assertEqual(self.client.get(url('indicadores')).status_code, 403)

    def test_configuracion_se_copia_al_primer_examen(self):
        from .models import ConfiguracionCapacitacion
        self.entrar(self.rrhh)
        r = self.client.post(url('configuracion'), {'peso_reaccion': 30, 'umbral': '3.50', 'meses_espera': 0,
                                                    'dias_ventana': 7, 'dias_recordatorio': 1})
        self.assertRedirects(r, url('configuracion'))
        self.assertEqual(ConfiguracionCapacitacion.objects.get().dias_ventana, 7)
        cap = self.con_examen()
        cap.refresh_from_db()
        self.assertEqual((cap.peso_reaccion, cap.umbral, cap.meses_espera, cap.dias_ventana),
                         (30, Decimal('3.50'), 0, 7))
        ConfiguracionCapacitacion.objects.update(dias_ventana=3)
        op.guardar_examen(cap, preguntas_validas(), publicar=True, actor=self.u_rrhh)
        cap.refresh_from_db()
        self.assertEqual(cap.dias_ventana, 7)  # el examen ya publicado conserva sus reglas


class Fase2ExtraTests(Base):
    def test_borrador_antes_de_la_ejecucion_publica_despues(self):
        cap = self.capacitacion(date(2027, 1, 20))
        op.guardar_examen(cap, preguntas_validas()[:3], publicar=False, actor=self.u_rrhh)
        with self.assertRaises(ValidationError):
            op.guardar_examen(cap, preguntas_validas(), publicar=True, actor=self.u_rrhh)
        self.entrar(self.rrhh)
        r = self.client.get(url('examen', cap.pk))
        self.assertContains(r, 'Podrás publicar después de registrar la ejecución')
        self.assertContains(self.client.get(url('capacitacion', cap.pk)), 'Continuar borrador del examen')

    def test_vista_semana(self):
        self.capacitacion(date(2026, 11, 10))
        self.entrar(self.rrhh)
        r = self.client.get(url('plan'), {'anio': 2026, 'vista': 'semana', 'dia': '2026-11-12'})
        self.assertContains(r, 'Semana del 09/11/2026')
        self.assertContains(r, 'Ensayo de compresión')

    def test_limpieza_de_lotes(self):
        from django.core.files.base import ContentFile

        from correo.almacen import obtener_almacen

        from .tasks import limpiar_lotes
        almacen = obtener_almacen()
        ruta = almacen.save(f'capacitaciones/lotes/{self.rrhh.pk}/{"a" * 32}.zip', ContentFile(b'zip'))
        limpiar_lotes(dias=7)
        self.assertTrue(almacen.exists(ruta))  # recién creado: se conserva
        self.assertGreaterEqual(limpiar_lotes(dias=-1), 1)
        self.assertFalse(almacen.exists(ruta))


class ConvocarPersonalLimsTests(Base):
    """Al convocar aparece también el personal del LIMS que aún no está en capacitaciones; al guardar se da de alta."""

    def test_convoca_y_da_de_alta_al_personal_del_lims(self):
        u_ing, t_ing = crear_trabajador('ingeniero', rol_con_permisos('Ing'), 'Iván Ingeniero')
        t_ing.correo_contacto = 'ivan@grupovicaf.com'
        t_ing.save()
        self.entrar(self.rrhh)
        r = self.client.get(url('capacitacion_nueva'))
        self.assertContains(r, 'data-correo="ivan@grupovicaf.com"')
        self.assertContains(r, 'data-lims="1"')
        r = self.client.post(url('capacitacion_nueva'), {
            'tema': 'Uso de EPP', 'tipo': 'interna', 'clasificacion': 'tecnica', 'hora_inicio': '09:00', 'duracion_horas': '1', 'fecha_programada': '2027-01-20',
            'capacitador': self.capacitador.pk, 'convocados': [self.ana.pk], 'del_lims': [t_ing.pk]})
        cap = Capacitacion.objects.get(tema='Uso de EPP')
        self.assertRedirects(r, url('capacitacion', cap.pk), fetch_redirect_response=False)
        nuevo = PerfilCapacitacion.objects.get(trabajador=t_ing)
        self.assertEqual(nuevo.correo_acceso, 'ivan@grupovicaf.com')
        self.assertEqual(set(cap.convocatorias.values_list('perfil_id', flat=True)), {self.ana.pk, nuevo.pk})
        # Ya está en capacitaciones: deja de salir como «del LIMS».
        self.assertNotContains(self.client.get(url('capacitacion_nueva')), 'data-lims="1"')


class ExcelTests(Base):
    def test_excel_con_las_mismas_columnas_que_el_csv_y_sin_formulas(self):
        import io

        from openpyxl import load_workbook
        cap = self.con_examen()
        self.entrar(self.rrhh)
        for nombre, args, params in (('resultados_xlsx', [cap.pk], {}), ('plan_xlsx', [], {'anio': 2026}),
                                     ('inasistencias_xlsx', [], {})):
            r = self.client.get(url(nombre, *args), params)
            self.assertEqual(r.status_code, 200, nombre)
            self.assertIn('spreadsheetml', r['Content-Type'])
            ws = load_workbook(io.BytesIO(r.content)).active
            csv = self.client.get(url(nombre.replace('xlsx', 'csv'), *args), params).content.decode('utf-8-sig')
            primera = [c.strip('"') for c in csv.splitlines()[0].split(';')]
            self.assertEqual([c.value for c in ws[1]], primera, nombre)
        from .expedientes import xlsx_bytes
        ws = load_workbook(io.BytesIO(xlsx_bytes([['A'], ['=1+1']]))).active
        self.assertEqual(ws['A2'].data_type, 's')
        self.entrar(self.ana)
        self.assertEqual(self.client.get(url('inasistencias_xlsx')).status_code, 403)


class PilotoClasificacionYCausasTests(Base):
    def test_clasificacion_obligatoria_y_filtro(self):
        self.entrar(self.rrhh)
        datos = {'tema': 'Gestión documental', 'tipo': 'interna', 'duracion_horas': '1', 'hora_inicio': '15:30',
                 'fecha_programada': '2027-02-10', 'capacitador': self.capacitador.pk, 'convocados': [self.ana.pk]}
        r = self.client.post(url('capacitacion_nueva'), datos)
        self.assertEqual(r.status_code, 200)
        self.assertIn('clasificacion', r.context['form'].errors)
        self.client.post(url('capacitacion_nueva'), {**datos, 'clasificacion': 'gestion'})
        cap = Capacitacion.objects.get(tema='Gestión documental')
        self.assertEqual(cap.get_clasificacion_display(), 'Gestión')
        self.assertContains(self.client.get(url('plan'), {'anio': 2027, 'clase': 'gestion'}), 'Gestión documental')
        self.assertNotContains(self.client.get(url('plan'), {'anio': 2027, 'clase': 'tecnica'}), 'Gestión documental')
        self.assertContains(self.client.get(url('indicadores'), {'anio': 2027, 'mes': 2}), 'Plan por tipo')

    def test_tipo_de_cambio_como_el_piloto(self):
        from .models import Reprogramacion
        cap = self.capacitacion(date(2027, 1, 20))
        op.reprogramar(cap, fecha_nueva=date(2027, 1, 27), categoria='cruce', motivo='Cruce con auditoría')
        op.reprogramar(cap, fecha_nueva=date(2027, 1, 25), categoria='correccion', motivo='Se escribió mal')
        tipos = {r.categoria: r.tipo_cambio for r in Reprogramacion.objects.filter(capacitacion=cap)}
        self.assertEqual(tipos, {'cruce': 'Postergación', 'correccion': 'Corrección de fecha'})
        self.assertEqual(len(Reprogramacion.CATEGORIAS), 9)

    def test_migracion_de_causas_no_pierde_datos(self):
        import importlib

        from django.apps import apps as registro

        from .models import Reprogramacion
        mig = importlib.import_module('capacitaciones.migrations.0004_clasificacion_y_causas_piloto')
        cap = self.capacitacion(date(2027, 1, 20))
        viejas = ['capacitador', 'operacion', 'personal', 'logistica', 'externo', 'otro']
        for i, c in enumerate(viejas):
            Reprogramacion.objects.create(capacitacion=cap, fecha_anterior=date(2027, 1, 20),
                                          fecha_nueva=date(2027, 2, 1 + i), categoria=c, motivo=f'm{i}', detalle=f'd{i}')
        mig.a_piloto(registro, None)
        nuevas = dict(Reprogramacion.objects.filter(motivo__startswith='m').values_list('motivo', 'categoria'))
        self.assertEqual(nuevas, {'m0': 'capacitador', 'm1': 'carga', 'm2': 'personal', 'm3': 'logistica',
                                  'm4': 'otro', 'm5': 'otro'})
        self.assertTrue(Reprogramacion.objects.get(motivo='m4').detalle.startswith('[Causa anterior: Causa externa] d4'))
        mig.a_anterior(registro, None)
        self.assertEqual(dict(Reprogramacion.objects.filter(motivo__startswith='m').values_list('categoria', 'detalle')),
                         {c: f'd{i}' for i, c in enumerate(viejas)})


class HoraYAgendaTests(Base):
    """Cada capacitación tiene hora y aparece en la Agenda del LIMS (calendario «Capacitaciones»)."""

    def test_plan_sin_hora_y_hora_definida_despues(self):
        from actividades.models import CalendarioActividad
        from .agenda import actividad_de
        self.entrar(self.rrhh)
        datos = {'tema': 'Seguridad', 'tipo': 'interna', 'clasificacion': 'tecnica', 'duracion_horas': '1.5',
                 'fecha_programada': '2027-01-20', 'capacitador': self.capacitador.pk, 'convocados': [self.ana.pk]}
        r = self.client.get(url('capacitacion_nueva'))
        self.assertNotContains(r, 'name="hora_inicio"')  # el plan anual solo lleva la fecha
        self.client.post(url('capacitacion_nueva'), datos)
        cap = Capacitacion.objects.get(tema='Seguridad')
        self.assertIsNone(cap.hora_inicio)
        act = actividad_de(cap)
        self.assertTrue(act.todo_el_dia)
        self.assertEqual((act.clase, act.estado, act.categoria.nombre), ('CAPACITACION', 'PROGRAMADA', 'Capacitaciones'))
        roles = dict(act.participantes.values_list('trabajador_id', 'rol'))
        self.assertEqual(roles, {self.ana.trabajador_id: 'INVITADO', self.capacitador.trabajador_id: 'RESPONSABLE'})
        self.assertContains(self.client.get(url('capacitacion', cap.pk)), 'hora por definir')
        # La hora se define después en la ficha: avisa y mueve la Agenda
        self.client.post(url('definir_hora', cap.pk), {'hora_inicio': '15:32'})
        cap.refresh_from_db()
        self.assertEqual(cap.horario, '15:32 – 17:02')
        act.refresh_from_db()
        self.assertFalse(act.todo_el_dia)
        self.assertEqual(act.fecha_inicio.astimezone().strftime('%d/%m %H:%M'), '20/01 15:32')
        self.assertTrue(Aviso.objects.filter(perfil=self.ana, tipo='hora_definida', texto__contains='15:32').exists())
        self.assertContains(self.client.get(url('plan'), {'anio': 2027, 'vista': 'mes', 'mes': 1}), '15:32')
        # Reprogramar solo la hora mueve la actividad y queda en la trazabilidad
        from datetime import time
        op.reprogramar(cap, fecha_nueva=cap.fecha_programada, hora_nueva=time(8, 0), categoria='cruce',
                       motivo='Cruce con auditoría', actor=self.u_rrhh)
        act.refresh_from_db()
        self.assertEqual(act.fecha_inicio.astimezone().strftime('%H:%M'), '08:00')
        self.assertEqual(cap.reprogramaciones.get().tipo_cambio, 'Adelanto')
        op.cancelar(cap, motivo='Sin sala', actor=self.u_rrhh)
        act.refresh_from_db()
        self.assertEqual(act.estado, 'CANCELADA')
        self.assertEqual(CalendarioActividad.objects.filter(origen_modelo='capacitacion').count(), 1)

    def test_ejecucion_completa_la_actividad(self):
        from .agenda import actividad_de
        cap = self.ejecutada()
        self.assertEqual(actividad_de(cap).estado, 'COMPLETADA')


class AltaDesdeFichaTests(Base):
    def test_elegir_del_lims_toma_nombre_y_correo_de_la_ficha(self):
        _, t = crear_trabajador('sebastian', rol_con_permisos('Tec2'), 'Sebastián Azañero')
        t.correo_contacto = 'sebastian@grupovicaf.com'
        t.save()
        self.entrar(self.rrhh)
        r = self.client.get(url('persona_nueva'))
        self.assertContains(r, 'data-correo="sebastian@grupovicaf.com"')
        self.assertContains(r, 'data-nombre="Sebastián Azañero"')
        # Sin escribir correo ni nombre: se usan los de la ficha
        r = self.client.post(url('persona_nueva'), {'trabajador': t.pk, 'nombre': '', 'correo': '', 'cargo': 'Técnico',
                                                    'area': 'Laboratorio'})
        self.assertRedirects(r, url('personal'), fetch_redirect_response=False)
        p = PerfilCapacitacion.objects.get(trabajador=t)
        self.assertEqual((p.correo_acceso, p.nombre, p.cargo), ('sebastian@grupovicaf.com', 'Sebastián Azañero', 'Técnico'))

    def test_hora_tecleada_con_cualquier_minuto(self):
        cap = self.capacitacion(date(2027, 3, 10))
        self.entrar(self.rrhh)
        self.client.post(url('definir_hora', cap.pk), {'hora_inicio': '08:32'})
        cap.refresh_from_db()
        self.assertEqual(cap.horario, '08:32 – 09:32')
        self.assertNotContains(self.client.get(url('capacitacion', cap.pk)), 'step="300"')


class EditarEliminarFotosTests(Base):
    """Pedido de RR. HH. (2026-12-22): varias fotos de la sesión, editar y borrar desde la administración."""

    def test_agregar_y_quitar_fotos_despues(self):
        cap = self.ejecutada()
        self.entrar(self.rrhh)
        r = self.client.post(url('agregar_fotos', cap.pk), {'fotos': [foto('c.jpg'), foto('d.png')]})
        self.assertRedirects(r, url('capacitacion', cap.pk))
        fotos = cap.evidencias.filter(tipo=Evidencia.FOTO_SESION)
        self.assertEqual(fotos.count(), 3)
        r = self.client.post(url('agregar_fotos', cap.pk), {'fotos': [pdf()]})
        self.assertEqual(fotos.count(), 3)  # un PDF no es foto
        self.client.post(url('quitar_foto', fotos.first().pk))
        self.client.post(url('quitar_foto', fotos.first().pk))
        self.client.post(url('quitar_foto', fotos.first().pk))
        self.assertEqual(fotos.count(), 1)  # siempre queda una
        self.assertTrue(cap.eventos.filter(accion='Foto de la sesión quitada').exists())
        html = self.client.get(url('capacitacion', cap.pk)).content.decode()
        self.assertIn('Fotos de la sesión', html)
        self.assertIn('Agregar más fotos', html)

    def test_otro_no_agrega_fotos(self):
        cap = self.ejecutada()
        self.entrar(self.ana)
        r = self.client.post(url('agregar_fotos', cap.pk), {'fotos': [foto()]})
        self.assertIn(r.status_code, (403, 404))
        self.assertEqual(cap.evidencias.filter(tipo=Evidencia.FOTO_SESION).count(), 1)

    def test_editar_datos_de_una_ejecutada(self):
        cap = self.ejecutada()
        self.entrar(self.rrhh)
        html = self.client.get(url('capacitacion_editar', cap.pk)).content.decode()
        self.assertIn('se corrigen sus datos', html)
        self.assertNotIn('Personal convocado', html)
        r = self.client.post(url('capacitacion_editar', cap.pk), {
            'tema': 'Imparcialidad', 'tipo': 'interna', 'clasificacion': 'gestion', 'duracion_horas': '1.5',
            'capacitador': self.capacitador.pk})
        self.assertRedirects(r, url('capacitacion', cap.pk))
        cap.refresh_from_db()
        self.assertEqual(cap.tema, 'Imparcialidad')
        self.assertEqual(cap.estado, Capacitacion.EJECUTADA)
        self.assertEqual(cap.convocatorias.count(), 2)  # la convocatoria no cambia
        evento = cap.eventos.filter(accion='Capacitación editada').first()
        self.assertEqual(evento.cambios['tema'][1], 'Imparcialidad')

    def test_ejecutada_no_cambia_convocatoria_por_operacion(self):
        cap = self.ejecutada()
        with self.assertRaises(ValidationError):
            op.guardar_capacitacion(cap, [self.ana], actor=self.u_rrhh)

    def test_eliminar_solo_lo_creado_por_error_con_motivo(self):
        cap = self.capacitacion(date(2027, 2, 1))
        pk = cap.pk
        self.entrar(self.rrhh)
        self.assertIn('linea__acciones', self.client.get(url('plan') + '?anio=2027').content.decode())
        self.client.post(url('eliminar', pk), {'motivo': ''})
        self.assertTrue(Capacitacion.objects.filter(pk=pk).exists())  # sin motivo no se borra
        r = self.client.post(url('eliminar', pk), {'motivo': 'Se creó duplicada'})
        self.assertRedirects(r, url('plan'))
        self.assertFalse(Capacitacion.objects.filter(pk=pk).exists())
        ev = EventoCapacitacion.objects.get(accion='Capacitación eliminada', entidad_id=pk)
        self.assertEqual(ev.cambios['motivo'][1], 'Se creó duplicada')
        from capacitaciones import agenda
        self.assertIsNone(agenda.actividad_de(cap))

    def test_lo_dictado_o_con_examen_no_se_elimina_solo_se_cancela(self):
        dictada = self.ejecutada()  # sin exámenes rendidos, pero con asistencia, foto y registro firmado
        rutas = list(dictada.evidencias.values_list('archivo', flat=True))
        self.entrar(self.rrhh)
        self.client.post(url('eliminar', dictada.pk), {'motivo': 'x'})
        self.assertTrue(Capacitacion.objects.filter(pk=dictada.pk).exists())
        from correo.almacen import obtener_almacen
        self.assertTrue(all(obtener_almacen().exists(r) for r in rutas))
        self.assertNotContains(self.client.get(url('capacitacion', dictada.pk)), 'dlg-eliminar')
        con_borrador = self.capacitacion(date(2027, 3, 1))
        op.guardar_examen(con_borrador, preguntas_validas()[:2], publicar=False, actor=self.u_rrhh)
        self.client.post(url('eliminar', con_borrador.pk), {'motivo': 'x'})
        self.assertTrue(Capacitacion.objects.filter(pk=con_borrador.pk).exists())

    def test_solo_admin_elimina(self):
        cap = self.capacitacion()
        self.entrar(self.capacitador)
        r = self.client.post(url('eliminar', cap.pk))
        self.assertIn(r.status_code, (403, 404))
        self.assertTrue(Capacitacion.objects.filter(pk=cap.pk).exists())


def post_editor(preguntas, accion):
    """Lo que manda el formulario del editor (el de RR. HH. y el del capacitador)."""
    datos = {'accion': accion}
    for i, p in enumerate(preguntas, 1):
        datos[f'tipo_{i}'] = p['tipo']
        datos[f'texto_{i}'] = p['texto']
        datos[f'corta_{i}'] = p['respuesta_corta']
        for j, o in enumerate(p['opciones'], 1):
            if p['tipo'] == Pregunta.ALTERNATIVAS:
                datos[f'opcion_{i}_{j}'] = o['texto']
            if o['correcta']:
                datos[f'correcta_{i}'] = o['texto'] if p['tipo'] == Pregunta.VF else str(j)
    return datos


class ExamenEnLineaCapacitadorTests(Base):
    """Pedido de RR. HH. (2026-12-22): el capacitador crea el examen en la plataforma, como un formulario con su
    clave, en vez de solo subir un archivo; RR. HH. lo revisa y publica y el sistema califica solo."""

    def test_pantalla_ofrece_crear_en_linea_y_adjuntar_archivo(self):
        cap = self.ejecutada()
        self.entrar(self.capacitador)
        r = self.client.get(url('entregar_examen', cap.pk))
        self.assertContains(r, 'name="texto_10"')
        self.assertContains(r, 'Entregar a RR. HH.')
        self.assertContains(r, 'adjuntar el examen en un archivo')

    def test_borrador_no_cuenta_como_entregado_y_entregar_avisa_a_rrhh(self):
        cap = self.ejecutada()
        self.entrar(self.capacitador)
        r = self.client.post(url('entregar_examen', cap.pk), post_editor(preguntas_validas()[:4], 'borrador'))
        self.assertRedirects(r, url('entregar_examen', cap.pk))
        examen = cap.examenes.get()
        self.assertEqual((examen.estado, examen.entregado_en), (Examen.BORRADOR, None))
        self.assertEqual(examen.preguntas.count(), 4)
        self.assertEqual(op.estado_capacitacion(cap)[0], 'Preparar examen')
        self.assertContains(self.client.get(url('portal') + '?vista=a_cargo'), 'Continuar examen')
        # Incompleto: no se entrega.
        self.client.post(url('entregar_examen', cap.pk), post_editor(preguntas_validas()[:4], 'entregar'))
        examen.refresh_from_db()
        self.assertIsNone(examen.entregado_en)
        self.assertFalse(Aviso.objects.filter(tipo='examen_entregado').exists())
        r = self.client.post(url('entregar_examen', cap.pk), post_editor(preguntas_validas(), 'entregar'))
        self.assertRedirects(r, url('portal') + '?vista=a_cargo')
        examen.refresh_from_db()
        self.assertIsNotNone(examen.entregado_en)
        self.assertEqual(examen.estado, Examen.BORRADOR)  # el personal aún no lo ve
        self.assertEqual(examen.preguntas.count(), 10)
        self.assertEqual(op.estado_capacitacion(cap)[0], 'Revisión de RR. HH.')
        self.assertTrue(Aviso.objects.filter(tipo='examen_entregado', perfil=self.rrhh).exists())
        self.assertContains(self.client.get(url('portal') + '?vista=a_cargo'), 'Examen entregado')

    def test_rrhh_publica_lo_armado_y_se_califica_solo(self):
        cap = self.ejecutada()
        self.entrar(self.capacitador)
        self.client.post(url('entregar_examen', cap.pk), post_editor(preguntas_validas(), 'entregar'))
        self.entrar(self.rrhh)
        r = self.client.get(url('examen', cap.pk))
        self.assertContains(r, 'El capacitador armó este borrador en línea')
        self.assertContains(r, 'Escribe la pregunta">Pregunta 1</textarea>')
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 10)):
            self.client.post(url('examen', cap.pk), post_editor(preguntas_validas(), 'publicar'))
        examen = cap.examen_vigente()
        self.assertIsNotNone(examen)
        conv = cap.convocatorias.get(perfil=self.ana)
        self.entrar(self.ana)
        with mock.patch('capacitaciones.reglas.hoy', return_value=date(2026, 12, 11)):
            self.client.post(url('dar_examen', conv.pk), self.respuestas_post(examen, buenas=8))
        res = Resultado.objects.get(convocatoria=conv)
        self.assertEqual(res.aciertos, 8)

    def test_antes_de_la_ejecucion_solo_borrador(self):
        cap = self.capacitacion()
        self.entrar(self.capacitador)
        r = self.client.get(url('entregar_examen', cap.pk))
        self.assertNotContains(r, 'value="entregar"')
        self.client.post(url('entregar_examen', cap.pk), post_editor(preguntas_validas(), 'entregar'))
        self.assertFalse(cap.examenes.filter(entregado_en__isnull=False).exists())
        self.client.post(url('entregar_examen', cap.pk), post_editor(preguntas_validas(), 'borrador'))
        self.assertEqual(cap.examenes.get().preguntas.count(), 10)

    def test_publicado_ya_no_se_cambia_desde_el_capacitador(self):
        cap = self.con_examen()
        self.entrar(self.capacitador)
        r = self.client.get(url('entregar_examen', cap.pk))
        self.assertContains(r, 'Examen publicado')
        self.assertNotContains(r, 'name="texto_1"')
        with self.assertRaises(ValidationError):
            op.armar_examen_capacitador(cap, preguntas_validas(), entregar=False, actor=self.u_cap)

    def test_vista_previa_del_capacitador_y_no_de_otros(self):
        cap = self.ejecutada()
        self.entrar(self.capacitador)
        self.client.post(url('entregar_examen', cap.pk), post_editor(preguntas_validas(), 'borrador'))
        r = self.client.get(url('examen_previa', cap.pk))
        self.assertContains(r, 'Vista previa')
        self.assertContains(r, url('entregar_examen', cap.pk))
        self.entrar(self.ana)
        self.assertEqual(self.client.get(url('examen_previa', cap.pk)).status_code, 403)

    def test_archivo_sigue_funcionando(self):
        cap = self.ejecutada()
        self.entrar(self.capacitador)
        r = self.client.post(url('entregar_examen', cap.pk), {'accion': 'archivo', 'examen': pdf('examen.pdf')})
        self.assertRedirects(r, url('portal'))
        self.assertEqual(op.estado_capacitacion(cap)[0], 'Revisión de RR. HH.')

    def test_borrador_de_rrhh_sigue_contando_como_entregado(self):
        cap = self.ejecutada()
        op.guardar_examen(cap, preguntas_validas()[:2], publicar=False, actor=self.u_rrhh)
        self.assertEqual(op.estado_capacitacion(cap)[0], 'Revisión de RR. HH.')

    def test_hasta_seis_alternativas_y_sin_repetidas(self):
        cap = self.ejecutada()
        preguntas = preguntas_validas()
        preguntas[0]['opciones'] = [{'texto': f'Opción {k}', 'correcta': k == 6} for k in range(1, 7)]
        self.entrar(self.capacitador)
        self.client.post(url('entregar_examen', cap.pk), post_editor(preguntas, 'entregar'))
        p1 = cap.examenes.get().preguntas.get(orden=1)
        self.assertEqual(p1.opciones.count(), 6)
        self.assertTrue(p1.opciones.get(orden=6).correcta)
        repetidas = preguntas_validas()
        repetidas[2]['opciones'][1]['texto'] = '  CORRECTA '
        with self.assertRaisesMessage(ValidationError, 'alternativas repetidas'):
            op.armar_examen_capacitador(cap, repetidas, entregar=True, actor=self.u_cap)


class CorregirEvidenciaTests(Base):
    """Pedido del Gerente (2026-12-23): las otras evidencias las sube el capacitador, pero solo RR. HH. las corrige.
    Nada se borra: el archivo anterior queda en el almacén y la bitácora guarda el cambio y el motivo."""

    def registro(self, cap):
        return cap.evidencias.get(tipo=Evidencia.REGISTRO_FIRMADO)

    def test_rrhh_reemplaza_archivo_y_queda_en_historial(self):
        cap = self.ejecutada()
        ev = self.registro(cap)
        ruta_vieja, sha_viejo = ev.archivo, ev.sha256
        self.entrar(self.rrhh)
        html = self.client.get(url('capacitacion', cap.pk)).content.decode()
        self.assertIn('Otras evidencias', html)
        self.assertIn(f'dlg-ev-{ev.pk}', html)
        nuevo = SimpleUploadedFile('asistencia-corregida.pdf', b'%PDF-1.4 otro contenido', 'application/pdf')
        r = self.client.post(url('corregir_evidencia', ev.pk), {'archivo': nuevo, 'motivo': 'Se subió la lista equivocada'})
        self.assertRedirects(r, url('capacitacion', cap.pk))
        ev.refresh_from_db()
        self.assertEqual(ev.nombre, 'asistencia-corregida.pdf')
        self.assertNotEqual(ev.sha256, sha_viejo)
        self.assertEqual(ev.subido_por, self.u_rrhh)
        self.assertTrue(archivos.obtener_almacen().exists(ruta_vieja))  # el anterior no se borra
        evento = cap.eventos.get(accion__startswith='Evidencia corregida')
        self.assertEqual(evento.cambios['ruta_anterior'][0], ruta_vieja)
        self.assertEqual(evento.cambios['motivo'][1], 'Se subió la lista equivocada')

    def test_rrhh_cambia_tipo_entre_registro_y_examen(self):
        cap = self.ejecutada()
        ev = self.registro(cap)
        self.entrar(self.rrhh)
        self.client.post(url('corregir_evidencia', ev.pk), {'tipo': Evidencia.EXAMEN_CAPACITADOR, 'motivo': 'Era el examen'})
        ev.refresh_from_db()
        self.assertEqual(ev.tipo, Evidencia.EXAMEN_CAPACITADOR)

    def test_sin_motivo_o_sin_cambio_no_corrige(self):
        cap = self.ejecutada()
        ev = self.registro(cap)
        self.entrar(self.rrhh)
        self.client.post(url('corregir_evidencia', ev.pk), {'archivo': pdf(), 'motivo': ''})
        self.client.post(url('corregir_evidencia', ev.pk), {'motivo': 'Nada que cambiar'})
        ev.refresh_from_db()
        self.assertFalse(cap.eventos.filter(accion__startswith='Evidencia corregida').exists())
        with self.assertRaises(ValidationError):
            op.corregir_evidencia(cap.evidencias.get(tipo=Evidencia.FOTO_SESION), motivo='x', archivo=pdf())

    def test_capacitador_solo_sube_no_corrige(self):
        cap = self.ejecutada()
        ev = self.registro(cap)
        sha = ev.sha256
        for perfil in (self.capacitador, self.ana):
            self.entrar(perfil)
            r = self.client.post(url('corregir_evidencia', ev.pk), {'archivo': pdf(), 'motivo': 'Quiero cambiarlo'})
            self.assertEqual(r.status_code, 403)
        ev.refresh_from_db()
        self.assertEqual(ev.sha256, sha)
        # Sigue pudiendo subir lo suyo (el examen).
        self.entrar(self.capacitador)
        self.assertEqual(self.client.get(url('entregar_examen', cap.pk)).status_code, 200)
