"""Pruebas del portal de clientes: registro, acceso, aislamiento entre empresas y separación LIMS/portal."""
import tempfile
from decimal import Decimal

from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlsafe_base64_encode

from clientes.models import Cliente
from servicios.models import Cotizacion

from .forms import ruc_valido
from .models import CuentaPortal, MembresiaCliente, RespuestaCotizacion
from .tokens import token_verificacion

PORTAL = dict(ROOT_URLCONF='grupovicaf.urls_clientes', SITE_ROLE='clientes', LOGIN_URL='portal:ingresar',
              EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')


def crear_cliente(ruc, nombre):
    return Cliente.objects.create(ruc=ruc, razon_social=nombre, persona_contacto='Contacto',
                                  correo_contacto=f'contacto@{ruc}.pe')


def crear_cuenta(correo, clave='Clave-segura-2026', activa=True):
    user = User.objects.create_user(username=correo, email=correo, password=clave, first_name='Ana',
                                    last_name='Rojas', is_active=activa)
    cuenta = CuentaPortal.objects.create(user=user, dni='12345678', celular='987654321',
                                         acepta_terminos_en=timezone.now(),
                                         correo_verificado_en=timezone.now() if activa else None)
    return user, cuenta


def crear_cotizacion(cliente, estado='Enviada', numero='OF-1'):
    return Cotizacion.objects.create(cliente=cliente, numero_oferta=numero, asunto_servicio='Ensayos de concreto',
                                     persona_contacto='Ana', correo_contacto='ana@empresa.pe',
                                     telefono_contacto='987654321', estado=estado,
                                     monto_total=Decimal('1180.00'))


class RucTests(TestCase):
    def test_digito_verificador(self):
        self.assertTrue(ruc_valido('20131312955'))   # SUNAT
        self.assertFalse(ruc_valido('20131312954'))
        self.assertFalse(ruc_valido('1234'))


@override_settings(**PORTAL)
class RegistroTests(TestCase):
    datos = {'tipo_persona': 'empresa', 'ruc': '20131312955', 'razon_social': 'Constructora Uno SAC',
             'nombres': 'Ana', 'apellidos': 'Rojas', 'celular': '987654321',
             'correo': 'Ana@Empresa.pe', 'clave': 'Cajamarca-ensayos-77', 'acepta': 'on'}

    def setUp(self):
        cache.clear()  # el límite de intentos vive en el cache

    def test_registro_crea_cuenta_inactiva_y_verifica(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse('portal:registro'), self.datos)
        self.assertRedirects(r, reverse('portal:registro_enviado'))
        user = User.objects.get(email='ana@empresa.pe')
        self.assertFalse(user.is_active)
        self.assertEqual(len(mail.outbox), 1)
        enlace = reverse('portal:verificar', args=[urlsafe_base64_encode(str(user.pk).encode()),
                                                   token_verificacion.make_token(user)])
        r = self.client.get(enlace)
        self.assertRedirects(r, reverse('portal:acceso'))
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        # El enlace es de un solo uso.
        self.client.logout()
        self.assertEqual(self.client.get(enlace).status_code, 400)

    def test_registro_empresa_pide_acceso_pendiente(self):
        cliente = crear_cliente('20131312955', 'Constructora Uno SAC')
        self.client.post(reverse('portal:registro'), self.datos)
        m = MembresiaCliente.objects.get()
        self.assertEqual((m.cliente, m.tipo_documento, m.estado), (cliente, 'ruc', MembresiaCliente.PENDIENTE))

    def test_empresa_exige_ruc_valido(self):
        r = self.client.post(reverse('portal:registro'), {**self.datos, 'ruc': '20131312954'})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(email='ana@empresa.pe').exists())

    def test_persona_natural_con_dni_encuentra_su_ruc_10(self):
        from .forms import ruc_de_dni
        cliente = crear_cliente(ruc_de_dni('12345678'), 'Ana Rojas')
        datos = {**self.datos, 'tipo_persona': 'natural', 'dni': '12345678', 'ruc': '', 'razon_social': ''}
        r = self.client.post(reverse('portal:registro'), datos)
        self.assertRedirects(r, reverse('portal:registro_enviado'))
        m = MembresiaCliente.objects.get()
        self.assertEqual((m.cliente, m.tipo_documento, m.ruc), (cliente, 'dni', '12345678'))
        self.assertEqual(CuentaPortal.objects.get().tipo_persona, 'natural')

    def test_persona_natural_exige_dni(self):
        r = self.client.post(reverse('portal:registro'), {**self.datos, 'tipo_persona': 'natural', 'dni': '123'})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_completar_registro_con_google(self):
        session = self.client.session
        session['portal_google'] = {'correo': 'ana.google@gmail.com', 'sub': '123', 'nombres': 'Ana', 'apellidos': 'Rojas'}
        session.save()
        datos = {k: v for k, v in self.datos.items() if k not in ('correo', 'clave')}
        r = self.client.post(reverse('portal:registro'), datos)
        self.assertRedirects(r, reverse('portal:acceso'))
        user = User.objects.get(email='ana.google@gmail.com')
        self.assertTrue(user.is_active)
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.cuenta_portal.google_sub, '123')

    def test_google_sin_configurar_avisa(self):
        with self.settings(GOOGLE_OAUTH_CLIENT_ID='', GOOGLE_OAUTH_CLIENT_SECRET=''):
            self.assertRedirects(self.client.get(reverse('portal:google')), reverse('portal:ingresar'))

    def test_google_rechaza_estado_falso(self):
        r = self.client.get(reverse('portal:google_volver'), {'state': 'x', 'code': 'y'})
        self.assertRedirects(r, reverse('portal:ingresar'))

    def test_correo_existente_no_se_revela(self):
        crear_cuenta('ana@empresa.pe')
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse('portal:registro'), self.datos)
        self.assertRedirects(r, reverse('portal:registro_enviado'))
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(User.objects.filter(email__iexact='ana@empresa.pe').count(), 1)


@override_settings(**PORTAL)
class AccesoTests(TestCase):
    def setUp(self):
        self.user, self.cuenta = crear_cuenta('ana@empresa.pe')
        self.cliente = crear_cliente('20131312955', 'Constructora Uno SAC')
        self.client.force_login(self.user)

    def test_sin_aprobacion_no_ve_nada(self):
        crear_cotizacion(self.cliente)
        r = self.client.post(reverse('portal:acceso'), {'ruc': '20131312955', 'cargo': 'Residente'})
        self.assertRedirects(r, reverse('portal:acceso'))
        m = MembresiaCliente.objects.get()
        self.assertEqual(m.estado, MembresiaCliente.PENDIENTE)
        self.assertEqual(m.cliente, self.cliente)
        self.assertRedirects(self.client.get(reverse('portal:inicio')), reverse('portal:acceso'))
        self.assertRedirects(self.client.get(reverse('portal:cotizaciones')), reverse('portal:acceso'))

    def test_coincide_contacto_marca_pero_no_aprueba(self):
        crear_cotizacion(self.cliente).__class__.objects.update(correo_contacto='ana@empresa.pe')
        self.client.post(reverse('portal:acceso'), {'ruc': '20131312955', 'cargo': 'Residente'})
        m = MembresiaCliente.objects.get()
        self.assertTrue(m.coincide_contacto)
        self.assertEqual(m.estado, MembresiaCliente.PENDIENTE)

    def test_ruc_invalido(self):
        r = self.client.post(reverse('portal:acceso'), {'ruc': '20131312954', 'cargo': 'Residente'})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(MembresiaCliente.objects.exists())


@override_settings(**PORTAL)
class AislamientoTests(TestCase):
    def setUp(self):
        self.user, self.cuenta = crear_cuenta('ana@empresa.pe')
        self.mio = crear_cliente('20131312955', 'Constructora Uno SAC')
        self.ajeno = crear_cliente('20100047218', 'Otra Empresa SAC')
        m = MembresiaCliente.objects.create(cuenta=self.cuenta, cliente=self.mio, ruc=self.mio.ruc)
        m.aprobar(por=None)
        self.cot_mia = crear_cotizacion(self.mio, numero='OF-MIA')
        self.cot_ajena = crear_cotizacion(self.ajeno, numero='OF-AJENA')
        self.borrador = crear_cotizacion(self.mio, estado='Pendiente', numero='OF-BORRADOR')
        self.client.force_login(self.user)

    def test_lista_solo_las_suyas_y_enviadas(self):
        r = self.client.get(reverse('portal:cotizaciones'))
        self.assertContains(r, 'OF-MIA')
        self.assertNotContains(r, 'OF-AJENA')
        self.assertNotContains(r, 'OF-BORRADOR')  # aún no enviada al cliente

    def test_ajena_da_404(self):
        for nombre in ('portal:cotizacion', 'portal:cotizacion_pdf'):
            self.assertEqual(self.client.get(reverse(nombre, args=[self.cot_ajena.pk])).status_code, 404)
        r = self.client.post(reverse('portal:responder_cotizacion', args=[self.cot_ajena.pk]), {'decision': 'acepta'})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(RespuestaCotizacion.objects.exists())

    def test_no_puede_elegir_empresa_ajena(self):
        r = self.client.post(reverse('portal:cambiar_empresa'), {'cliente': self.ajeno.pk})
        self.assertEqual(r.status_code, 404)

    def test_aceptar_y_rechazar(self):
        r = self.client.post(reverse('portal:responder_cotizacion', args=[self.cot_mia.pk]), {'decision': 'rechaza'})
        self.assertFalse(RespuestaCotizacion.objects.exists())  # rechazo sin motivo
        r = self.client.post(reverse('portal:responder_cotizacion', args=[self.cot_mia.pk]), {'decision': 'acepta'})
        self.assertRedirects(r, reverse('portal:cotizacion', args=[self.cot_mia.pk]))
        self.assertEqual(RespuestaCotizacion.objects.get().decision, 'acepta')
        self.cot_mia.refresh_from_db()
        self.assertEqual(self.cot_mia.estado, 'Enviada')  # «Aceptada» la pone el laboratorio (RN-08)
        # Ya respondida: no se puede responder otra vez.
        self.client.post(reverse('portal:responder_cotizacion', args=[self.cot_mia.pk]), {'decision': 'acepta'})
        self.assertEqual(RespuestaCotizacion.objects.count(), 1)

    def test_revocada_pierde_acceso(self):
        MembresiaCliente.objects.update(estado=MembresiaCliente.REVOCADA)
        self.assertEqual(self.client.get(reverse('portal:cotizacion', args=[self.cot_mia.pk])).status_code, 302)

    def test_tablero_solo_muestra_lo_suyo(self):
        r = self.client.get(reverse('portal:inicio'))
        self.assertContains(r, 'Responde la cotización OF-MIA')
        self.assertNotContains(r, 'OF-AJENA')
        self.assertNotContains(r, 'OF-BORRADOR')
        self.assertEqual(r.context['t']['kpi']['por_responder'], 1)

    def test_noindex(self):
        r = self.client.get(reverse('portal:inicio'))
        self.assertContains(r, 'noindex')


class SeparacionLimsPortalTests(TestCase):
    def setUp(self):
        cache.clear()
        self.externo, _ = crear_cuenta('ana@empresa.pe')
        self.interno = User.objects.create_user('tecnico', 'tec@grupovicaf.com', 'Clave-interna-2026', is_staff=True)

    @override_settings(SITE_ROLE='lab')
    def test_lims_rechaza_cuenta_del_portal(self):
        self.assertIsNone(authenticate(username='ana@empresa.pe', password='Clave-segura-2026'))
        self.assertIsNotNone(authenticate(username='tecnico', password='Clave-interna-2026'))

    @override_settings(SITE_ROLE='clientes')
    def test_portal_rechaza_personal(self):
        self.assertIsNotNone(authenticate(username='ana@empresa.pe', password='Clave-segura-2026'))
        self.assertIsNone(authenticate(username='tecnico', password='Clave-interna-2026'))

    @override_settings(SITE_ROLE='clientes')
    def test_portal_admite_superusuario(self):
        User.objects.create_superuser('jefe', 'jefe@grupovicaf.com', 'Clave-jefe-2026')
        self.assertIsNotNone(authenticate(username='jefe', password='Clave-jefe-2026'))

    @override_settings(**PORTAL)
    def test_superusuario_ve_en_solo_lectura(self):
        cliente = crear_cliente('20131312955', 'Constructora Uno SAC')
        cot = crear_cotizacion(cliente, numero='OF-VISTA')
        jefe = User.objects.create_superuser('jefe', 'jefe@grupovicaf.com', 'Clave-jefe-2026')
        self.client.force_login(jefe)
        r = self.client.get(reverse('portal:cotizacion', args=[cot.pk]))
        self.assertContains(r, 'solo lectura')
        self.client.post(reverse('portal:responder_cotizacion', args=[cot.pk]), {'decision': 'acepta'})
        self.assertFalse(RespuestaCotizacion.objects.exists())

    @override_settings(**PORTAL)
    def test_limite_de_intentos(self):
        url = reverse('portal:ingresar')
        for _ in range(5):
            self.client.post(url, {'username': 'ana@empresa.pe', 'password': 'mala'})
        r = self.client.post(url, {'username': 'ana@empresa.pe', 'password': 'Clave-segura-2026'})
        self.assertRedirects(r, url)
        self.assertNotIn('_auth_user_id', self.client.session)


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab',
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class PantallaLaboratorioTests(TestCase):
    def setUp(self):
        cache.clear()
        self.jefe = User.objects.create_superuser('jefe', 'jefe@grupovicaf.com', 'Clave-jefe-2026')
        self.cliente = crear_cliente('20131312955', 'Constructora Uno SAC')
        self.user, self.cuenta = crear_cuenta('ana@empresa.pe')
        self.m = MembresiaCliente.objects.create(cuenta=self.cuenta, cliente=self.cliente, ruc=self.cliente.ruc)
        self.client.force_login(self.jefe)

    def test_bandeja_lista_la_solicitud(self):
        r = self.client.get(reverse('portal_lab:bandeja'))
        self.assertContains(r, 'Ana Rojas')
        self.assertContains(r, 'Constructora Uno SAC')

    def test_sin_permiso_no_entra(self):
        tecnico = User.objects.create_user('tec', 'tec@grupovicaf.com', 'Clave-tec-2026')
        self.client.force_login(tecnico)
        self.assertIn(self.client.get(reverse('portal_lab:bandeja')).status_code, (302, 403))

    def test_aprobar_activa_avisa_y_deja_bitacora(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('portal_lab:aprobar', args=[self.m.pk]), {'rol': 'administrador'})
        self.m.refresh_from_db()
        self.assertEqual((self.m.estado, self.m.rol, self.m.aprobado_por), (MembresiaCliente.ACTIVA, 'administrador', self.jefe))
        self.assertEqual(len(mail.outbox), 1)
        from .models import EventoPortal
        self.assertTrue(EventoPortal.objects.filter(accion='acceso_aprobado').exists())

    def test_aprobar_un_ruc_sin_cliente_exige_elegirlo(self):
        m2 = MembresiaCliente.objects.create(cuenta=self.cuenta, ruc='20100047218', razon_social_declarada='Otra SAC')
        self.client.post(reverse('portal_lab:aprobar', args=[m2.pk]), {'rol': 'consulta'})
        m2.refresh_from_db()
        self.assertEqual(m2.estado, MembresiaCliente.PENDIENTE)
        self.client.post(reverse('portal_lab:aprobar', args=[m2.pk]), {'rol': 'consulta', 'cliente': self.cliente.pk})
        m2.refresh_from_db()
        self.assertEqual((m2.estado, m2.cliente), (MembresiaCliente.ACTIVA, self.cliente))

    def test_rechazar_y_revocar_no_borran(self):
        self.client.post(reverse('portal_lab:rechazar', args=[self.m.pk]), {'motivo': 'No es de la empresa'})
        self.m.refresh_from_db()
        self.assertEqual((self.m.estado, self.m.motivo_rechazo), (MembresiaCliente.RECHAZADA, 'No es de la empresa'))
        self.assertTrue(MembresiaCliente.objects.filter(pk=self.m.pk).exists())
        self.m.estado = MembresiaCliente.ACTIVA
        self.m.save()
        self.client.post(reverse('portal_lab:revocar', args=[self.m.pk]))
        self.m.refresh_from_db()
        self.assertEqual(self.m.estado, MembresiaCliente.REVOCADA)

    def test_invitar_envia_el_enlace(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('portal_lab:invitar'), {'cliente': self.cliente.pk, 'correo': 'Nuevo@Empresa.pe', 'rol': 'consulta'})
        from .models import InvitacionPortal
        inv = InvitacionPortal.objects.get()
        self.assertEqual((inv.correo, inv.vigente), ('nuevo@empresa.pe', True))
        self.assertIn('/invitacion/', mail.outbox[0].body)


@override_settings(**PORTAL)
class InvitacionTests(TestCase):
    def setUp(self):
        cache.clear()
        from . import gestion
        self.jefe = User.objects.create_superuser('jefe', 'jefe@grupovicaf.com', 'Clave-jefe-2026')
        self.cliente = crear_cliente('20131312955', 'Constructora Uno SAC')
        self.inv = gestion.invitar(self.cliente, 'nuevo@empresa.pe', 'administrador', self.jefe)

    datos = {'nombres': 'Luis', 'apellidos': 'Quispe', 'celular': '912345678', 'clave': 'Cajamarca-ensayos-77', 'acepta': 'on'}

    def test_aceptar_crea_cuenta_con_acceso_directo(self):
        r = self.client.post(reverse('portal:invitacion', args=[self.inv.token]), self.datos)
        self.assertRedirects(r, reverse('portal:inicio'))
        m = MembresiaCliente.objects.get()
        self.assertEqual((m.estado, m.rol, m.cliente), (MembresiaCliente.ACTIVA, 'administrador', self.cliente))
        self.inv.refresh_from_db()
        self.assertIsNotNone(self.inv.usada_en)

    def test_un_solo_uso(self):
        self.client.post(reverse('portal:invitacion', args=[self.inv.token]), self.datos)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('portal:invitacion', args=[self.inv.token])).status_code, 410)

    def test_vencida_o_cancelada(self):
        from datetime import timedelta
        self.inv.vence_en = timezone.now() - timedelta(minutes=1)
        self.inv.save()
        self.assertEqual(self.client.get(reverse('portal:invitacion', args=[self.inv.token])).status_code, 410)
        self.assertEqual(self.client.get(reverse('portal:invitacion', args=['inventado'])).status_code, 410)

    def test_reinvitar_cancela_la_anterior(self):
        from . import gestion
        nueva = gestion.invitar(self.cliente, 'nuevo@empresa.pe', 'consulta', self.jefe)
        self.inv.refresh_from_db()
        self.assertTrue(self.inv.cancelada)
        self.assertTrue(nueva.vigente)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', CELERY_TASK_ALWAYS_EAGER=True,
                   ROOT_URLCONF='grupovicaf.urls_clientes', SITE_ROLE='clientes')
class AvisosTests(TestCase):
    def setUp(self):
        cache.clear()
        self.cliente = crear_cliente('20131312955', 'Constructora Uno SAC')
        self.user, self.cuenta = crear_cuenta('ana@empresa.pe')
        MembresiaCliente.objects.create(cuenta=self.cuenta, cliente=self.cliente, ruc=self.cliente.ruc).aprobar(por=None)
        from siteconfig.models import NegocioConfig
        NegocioConfig.objects.all().delete()
        NegocioConfig.objects.create(nombre='Grupo VICAF SAC', descripcion='x', direccion_calle='x', telefono='1',
                                     correo='informes@grupovicaf.com')

    def test_nueva_solicitud_avisa_al_laboratorio(self):
        otra, cuenta = crear_cuenta('luis@empresa.pe')
        with self.captureOnCommitCallbacks(execute=True):
            MembresiaCliente.objects.create(cuenta=cuenta, cliente=self.cliente, ruc=self.cliente.ruc)
        self.assertEqual([m.to for m in mail.outbox], [['informes@grupovicaf.com']])
        self.assertIn('pidió acceso', mail.outbox[0].body)

    def test_solicitud_sin_verificar_espera_al_correo_verificado(self):
        user = User.objects.create_user('sin@empresa.pe', 'sin@empresa.pe', 'Clave-segura-2026', is_active=False, first_name='Sin')
        cuenta = CuentaPortal.objects.create(user=user, dni='11112222', celular='999000111', acepta_terminos_en=timezone.now())
        with self.captureOnCommitCallbacks(execute=True):
            MembresiaCliente.objects.create(cuenta=cuenta, cliente=self.cliente, ruc=self.cliente.ruc)
        self.assertEqual(len(mail.outbox), 0)
        enlace = reverse('portal:verificar', args=[urlsafe_base64_encode(str(user.pk).encode()), token_verificacion.make_token(user)])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.get(enlace)
        self.assertEqual([m.to for m in mail.outbox], [['informes@grupovicaf.com']])

    def test_respuesta_a_cotizacion_avisa_al_laboratorio(self):
        cot = crear_cotizacion(self.cliente, numero='OF-RESP')
        with self.captureOnCommitCallbacks(execute=True):
            RespuestaCotizacion.objects.create(cotizacion=cot, cuenta=self.cuenta, decision='acepta')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('aceptó', mail.outbox[0].subject)

    def test_informe_listo_avisa_al_cliente_una_sola_vez(self):
        from .avisos import aviso_informe_listo
        from unittest import mock
        informe = mock.Mock(archivo_pdf='x.pdf', pdf_estado='listo', codigo_informe='INF-9')
        informe.solicitud.cotizacion = crear_cotizacion(self.cliente)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(aviso_informe_listo(informe), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(aviso_informe_listo(informe), 0)   # no se repite
        self.assertEqual([m.to for m in mail.outbox], [['ana@empresa.pe']])

    def test_sin_personas_con_acceso_no_marca_como_avisado(self):
        from .avisos import aviso_informe_listo
        from .models import EventoPortal
        from unittest import mock
        otro = crear_cliente('20100047218', 'Otra Empresa SAC')
        informe = mock.Mock(archivo_pdf='x.pdf', pdf_estado='listo', codigo_informe='INF-10')
        informe.solicitud.cotizacion = crear_cotizacion(otro, numero='OF-OTRA')
        self.assertEqual(aviso_informe_listo(informe), 0)
        self.assertFalse(EventoPortal.objects.filter(accion='aviso_informe').exists())


@override_settings(**PORTAL)
class AprobarConVoucherTests(TestCase):
    """El cliente puede aprobar él mismo (voucher + oferta firmada); no es obligatorio y respeta el rol."""

    def setUp(self):
        import shutil as _sh
        cache.clear()
        self.media = tempfile.mkdtemp()
        self.addCleanup(_sh.rmtree, self.media, True)
        self.cliente = crear_cliente('20131312955', 'Constructora Uno SAC')
        self.user, self.cuenta = crear_cuenta('ana@empresa.pe')
        self.m = MembresiaCliente.objects.create(cuenta=self.cuenta, cliente=self.cliente, ruc=self.cliente.ruc)
        self.m.aprobar(por=None, rol='administrador')
        self.cot = crear_cotizacion(self.cliente, numero='OF-APR')
        from servicios.models import CotizacionDetalle, CotizacionGrupo, Servicio
        servicio = Servicio.objects.create(codigo_facturacion='T-001', nombre='Compresión de probetas')
        grupo = CotizacionGrupo.objects.create(cotizacion=self.cot, nombre_grupo='Ensayos', orden=1)
        CotizacionDetalle.objects.create(grupo=grupo, servicio=servicio, descripcion_especifica='x', cantidad=1,
                                         precio_unitario=Decimal('1000.00'))
        self.cot.refresh_from_db()   # total real: 1 000 + IGV = 1 180
        self.client.force_login(self.user)

    def _datos(self, **extra):
        from django.core.files.uploadedfile import SimpleUploadedFile
        datos = {'codigo_voucher': 'OP-12345', 'monto_pagado': '1180.00',
                 'imagen_voucher': SimpleUploadedFile('voucher.pdf', b'%PDF-1.4 v', content_type='application/pdf'),
                 'documento_firmado': SimpleUploadedFile('oferta.pdf', b'%PDF-1.4 o', content_type='application/pdf')}
        datos.update(extra)
        return datos

    def _post(self, **extra):
        with override_settings(MEDIA_ROOT=self.media):
            with self.captureOnCommitCallbacks(execute=True):
                return self.client.post(reverse('portal:aprobar_cotizacion', args=[self.cot.pk]), self._datos(**extra))

    def test_el_administrador_aprueba_y_se_crea_el_proyecto(self):
        from proyectos.models import Proyecto
        from servicios.models import Voucher
        self._post()
        self.cot.refresh_from_db()
        self.assertEqual(self.cot.estado, 'Aceptada')
        self.assertEqual(Voucher.objects.get().codigo, 'OP-12345')
        self.assertEqual(Proyecto.objects.get().cotizacion, self.cot)
        self.assertTrue(RespuestaCotizacion.objects.get().aprobada_con_voucher)

    def test_avisa_al_laboratorio_que_aprobo(self):
        from siteconfig.models import NegocioConfig
        NegocioConfig.objects.all().delete()
        NegocioConfig.objects.create(nombre='Grupo VICAF SAC', descripcion='x', direccion_calle='x', telefono='1',
                                     correo='informes@grupovicaf.com')
        self._post()
        self.assertTrue(any('aprobó' in m.subject for m in mail.outbox))

    def test_rol_consulta_no_aprueba(self):
        MembresiaCliente.objects.update(rol='consulta')
        self._post()
        self.cot.refresh_from_db()
        self.assertEqual(self.cot.estado, 'Enviada')

    def test_datos_invalidos_no_aprueban(self):
        self._post(monto_pagado='99999.00')   # pasa del 110 % de lo cotizado
        self.cot.refresh_from_db()
        self.assertEqual(self.cot.estado, 'Enviada')

    def test_aprueba_sin_oferta_firmada_o_con_una_imagen(self):
        datos = self._datos()
        datos.pop('documento_firmado')
        with override_settings(MEDIA_ROOT=self.media), self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('portal:aprobar_cotizacion', args=[self.cot.pk]), datos)
        self.cot.refresh_from_db()
        self.assertEqual(self.cot.estado, 'Aceptada')

    def test_acepta_la_oferta_firmada_como_imagen(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self._post(documento_firmado=SimpleUploadedFile('wsp.jpg', b'\xff\xd8\xff\xe0 x', content_type='image/jpeg'))
        self.cot.refresh_from_db()
        self.assertEqual(self.cot.estado, 'Aceptada')

    def test_un_archivo_disfrazado_de_pdf_se_rechaza(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        falso = SimpleUploadedFile('oferta.pdf', b'<?php system($_GET["x"]); ?>', content_type='application/pdf')
        self._post(documento_firmado=falso)
        self.cot.refresh_from_db()
        self.assertEqual(self.cot.estado, 'Enviada')

    def test_no_aprueba_cotizacion_ajena_ni_dos_veces(self):
        otro = crear_cliente('20100047218', 'Otra Empresa SAC')
        ajena = crear_cotizacion(otro, numero='OF-AJ')
        r = self.client.post(reverse('portal:aprobar_cotizacion', args=[ajena.pk]), self._datos())
        self.assertEqual(r.status_code, 404)
        self._post()
        self._post()
        from servicios.models import Voucher
        self.assertEqual(Voucher.objects.count(), 1)

    def test_aceptar_sin_voucher_sigue_funcionando_y_luego_puede_aprobar(self):
        self.client.post(reverse('portal:responder_cotizacion', args=[self.cot.pk]), {'decision': 'acepta'})
        self.cot.refresh_from_db()
        self.assertEqual(self.cot.estado, 'Enviada')   # la intención no la aprueba
        self._post()
        self.cot.refresh_from_db()
        self.assertEqual(self.cot.estado, 'Aceptada')  # y luego puede aprobar con su voucher

    def test_vista_del_laboratorio_no_aprueba_por_el_cliente(self):
        jefe = User.objects.create_superuser('jefe', 'jefe@grupovicaf.com', 'Clave-jefe-2026')
        self.client.force_login(jefe)
        self._post()
        self.cot.refresh_from_db()
        self.assertEqual(self.cot.estado, 'Enviada')


@override_settings(**PORTAL, MIDDLEWARE=__import__('django.conf', fromlist=['settings']).settings.MIDDLEWARE + ['portal_clientes.middleware.PortalCabecerasMiddleware'])
class CabecerasSeguridadTests(TestCase):
    def test_politica_de_seguridad_y_cabeceras(self):
        r = self.client.get(reverse('portal:ingresar'))
        csp = r['Content-Security-Policy']
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("'unsafe-inline'", csp.split('style-src')[0])      # ningún script en línea
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')
        self.assertIn('noindex', r['X-Robots-Tag'])

    def test_las_paginas_no_traen_scripts_en_linea(self):
        import re
        user, cuenta = crear_cuenta('csp@empresa.pe')
        cli = crear_cliente('20131312955', 'Constructora Uno SAC')
        MembresiaCliente.objects.create(cuenta=cuenta, cliente=cli, ruc=cli.ruc).aprobar(por=None)
        self.client.force_login(user)
        for nombre in ('portal:inicio', 'portal:cotizaciones', 'portal:proyectos', 'portal:informes', 'portal:empresa'):
            html = self.client.get(reverse(nombre)).content.decode()
            self.assertFalse(re.search(r'<script(?![^>]*\bsrc=)[^>]*>', html), f'script en línea en {nombre}')
            self.assertFalse(re.search(r'\son[a-z]+="', html), f'manejador en línea en {nombre}')
