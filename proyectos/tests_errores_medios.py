"""M4 y M6 del informe de pruebas del LIMS (2026-12-23)."""
from django.test import TestCase, override_settings
from django.urls import reverse

from clientes.models import Cliente
from proyectos.models import Proyecto, RecepcionMuestra, TipoMuestra
from servicios.models import Cotizacion
from trabajadores.testing import crear_trabajador, rol_con_permisos


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class ValidarInformePublicoTests(TestCase):
    def test_codigo_mal_escrito_da_404(self):
        for codigo in ('abc123', 'no-es-un-uuid', '12345678-1234-1234-1234-12345678901z'):
            self.assertEqual(self.client.get(f'/proyectos/v/{codigo}/').status_code, 404)

    def test_uuid_que_no_existe_da_404(self):
        self.assertEqual(self.client.get('/proyectos/v/0b6d3c2e-4f0a-4b8e-9a1d-2f3c4d5e6f70/').status_code, 404)


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class RecepcionNuevaObligatoriosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cli = Cliente.objects.create(ruc='20666666666', razon_social='Obra Seis SAC')
        cot = Cotizacion.objects.create(numero_oferta='VCF-OTE-2026-971', cliente=cli, estado='Aceptada',
                                        asunto_servicio='x', persona_contacto='X', correo_contacto='x@x.invalid',
                                        telefono_contacto='1')
        cls.proyecto = Proyecto.objects.create(nombre_proyecto='Obra', codigo_proyecto='P-SEIS', cliente=cli,
                                               cotizacion=cot)
        cls.tipo = TipoMuestra.objects.create(nombre='Suelo', sigla='SU')
        cls.usuario, _ = crear_trabajador('recep6', rol_con_permisos('Recepción 6', 'muestras.ver', 'muestras.crear'))

    def setUp(self):
        self.client.force_login(self.usuario)

    def _post(self, **datos):
        return self.client.post(reverse('proyectos:crear_recepcion_desde_proyecto', args=[self.proyecto.pk]), datos)

    def test_vacia_no_se_guarda_y_dice_que_falta(self):
        r = self._post()
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('Falta la procedencia u obra, quién entrega las muestras y al menos una muestra.', html)
        self.assertFalse(RecepcionMuestra.objects.exists())

    def test_sin_muestras_no_se_guarda(self):
        r = self._post(procedencia='Cantera', responsable_entrega='Luis')
        self.assertIn('Falta al menos una muestra.', r.content.decode())
        self.assertFalse(RecepcionMuestra.objects.exists())

    def test_procedencia_de_una_letra_no_basta(self):
        r = self._post(procedencia=' x ', responsable_entrega='Luis', **{'tipo_muestra_id[]': [self.tipo.pk]})
        self.assertIn('Falta la procedencia u obra.', r.content.decode())
        self.assertFalse(RecepcionMuestra.objects.exists())

    def test_completa_se_guarda(self):
        r = self._post(procedencia='Cantera', responsable_entrega='Luis', **{'tipo_muestra_id[]': [self.tipo.pk]})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(RecepcionMuestra.objects.get().muestras.count(), 1)
