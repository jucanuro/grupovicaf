"""M1 y M2 del informe de pruebas del LIMS (2026-12-23)."""
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from clientes.models import Cliente
from servicios.models import Cotizacion, Voucher
from trabajadores.testing import crear_trabajador, rol_con_permisos


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class AprobacionYEliminacionCotizacionTests(TestCase):
    """M1 y M2 (informe de errores 2026-12-23)."""

    @classmethod
    def setUpTestData(cls):
        cls.cliente = Cliente.objects.create(ruc='20123456784', razon_social='Cliente Medios SAC')
        cls.admin, _ = crear_trabajador('admin.medios', rol_con_permisos(
            'Admin medios', 'cotizaciones.ver', 'cotizaciones.eliminar'))
        cls.admin.is_superuser = True
        cls.admin.save(update_fields=['is_superuser'])

    def setUp(self):
        self.client.force_login(self.admin)

    def _cotizacion(self, numero, estado='Enviada'):
        return Cotizacion.objects.create(
            cliente=self.cliente, numero_oferta=numero, estado=estado, asunto_servicio='Ensayos',
            persona_contacto='Ana', correo_contacto='ana@example.com', telefono_contacto='999999999',
        )

    def test_si_falla_el_proyecto_no_queda_aceptada_ni_voucher(self):
        from proyectos.models import Proyecto
        cot = self._cotizacion('T-M1')
        with patch('servicios.aprobacion.Proyecto.objects.get_or_create', side_effect=RuntimeError('detalle interno')):
            r = self.client.post(reverse('servicios:aprobar_cotizacion', args=[cot.pk]), {'usuario_interno': '1'})
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('no se guardó ningún cambio', html)
        self.assertNotIn('detalle interno', html)
        cot.refresh_from_db()
        self.assertEqual(cot.estado, 'Enviada')
        self.assertFalse(Proyecto.objects.filter(cotizacion=cot).exists())
        self.assertFalse(Voucher.objects.filter(cotizacion=cot).exists())

    def test_la_confirmacion_de_eliminar_abre_y_elimina(self):
        cot = self._cotizacion('T-M2', estado='Pendiente')
        url = reverse('servicios:eliminar_cotizacion', args=[cot.pk])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn('T-M2', r.content.decode())
        self.assertIn(reverse('servicios:lista_cotizaciones'), r.content.decode())
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertFalse(Cotizacion.objects.filter(pk=cot.pk).exists())

    def test_una_aceptada_no_se_elimina_y_muestra_el_motivo(self):
        cot = self._cotizacion('T-M2B', estado='Aceptada')
        r = self.client.post(reverse('servicios:eliminar_cotizacion', args=[cot.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertIn('No se puede eliminar', r.content.decode())
        self.assertTrue(Cotizacion.objects.filter(pk=cot.pk).exists())
