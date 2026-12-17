"""Medidas de seguridad del sistema: límite de intentos, redirección segura, middleware de producción, IP real."""
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from . import limites


class LoginLimiteTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user('tec', 'tec@grupovicaf.com', 'Clave-tec-2026')

    def _post(self, clave, ip='10.0.0.1', **extra):
        return self.client.post('/', {'username': 'tec', 'password': clave, **extra}, HTTP_X_REAL_IP=ip)

    @override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
    def test_bloquea_tras_cinco_intentos_fallidos(self):
        for _ in range(5):
            self.assertEqual(self._post('mala').status_code, 200)
        r = self._post('Clave-tec-2026')           # aunque la clave sea buena, ya está bloqueado
        self.assertEqual(r.status_code, 429)
        self.assertNotIn('_auth_user_id', self.client.session)

    @override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
    def test_otra_persona_en_otra_ip_no_queda_bloqueada(self):
        for _ in range(5):
            self._post('mala', ip='10.0.0.1')
        User.objects.create_user('otra', 'otra@grupovicaf.com', 'Clave-otra-2026')
        r = self.client.post('/', {'username': 'otra', 'password': 'Clave-otra-2026'}, HTTP_X_REAL_IP='10.0.0.2')
        self.assertEqual(r.status_code, 302)

    @override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
    def test_el_login_correcto_entra_y_next_externo_no_redirige_fuera(self):
        r = self._post('Clave-tec-2026', next='https://sitio-malo.example/robo')
        self.assertEqual(r.status_code, 302)
        self.assertFalse(r['Location'].startswith('https://sitio-malo'))


class IpRealTests(SimpleTestCase):
    def test_usa_la_cabecera_de_nginx_y_no_remote_addr(self):
        pedido = RequestFactory().get('/', HTTP_X_REAL_IP='200.1.2.3', REMOTE_ADDR='')
        self.assertEqual(limites.ip_de(pedido), '200.1.2.3')
        self.assertEqual(limites.ip_de(RequestFactory().get('/', REMOTE_ADDR='127.0.0.1')), '127.0.0.1')


class ProduccionTests(SimpleTestCase):
    def test_produccion_conserva_los_middleware_de_seguridad_de_base(self):
        from grupovicaf.settings import base, prod
        for mw in ('django.middleware.csrf.CsrfViewMiddleware', 'core.middleware.ClaveTemporalMiddleware',
                   'django.middleware.clickjacking.XFrameOptionsMiddleware',
                   'django.contrib.auth.middleware.AuthenticationMiddleware'):
            self.assertIn(mw, base.MIDDLEWARE)
            self.assertIn(mw, prod.MIDDLEWARE, f'prod.py perdió {mw}')
