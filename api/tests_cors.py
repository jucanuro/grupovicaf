"""CORS de desarrollo para la app Flutter en el navegador (api/cors_dev.py)."""
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from .cors_dev import CorsApiDevMiddleware

ORIGEN = 'http://localhost:5000'


def _vista(request):
    return HttpResponse('{}', status=401, content_type='application/json')


class CorsApiDevTests(SimpleTestCase):
    def setUp(self):
        self.rf = RequestFactory()
        self.mw = CorsApiDevMiddleware(_vista)

    @override_settings(DEBUG=True)
    def test_preflight_responde_sin_pasar_por_la_vista(self):
        r = self.mw(self.rf.options('/api/v1/auth/me/', HTTP_ORIGIN=ORIGEN,
                                    HTTP_ACCESS_CONTROL_REQUEST_METHOD='GET'))
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r['Access-Control-Allow-Origin'], ORIGEN)
        self.assertIn('Authorization', r['Access-Control-Allow-Headers'])
        self.assertNotIn('Access-Control-Allow-Credentials', r)

    @override_settings(DEBUG=True)
    def test_respuesta_normal_lleva_origen_y_retry_after_visible(self):
        r = self.mw(self.rf.get('/api/v1/auth/me/', HTTP_ORIGIN='http://127.0.0.1:8080'))
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r['Access-Control-Allow-Origin'], 'http://127.0.0.1:8080')
        self.assertIn('Retry-After', r['Access-Control-Expose-Headers'])

    @override_settings(DEBUG=True)
    def test_otro_origen_o_ruta_fuera_de_la_api_no_se_permite(self):
        r = self.mw(self.rf.get('/api/v1/auth/me/', HTTP_ORIGIN='https://malo.example'))
        self.assertNotIn('Access-Control-Allow-Origin', r)
        r = self.mw(self.rf.get('/proyectos/', HTTP_ORIGIN=ORIGEN))
        self.assertNotIn('Access-Control-Allow-Origin', r)

    @override_settings(DEBUG=False)
    def test_sin_debug_no_hace_nada(self):
        r = self.mw(self.rf.options('/api/v1/auth/me/', HTTP_ORIGIN=ORIGEN,
                                    HTTP_ACCESS_CONTROL_REQUEST_METHOD='GET'))
        self.assertEqual(r.status_code, 401)
        self.assertNotIn('Access-Control-Allow-Origin', r)
