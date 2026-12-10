"""Pruebas del panel de proyectos en la app (api/panel.py, HU-APP-20 a 22): mismas cifras que la web."""
import json

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from clientes.models import Cliente
from proyectos.avance import calcular_avance, pestana_del_proyecto
from proyectos.models import MuestraDetalle, Proyecto, RecepcionMuestra, TipoMuestra
from servicios.models import Cotizacion
from trabajadores.testing import crear_trabajador, rol_con_permisos


def _cot(numero, cliente, estado='Aceptada'):
    return Cotizacion.objects.create(numero_oferta=numero, cliente=cliente, estado=estado, asunto_servicio='x',
                                     persona_contacto='X', correo_contacto='x@x.invalid', telefono_contacto='1')


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class PanelApi(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cliente = Cliente.objects.create(ruc='20666666666', razon_social='Constructora Andes SAC',
                                             codigo_confidencial='CONF-99')
        cls.cot = _cot('VCF-OTE-2026-552', cls.cliente)
        cls.proyecto = Proyecto.objects.create(nombre_proyecto='Baños del Inca', codigo_proyecto='P-VCF-OTE-2026-552',
                                               cliente=cls.cliente, cotizacion=cls.cot, numero_muestras=4,
                                               monto_cotizacion=1234, codigo_voucher='VOUCHER-SECRETO')
        cls.sin_cot = Proyecto.objects.create(nombre_proyecto='Huérfano', codigo_proyecto='P-HUE', cliente=cls.cliente)
        cls.cerrado = Proyecto.objects.create(nombre_proyecto='Cerrado', codigo_proyecto='P-CER', cliente=cls.cliente,
                                              cotizacion=_cot('VCF-OTE-2026-100', cls.cliente), estado='FINALIZADO')
        cls.jefe, _ = crear_trabajador('jefe', rol_con_permisos('Jefe', 'proyectos.ver', 'muestras.crear', 'muestras.ver',
                                                                     'muestras.exceder'))
        cls.recibe, _ = crear_trabajador('recibe', rol_con_permisos('Recibe', 'proyectos.ver', 'muestras.crear', 'muestras.ver'))
        tipo = TipoMuestra.objects.create(nombre='Suelo', sigla='SU')
        r = RecepcionMuestra.objects.create(cotizacion=cls.cot, procedencia='X', responsable_cliente='J', telefono='1',
                                            responsable_recepcion=cls.jefe)
        MuestraDetalle.objects.create(recepcion=r, tipo_muestra=tipo, descripcion='a', masa_aprox=1, cantidad=1)
        cls.solo, _ = crear_trabajador('solo', rol_con_permisos('Solo', 'proyectos.ver'))
        cls.sin, _ = crear_trabajador('sin', rol_con_permisos('Sin', 'correo.ver'))

    def setUp(self):
        self.api = APIClient()

    def como(self, u):
        self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(u).access_token}')
        return self.api

    def lista(self, u, **q):
        return self.como(u).get(reverse('api:lims_panel_proyectos'), {'periodo': 'todas', **q})

    def test_sin_permiso_403_y_sin_sesion_401(self):
        self.assertEqual(self.como(self.sin).get(reverse('api:lims_panel_proyectos')).status_code, 403)
        self.assertEqual(self.como(self.sin).get(reverse('api:lims_panel_proyecto', args=[self.proyecto.pk])).status_code, 403)
        self.assertEqual(APIClient().get(reverse('api:lims_panel_proyectos')).status_code, 401)

    def test_misma_cuenta_que_la_web(self):
        """Etapas, %, acción y pestaña salen de proyectos/avance.py, como el panel de escritorio."""
        d = self.lista(self.jefe).json()
        ids = [p['id'] for p in d['resultados']]
        self.assertIn(self.proyecto.pk, ids)
        self.assertNotIn(self.cerrado.pk, ids)  # FINALIZADO no entra
        esperado = calcular_avance([self.proyecto], self.jefe)[0]
        fila = next(p for p in d['resultados'] if p['id'] == self.proyecto.pk)
        self.assertEqual(fila['avance']['porcentaje'], esperado.avance['porcentaje'])
        self.assertEqual({e['clave']: e['cantidad'] for e in fila['avance']['etapas']},
                         {'por_ingresar': 3, 'recibida': 1, 'en_ensayo': 0, 'informe': 0})
        self.assertEqual(fila['avance']['accion']['tipo'], 'registrar')
        self.assertTrue(fila['avance']['accion']['en_app'])
        self.assertEqual(fila['pestana'], pestana_del_proyecto(esperado))
        self.assertEqual(fila['cotizacion']['numero'], 'VCF-OTE-2026-552')
        self.assertEqual(fila['cotizacion']['estado'], 'Aceptada')

    def test_proyecto_sin_cotizacion_se_avisa(self):
        d = self.lista(self.jefe).json()
        fila = next(p for p in d['resultados'] if p['id'] == self.sin_cot.pk)
        self.assertIsNone(fila['cotizacion'])
        self.assertTrue(fila['avance']['sin_cotizacion'])
        self.assertEqual(fila['avance']['etapas'], [])

    def test_permiso_de_la_accion(self):
        fila = next(p for p in self.lista(self.solo).json()['resultados'] if p['id'] == self.proyecto.pk)
        self.assertFalse(fila['avance']['accion']['permitido'])  # ve el panel pero no puede registrar muestras
        self.assertFalse(all(e['permitido'] for e in fila['avance']['etapas']))

    def test_pestanas_y_busqueda(self):
        d = self.lista(self.jefe).json()
        self.assertEqual([t['clave'] for t in d['pestanas']], ['todos', 'muestras', 'ensayo', 'informes', 'completos'])
        self.assertEqual(d['pestanas'][0]['cantidad'], 2)
        solo_muestras = self.lista(self.jefe, tab='ensayo').json()
        self.assertEqual(solo_muestras['total'], 0)
        self.assertEqual(self.lista(self.jefe, q='huérfano').json()['total'], 1)
        self.assertEqual(self.lista(self.jefe, q='VCF-OTE-2026-552').json()['total'], 1)
        self.assertEqual(self.lista(self.jefe, q='Constructora Andes').json()['total'], 2)

    def test_hoy_por_defecto_como_escritorio(self):
        d = self.como(self.jefe).get(reverse('api:lims_panel_proyectos')).json()
        self.assertEqual(d['periodo']['clave'], 'hoy')  # los proyectos recién creados tienen movimiento hoy
        self.assertEqual([o['clave'] for o in d['periodo']['opciones']], ['hoy', 'todas', 'rango'])
        d = self.como(self.jefe).get(reverse('api:lims_panel_proyectos'), {'periodo': 'rango', 'desde': '2020-01-01',
                                                                           'hasta': '2020-01-02'}).json()
        self.assertEqual(d['total'], 0)

    def test_detalle_y_lista_blanca(self):
        r = self.como(self.jefe).get(reverse('api:lims_panel_proyecto', args=[self.proyecto.pk]))
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(d['cotizacion']['numero'], 'VCF-OTE-2026-552')
        self.assertTrue(d['puede_registrar_muestras'])
        crudo = json.dumps(d) + json.dumps(self.lista(self.jefe).json())
        for prohibido in ('20666666666', 'CONF-99', 'VOUCHER-SECRETO', '1234', 'monto', 'voucher'):
            self.assertNotIn(prohibido, crudo)
        self.assertEqual(self.como(self.jefe).get(reverse('api:lims_panel_proyecto', args=[99999])).status_code, 404)

    def test_corregir_muestras_previstas(self):
        url = reverse('api:lims_panel_proyecto', args=[self.proyecto.pk])
        r = self.como(self.jefe).patch(url, {'muestras_previstas': 5}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['muestras_previstas'], 5)
        self.proyecto.refresh_from_db()
        self.assertEqual(self.proyecto.numero_muestras, 5)
        self.assertEqual(self.como(self.jefe).patch(url, {'muestras_previstas': -1}, format='json').status_code, 400)
        # Quien solo recibe no puede subir el número por su cuenta: hace falta «Autorizar muestras adicionales».
        self.assertEqual(self.como(self.recibe).patch(url, {'muestras_previstas': 50}, format='json').status_code, 403)
        self.assertFalse(self.como(self.recibe).get(url).json()['puede_autorizar_muestras'])

    def test_recepciones_del_proyecto(self):
        otro = _cot('VCF-OTE-2026-777', self.cliente)
        Proyecto.objects.create(nombre_proyecto='Otro', codigo_proyecto='P-OTRO', cliente=self.cliente, cotizacion=otro)
        RecepcionMuestra.objects.create(cotizacion=otro, procedencia='Y', responsable_cliente='K', telefono='1',
                                        responsable_recepcion=self.jefe)
        api = self.como(self.jefe)
        todas = api.get(reverse('api:lims_recepciones')).json()['total']
        del_proyecto = api.get(reverse('api:lims_recepciones'), {'proyecto_id': self.proyecto.pk}).json()
        self.assertEqual(todas, 2)
        self.assertEqual(del_proyecto['total'], 1)
        self.assertEqual(del_proyecto['resultados'][0]['cotizacion'], 'VCF-OTE-2026-552')

    def test_consultas_fijas(self):
        for i in range(6):
            c = _cot(f'VCF-OTE-2026-9{i}', self.cliente)
            Proyecto.objects.create(nombre_proyecto=f'P{i}', codigo_proyecto=f'P-9{i}', cliente=self.cliente, cotizacion=c)
        self.lista(self.jefe)  # calienta permisos
        with CaptureQueriesContext(connection) as pocas:
            self.lista(self.jefe)
        for i in range(6, 12):
            c = _cot(f'VCF-OTE-2026-9{i}', self.cliente)
            Proyecto.objects.create(nombre_proyecto=f'P{i}', codigo_proyecto=f'P-9{i}', cliente=self.cliente, cotizacion=c)
        with CaptureQueriesContext(connection) as muchas:
            self.lista(self.jefe)
        self.assertEqual(len(pocas), len(muchas))
