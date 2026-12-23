from django.test import TestCase, override_settings
from django.urls import reverse

from trabajadores.testing import crear_trabajador, rol_con_permisos

from .models import Cliente


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class AltaClienteValidaTests(TestCase):
    """M5 (informe de errores 2026-12-23): el alta pide RUC de 8 a 11 dígitos y razón social, como el alta rápida."""

    @classmethod
    def setUpTestData(cls):
        cls.user, _ = crear_trabajador('comercial.clientes', rol_con_permisos(
            'Comercial clientes', 'clientes.ver', 'clientes.crear', 'clientes.editar'))

    def setUp(self):
        self.client.force_login(self.user)

    # El formulario siempre manda estos campos (vacíos si no se llenan).
    BASE = {'direccion': '', 'sitio_web': '', 'persona_contacto': '', 'cargo_contacto': '', 'celular_contacto': '',
            'correo_contacto': ''}

    def _crear(self, **datos):
        return self.client.post(reverse('clientes:crear_cliente'), {**self.BASE, **datos})

    def test_vacio_no_se_guarda(self):
        r = self._crear(ruc='', razon_social='')
        self.assertEqual(r.status_code, 200)
        self.assertIn('Escribe el RUC', r.content.decode())
        self.assertIn('Escribe la razón social', r.content.decode())
        self.assertFalse(Cliente.objects.exists())

    def test_ruc_invalido_no_se_guarda(self):
        for ruc in ('201234567890', '2012ABC4567', '1234567'):
            r = self._crear(ruc=ruc, razon_social='Empresa SAC')
            self.assertEqual(r.status_code, 200)
            self.assertIn('entre 8 y 11 dígitos', r.content.decode())
        self.assertFalse(Cliente.objects.exists())

    def test_ruc_y_dni_validos_se_guardan(self):
        self.assertEqual(self._crear(ruc='20123456789', razon_social='Empresa SAC').status_code, 302)
        self.assertEqual(self._crear(ruc='44556677', razon_social='Juan Pérez').status_code, 302)
        self.assertEqual(Cliente.objects.count(), 2)

    def test_editar_un_cliente_antiguo_con_ruc_raro_no_se_bloquea(self):
        cli = Cliente.objects.create(ruc='RUC-VIEJO', razon_social='Antiguo SAC')
        r = self.client.post(reverse('clientes:editar_cliente', args=[cli.pk]),
                             {**self.BASE, 'ruc': 'RUC-VIEJO', 'razon_social': 'Antiguo SAC EIRL'})
        self.assertEqual(r.status_code, 302)
        cli.refresh_from_db()
        self.assertEqual(cli.razon_social, 'Antiguo SAC EIRL')
