"""Pruebas del dashboard en la app (api/dashboard.py, HU-APP-10 a 14): mismas cifras que la web."""
import json
from datetime import date, timedelta
from unittest import mock

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from core.dashboard import construir_dashboard, resolver_periodo
from core.test_dashboard import HOY, DatosDashboardMixin
from trabajadores.models import TrabajadorProfile

URL = 'api:lims_dashboard'


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
@mock.patch('api.dashboard.timezone.localdate', return_value=HOY)
class DashboardApiTests(DatosDashboardMixin, TestCase):
    def setUp(self):
        self.api = APIClient()

    def pedir(self, user=None, **params):
        if user is not None:
            self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return self.api.get(reverse(URL), params)

    def test_sin_token_401_y_clave_temporal_403(self, _):
        self.assertEqual(self.pedir().status_code, 401)
        TrabajadorProfile.objects.filter(user=self.user_jefe).update(debe_cambiar_clave=True)
        self.assertEqual(self.pedir(self.user_jefe).status_code, 403)

    def test_mismas_cifras_que_la_web(self, _):
        for estado in ('Pendiente', 'Enviada', 'Aceptada', 'Aceptada', 'Rechazada'):
            self._cot(estado, date(2026, 10, 15))
        self._solicitud('SOL-1', estado='proceso', fecha=date(2026, 10, 20), entrega=HOY - timedelta(days=3))
        self._proyecto('P-1', 'EN_CURSO', fecha=date(2026, 10, 2))
        r = self.pedir(self.user_jefe)
        self.assertEqual(r.status_code, 200)
        d = r.json()
        web = construir_dashboard(resolver_periodo({}, HOY), self.user_jefe, HOY)
        self.assertEqual(d['periodo']['clave'], '6m')
        self.assertEqual(d['periodo']['desde'], '2026-06-01')
        self.assertEqual(d['comercial']['emitidas'], web['comercial']['emitidas'])
        self.assertEqual(d['comercial']['tasa_aceptacion'], web['comercial']['tasa_aceptacion'])
        self.assertEqual(d['comercial']['por_mes'][-2]['aceptadas'], 2)
        self.assertEqual(len(d['comercial']['por_mes']), 6)
        self.assertEqual(d['laboratorio']['solicitudes_total'], web['laboratorio']['solicitudes_total'])
        self.assertEqual(d['laboratorio']['vencidas'], [{'codigo': 'SOL-1', 'dias_atraso': 3}])
        self.assertEqual(len(d['laboratorio']['ensayos_semana']), 12)
        self.assertEqual(d['proyectos']['total'], 1)
        self.assertEqual(d['clientes']['total'], web['clientes']['total'])
        self.assertEqual(len(d['clientes']['nuevos_por_mes']), 12)

    def test_periodo_rango_invertido_y_tasa_nula(self, _):
        d = self.pedir(self.user_jefe, periodo='rango', desde='2026-10-31', hasta='2026-10-01').json()
        self.assertEqual((d['periodo']['desde'], d['periodo']['hasta']), ('2026-10-01', '2026-10-31'))
        self.assertIsNone(d['comercial']['tasa_aceptacion'])
        self.assertEqual(self.pedir(self.user_jefe, periodo='raro').json()['periodo']['clave'], '6m')

    def test_tecnico_solo_ve_sus_vencidas(self, _):
        vieja = HOY - timedelta(days=2)
        self._solicitud('SOL-SUYA', estado='pendiente', entrega=vieja, tecnico=self.perfil_tecnico)
        self._solicitud('SOL-OTRA', estado='pendiente', entrega=vieja)
        lab = self.pedir(self.user_tecnico).json()['laboratorio']
        self.assertEqual((lab['vencidas_total'], [v['codigo'] for v in lab['vencidas']]), (1, ['SOL-SUYA']))
        self.assertEqual(self.pedir(self.user_jefe).json()['laboratorio']['vencidas_total'], 2)

    def test_lista_blanca_sin_datos_del_cliente(self, _):
        self._cot('Aceptada', date(2026, 10, 15))
        texto = json.dumps(self.pedir(self.user_jefe).json()).lower()
        for prohibido in ('ruc', 'razon_social', 'monto', 'codigo_confidencial', 'cliente dashboard', '20100000001',
                          'puntos'):
            self.assertNotIn(prohibido, texto)

    def test_consultas_fijas(self, _):
        self.pedir(self.user_jefe)  # calienta el usuario y el token
        with CaptureQueriesContext(connection) as pocas:
            self.pedir(self.user_jefe)
        for i in range(4):
            self._cot('Aceptada', date(2026, 9, 10))
            self._solicitud(f'SOL-Q{i}', fecha=date(2026, 9, 12), entrega=HOY - timedelta(days=1))
            self._proyecto(f'P-Q{i}', 'PENDIENTE', fecha=date(2026, 9, 1))
        with CaptureQueriesContext(connection) as muchas:
            self.pedir(self.user_jefe)
        self.assertEqual(len(pocas), len(muchas))
