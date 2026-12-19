"""HU-LIMS-72 (no conformidades y acciones correctivas) y HU-LIMS-73 (quejas)."""
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.notificaciones import avisos_de
from portal_clientes.models import MembresiaCliente
from portal_clientes.tests import PORTAL, crear_cuenta
from proyectos.models import InformeFinal, ResultadoEnsayo
from proyectos.test_compresion import CompresionBase
from trabajadores.models import PermisoModulo
from trabajadores.testing import crear_trabajador, rol_con_permisos

from . import servicios as sv
from .models import AccionNC, NoConformidad, Queja


class CalidadBase(CompresionBase):
    def setUp(self):
        super().setUp()
        self.user_cal, self.calidad = crear_trabajador(
            'calidad', rol_con_permisos('Calidad', 'calidad.ver', 'calidad.gestionar'), 'Rosa Calidad')


class NoConformidadTests(CalidadBase):

    def test_cualquier_trabajador_reporta_y_solo_ve_las_suyas(self):
        self.client.force_login(self.user_tec)
        r = self.client.post(reverse('calidad:nueva_nc') + f'?detalle={self.mia.pk}',
                             {'origen': 'ensayo', 'descripcion': 'Se ensayó con el neopreno vencido', 'detalle': self.mia.pk})
        nc = NoConformidad.objects.get()
        self.assertRedirects(r, reverse('calidad:detalle_nc', args=[nc.pk]))
        self.assertEqual(nc.solicitud, self.mia.solicitud)
        self.assertTrue(nc.codigo.startswith(f'NC-{timezone.localdate().year}-'))
        # Otro técnico no la ve; quien gestiona sí.
        self.client.force_login(self.user_otro)
        self.assertEqual(self.client.get(reverse('calidad:detalle_nc', args=[nc.pk])).status_code, 404)
        self.client.force_login(self.user_cal)
        self.assertContains(self.client.get(reverse('calidad:inicio')), nc.codigo)
        self.assertIn('calidad_pendiente', [a['clave'] for a in avisos_de(self.user_cal)])

    def test_flujo_completo_y_no_eficaz_vuelve_a_analisis(self):
        InformeFinal.objects.create(solicitud=self.mia.solicitud, archivo_pdf='informes/x.pdf',
                                    pdf_estado=InformeFinal.PDF_LISTO, responsable_firma=self.calidad)
        nc = sv.abrir_nc('ensayo', self.tecnico, 'Probeta registrada con la edad equivocada', solicitud=self.mia.solicitud)
        self.client.force_login(self.user_cal)
        url = reverse('calidad:detalle_nc', args=[nc.pk])
        self.client.post(url, {'accion': 'impacto', 'imp-afecta_resultados': 'si', 'imp-avisar_cliente': 'si',
                               'imp-evaluacion_impacto': 'Informe ya enviado'})
        self.client.post(url, {'accion': 'causa', 'cau-analisis_causa': 'Falta de verificación cruzada de la edad'})
        self.client.post(url, {'accion': 'agregar_accion', 'acc-tipo': 'correctiva', 'acc-descripcion': 'Doble control',
                               'acc-responsable': self.tecnico.pk,
                               'acc-fecha_limite': (timezone.localdate() + timedelta(days=7)).isoformat()})
        accion = AccionNC.objects.get()
        nc.refresh_from_db()
        self.assertEqual(nc.estado, NoConformidad.ESTADO_ACCION)
        r = self.client.get(url)
        self.assertContains(r, 'data-ir-reemitir')  # afecta resultados: enlace a reemitir
        # El responsable marca su acción hecha.
        self.client.force_login(self.user_tec)
        self.client.post(url, {'accion': 'accion_hecha', 'accion_id': accion.pk, 'evidencia': 'Lista de control firmada'})
        nc.refresh_from_db()
        self.assertEqual(nc.estado, NoConformidad.ESTADO_VERIFICACION)
        # El técnico no puede verificar.
        with self.assertRaises(sv.ReglaCalidad):
            sv.verificar_y_cerrar(nc, self.user_tec, 'eficaz', '', timezone.localdate())
        self.client.force_login(self.user_cal)
        self.client.post(url, {'accion': 'verificar', 'ver-verificacion_fecha': timezone.localdate().isoformat(),
                               'ver-verificacion_resultado': 'no_eficaz', 'ver-verificacion_detalle': 'Se repitió'})
        nc.refresh_from_db()
        self.assertEqual(nc.estado, NoConformidad.ESTADO_ANALISIS)

    def test_accion_antes_de_la_causa_se_rechaza(self):
        nc = sv.abrir_nc('otro', self.tecnico, 'Algo pasó en el laboratorio hoy')
        sv.evaluar_impacto(nc, self.user_cal, False, False, '')
        with self.assertRaises(sv.ReglaCalidad):
            sv.agregar_accion(nc, self.user_cal, 'correccion', 'x', self.tecnico, timezone.localdate())

    def test_permisos_de_la_migracion(self):
        codigos = set(PermisoModulo.objects.filter(modulo_sistema__codigo='calidad')
                      .values_list('accion__codigo', flat=True))
        self.assertTrue({'ver', 'gestionar'} <= codigos)


class QuejaTests(CalidadBase):

    def setUp(self):
        super().setUp()
        ResultadoEnsayo.objects.create(detalle=self.mia, plantilla=ResultadoEnsayo.plantilla_para(self.mia),
                                       tecnico=self.tecnico, estado=ResultadoEnsayo.ESTADO_APROBADO)
        self.informe = InformeFinal.objects.create(solicitud=self.mia.solicitud, archivo_pdf='informes/x.pdf',
                                                   pdf_estado=InformeFinal.PDF_LISTO, responsable_firma=self.calidad)
        self.cliente = self.mia.solicitud.cotizacion.cliente
        # El técnico que ejecutó el ensayo también gestiona calidad: aun así no puede decidir esta queja.
        self.tecnico.rol.permisos.add(*PermisoModulo.objects.filter(modulo_sistema__codigo='calidad'))

    def test_registro_decision_imparcial_y_respuesta(self):
        self.client.force_login(self.user_cal)
        r = self.client.post(reverse('calidad:nueva_queja') + f'?informe={self.informe.pk}', {
            'cliente': self.cliente.pk, 'canal': 'telefono', 'fecha_recepcion': timezone.localdate().isoformat(),
            'contacto': 'Ana', 'correo_contacto': 'ana@b.pe', 'descripcion': 'El informe tiene la fecha de moldeo mal',
            'informe': self.informe.pk})
        q = Queja.objects.get()
        self.assertRedirects(r, reverse('calidad:detalle_queja', args=[q.pk]))
        self.assertEqual(q.informe, self.informe)
        # Quien ejecutó el ensayo no decide.
        self.assertIn(self.tecnico.pk, sv.ejecutores_de_queja(q))
        self.client.force_login(self.user_tec)
        self.assertContains(self.client.get(reverse('calidad:detalle_queja', args=[q.pk])), 'data-no-imparcial')
        with self.assertRaises(sv.ReglaCalidad):
            sv.decidir_queja(q, self.user_tec, True, 'Procede')
        self.client.force_login(self.user_cal)
        url = reverse('calidad:detalle_queja', args=[q.pk])
        self.client.post(url, {'accion': 'decidir', 'dec-procede': 'si', 'dec-motivo_decision': 'La fecha está mal'})
        q.refresh_from_db()
        self.assertEqual(q.estado, Queja.ESTADO_TRATAMIENTO)
        self.assertEqual(q.no_conformidades.get().origen, 'queja')
        self.client.post(url, {'accion': 'responder', 'res-respuesta': 'Reemitimos el informe corregido.'})
        q.refresh_from_db()
        self.assertEqual(q.estado, Queja.ESTADO_CERRADA)

    def test_quejas_solo_con_permiso(self):
        self.client.force_login(self.user_sup)
        self.assertEqual(self.client.get(reverse('calidad:nueva_queja')).status_code, 403)
        r = self.client.get(reverse('calidad:inicio') + '?vista=quejas')
        self.assertEqual(r.context['vista'], 'nc')


@override_settings(**PORTAL)
class QuejaPortalTests(CalidadBase):

    def setUp(self):
        super().setUp()
        cache.clear()
        self.informe = InformeFinal.objects.create(solicitud=self.mia.solicitud, archivo_pdf='informes/x.pdf',
                                                   pdf_estado=InformeFinal.PDF_LISTO, responsable_firma=self.calidad)
        self.cliente = self.mia.solicitud.cotizacion.cliente
        self.user_portal, cuenta = crear_cuenta('ana@constructora.pe')
        MembresiaCliente.objects.create(cuenta=cuenta, cliente=self.cliente, ruc=self.cliente.ruc).aprobar(por=None)
        self.client.force_login(self.user_portal)

    @patch('calidad.tasks.avisar_queja_recibida.delay')
    def test_cliente_presenta_queja_de_su_informe(self, aviso):
        r = self.client.get(reverse('portal:informes'))
        self.assertContains(r, 'data-presentar-queja')
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse('portal:queja'), {'informe': self.informe.pk,
                                                           'descripcion': 'No coincide la resistencia del informe'})
        self.assertRedirects(r, reverse('portal:informes'), fetch_redirect_response=False)
        q = Queja.objects.get()
        self.assertEqual((q.canal, q.cliente, q.informe, q.correo_contacto),
                         ('portal', self.cliente, self.informe, 'ana@constructora.pe'))
        aviso.assert_called_once_with(q.pk)

    def test_informe_ajeno_da_404(self):
        from clientes.models import Cliente
        otro = Cliente.objects.create(ruc='20100047218', razon_social='Otra SAC', persona_contacto='X',
                                      correo_contacto='x@y.pe')
        sol = self.mia.solicitud
        sol.cotizacion.cliente = otro
        sol.cotizacion.save()
        r = self.client.post(reverse('portal:queja'), {'informe': self.informe.pk, 'descripcion': 'Una queja cualquiera'})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(Queja.objects.exists())
