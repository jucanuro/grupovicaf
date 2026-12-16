"""Pruebas del portal de clientes: registro, acceso, aislamiento entre empresas y separación LIMS/portal."""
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
