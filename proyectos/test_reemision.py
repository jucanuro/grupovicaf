"""HU-LIMS-70: reemisión de un informe emitido con versión nueva y QR del anterior «reemplazado»."""
import shutil
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from proyectos.models import BorradorInforme, InformeFinal, ReemisionInforme, ResultadoEnsayo
from proyectos.reemision import codigo_base
from proyectos.test_compresion import CompresionBase
from trabajadores.testing import crear_trabajador, rol_con_permisos

MEDIA_TMP = tempfile.mkdtemp(prefix='media_reemision_')


@override_settings(MEDIA_ROOT=MEDIA_TMP)
@patch('proyectos.views_informe_editor.generar_informe_editor')
class ReemisionInformeTests(CompresionBase):

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TMP, ignore_errors=True)

    def setUp(self):
        super().setUp()
        rol = rol_con_permisos('Jefe de laboratorio', 'informes.aprobar', 'informes.ver')
        self.user_jefe, self.jefe = crear_trabajador('jefe', rol, 'Carla Jefa')
        self.solicitud = self.mia.solicitud
        ayer = date.today() - timedelta(days=1)
        for d, t in ((self.mia, self.tecnico), (self.ajena, self.otro), (self.proctor, self.tecnico)):
            ResultadoEnsayo.objects.create(
                detalle=d, plantilla=ResultadoEnsayo.plantilla_para(d), fecha_ensayo=ayer,
                estado=ResultadoEnsayo.ESTADO_APROBADO, tecnico=t, terminado_en=timezone.now(),
                aprobado_por=self.jefe, aprobado_en=timezone.now(),
            )
        self.client.force_login(self.user_jefe)

    def emitir(self):
        self.client.get(reverse('proyectos:editor_informe', args=[self.solicitud.pk]))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('proyectos:emitir_informe', args=[self.solicitud.pk]))
        informe = InformeFinal.objects.get(solicitud=self.solicitud)
        # El PDF lo arma Celery; aquí basta un archivo para el historial.
        informe.archivo_pdf.save(f"{informe.codigo_informe}.pdf", ContentFile(b'%PDF-1.4 viejo'), save=False)
        informe.pdf_estado = InformeFinal.PDF_LISTO
        informe.estado_envio = 'enviado'
        informe.save()
        return informe

    def pedir(self, informe, motivo='El cliente corrigió la ubicación del proyecto', error_de='cliente'):
        return self.client.post(reverse('proyectos:reemitir_informe', args=[informe.pk]),
                                {'motivo': motivo, 'error_de': error_de}, follow=True)

    def test_codigo_base(self, _):
        self.assertEqual(codigo_base('INF-2026-0003'), 'INF-2026-0003')
        self.assertEqual(codigo_base('INF-2026-0003-R2'), 'INF-2026-0003')

    def test_reemitir_crea_version_nueva_y_el_qr_viejo_dice_reemplazado(self, tarea):
        informe = self.emitir()
        codigo_viejo, slug_viejo, pdf_viejo = informe.codigo_informe, informe.slug_validacion, informe.archivo_pdf.name

        r = self.pedir(informe)
        self.assertRedirects(r, reverse('proyectos:editor_informe', args=[self.solicitud.pk]))
        self.assertContains(r, 'Corrección R1')
        reemision = ReemisionInforme.objects.get(informe=informe)
        self.assertEqual(reemision.cargo, Decimal('10.00'))
        borrador = BorradorInforme.objects.get(solicitud=self.solicitud)
        self.assertFalse(borrador.emitido)
        # Mientras no se emite la versión nueva, la anterior sigue vigente.
        r = self.client.get(reverse('proyectos:validar_informe_publico', args=[slug_viejo]))
        self.assertContains(r, 'Informe válido')

        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('proyectos:emitir_informe', args=[self.solicitud.pk]))
        informe.refresh_from_db()
        reemision.refresh_from_db()
        self.assertEqual(informe.codigo_informe, f'{codigo_viejo}-R1')
        self.assertNotEqual(informe.slug_validacion, slug_viejo)
        self.assertEqual(informe.estado_envio, 'pendiente')
        self.assertEqual(informe.pdf_estado, InformeFinal.PDF_GENERANDO)
        self.assertEqual(reemision.estado, ReemisionInforme.ESTADO_EMITIDA)
        self.assertEqual(reemision.anterior_codigo, codigo_viejo)
        self.assertEqual(reemision.anterior_pdf, pdf_viejo)
        self.assertIn(codigo_viejo, reemision.anterior_html)
        tarea.delay.assert_called_with(informe.pk)

        r = self.client.get(reverse('proyectos:validar_informe_publico', args=[slug_viejo]))
        self.assertContains(r, 'Informe reemplazado')
        self.assertContains(r, f'{codigo_viejo}-R1')
        self.assertNotContains(r, self.solicitud.cotizacion.cliente.razon_social)
        r = self.client.get(reverse('proyectos:validar_informe_publico', args=[informe.slug_validacion]))
        self.assertContains(r, 'Informe válido')

        # El PDF reemplazado se conserva para el historial interno.
        r = self.client.get(reverse('proyectos:pdf_informe_reemplazado', args=[reemision.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b''.join(r.streaming_content), b'%PDF-1.4 viejo')
        r = self.client.get(reverse('proyectos:revision_compresion', args=[self.solicitud.pk]))
        self.assertContains(r, 'Versiones del informe')
        self.assertContains(r, f'{codigo_viejo} → {codigo_viejo}-R1')

    def test_segunda_reemision_es_r2(self, _):
        informe = self.emitir()
        codigo = informe.codigo_informe
        for n in (1, 2):
            self.pedir(informe, error_de='laboratorio')
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(reverse('proyectos:emitir_informe', args=[self.solicitud.pk]))
            informe.refresh_from_db()
            informe.archivo_pdf.save(f"{informe.codigo_informe}.pdf", ContentFile(b'%PDF'), save=False)
            informe.pdf_estado = InformeFinal.PDF_LISTO
            informe.save()
        self.assertEqual(informe.codigo_informe, f'{codigo}-R2')
        self.assertEqual(list(informe.reemisiones.values_list('cargo', flat=True)), [Decimal('0'), Decimal('0')])

    def test_reglas(self, _):
        informe = self.emitir()
        r = self.pedir(informe, motivo='corto')
        self.assertContains(r, 'al menos 10 caracteres')
        r = self.pedir(informe, error_de='nadie')
        self.assertContains(r, 'del cliente o del laboratorio')
        self.assertFalse(ReemisionInforme.objects.exists())
        self.pedir(informe)
        r = self.pedir(informe)
        self.assertContains(r, 'Ya hay una corrección en curso')
        self.assertEqual(ReemisionInforme.objects.count(), 1)

    def test_quien_ejecuto_un_ensayo_no_reemite(self, _):
        informe = self.emitir()
        rol = rol_con_permisos('Supervisor que ensaya', 'informes.aprobar')
        self.tecnico.rol = rol
        self.tecnico.save()
        self.client.force_login(self.user_tec)
        r = self.pedir(informe)
        self.assertContains(r, 'ensayos que ejecutaste tú')
        self.assertFalse(ReemisionInforme.objects.exists())

    def test_sin_permiso_403(self, _):
        informe = self.emitir()
        self.client.force_login(self.user_tec)
        r = self.client.post(reverse('proyectos:reemitir_informe', args=[informe.pk]),
                             {'motivo': 'x' * 20, 'error_de': 'cliente'})
        self.assertEqual(r.status_code, 403)

    def test_cancelar_deja_todo_como_estaba(self, _):
        informe = self.emitir()
        codigo = informe.codigo_informe
        self.pedir(informe)
        reemision = ReemisionInforme.objects.get()
        r = self.client.post(reverse('proyectos:cancelar_reemision', args=[reemision.pk]), follow=True)
        self.assertContains(r, 'sigue vigente')
        reemision.refresh_from_db()
        informe.refresh_from_db()
        self.assertEqual(reemision.estado, ReemisionInforme.ESTADO_CANCELADA)
        self.assertEqual(informe.codigo_informe, codigo)
        self.assertTrue(BorradorInforme.objects.get(solicitud=self.solicitud).emitido)
