"""Comando sembrar_flujo_prueba: datos de PRUEBA del flujo completo, solo en local."""
import shutil
import tempfile
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from clientes.models import Cliente
from proyectos.models import Equipo, InformeFinal, ResultadoEnsayo, SesionEnsayo, SolicitudEnsayo
from servicios.models import Servicio

TMP = tempfile.mkdtemp(prefix='sembrar_flujo_')


@override_settings(ENSAYOS_FOTOS_DIR=f'{TMP}/fotos', INFORMES_PRIVADO_DIR=f'{TMP}/informes', MEDIA_ROOT=f'{TMP}/media')
class SembrarFlujoPruebaTests(TestCase):

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        for codigo, nombre in [('EC001', 'Compresión de probetas'), ('ES001', 'Contenido de humedad'),
                               ('ES002', 'Granulometría')]:
            Servicio.objects.create(codigo_facturacion=codigo, nombre=nombre)
        Cliente.objects.create(ruc='20111111111', razon_social='Cliente real', persona_contacto='X',
                               celular_contacto='9', correo_contacto='x@example.com')

    def test_solo_en_desarrollo(self):
        with override_settings(DEBUG=False), self.assertRaises(CommandError):
            call_command('sembrar_flujo_prueba', stdout=StringIO())
        self.assertFalse(Cliente.objects.filter(ruc__startswith='209991').exists())

    @override_settings(DEBUG=True)
    def test_flujo_completo_y_reset_sin_tocar_lo_demas(self):
        call_command('sembrar_flujo_prueba', stdout=StringIO())
        estados = dict(SolicitudEnsayo.objects.filter(codigo_solicitud__startswith='SOL-PRB')
                       .values_list('codigo_solicitud', 'estado'))
        self.assertEqual(estados['SOL-PRB-2026-001'], 'finalizado')
        self.assertEqual(estados['SOL-PRB-2026-003'], 'proceso')
        self.assertEqual(estados['SOL-PRB-2026-004'], 'pendiente')
        informes = InformeFinal.objects.filter(solicitud__codigo_solicitud__startswith='SOL-PRB')
        self.assertEqual(informes.count(), 2)
        self.assertFalse(informes.exclude(pdf_estado=InformeFinal.PDF_LISTO).exists())
        self.assertTrue(all(i.qr_code for i in informes))
        devuelto = ResultadoEnsayo.objects.get(detalle__solicitud__codigo_solicitud='SOL-PRB-2026-003',
                                               marcas_revision__has_key='carga_kn')
        self.assertEqual(devuelto.estado, ResultadoEnsayo.ESTADO_BORRADOR)
        self.assertEqual(SesionEnsayo.objects.filter(cerrada_en__isnull=True).count(), 1)
        self.assertTrue(Equipo.objects.exists())

        with self.assertRaises(CommandError):  # sin --reset no duplica
            call_command('sembrar_flujo_prueba', stdout=StringIO())
        call_command('sembrar_flujo_prueba', '--reset', stdout=StringIO())
        self.assertEqual(Cliente.objects.filter(ruc__startswith='209991').count(), 4)
        self.assertTrue(Cliente.objects.filter(ruc='20111111111').exists())
