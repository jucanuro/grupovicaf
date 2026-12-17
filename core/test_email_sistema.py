"""Los correos automáticos del sistema salen por el SMTP del módulo de correo cuando no hay EMAIL_HOST propio."""
import importlib
import os
from unittest import mock

from django.test import SimpleTestCase


def _cargar_settings(**env):
    """Recarga grupovicaf.settings.base con un entorno controlado y devuelve el módulo."""
    base = {'SECRET_KEY': 'x', 'SITE_ROLE': 'lab'}
    with mock.patch.dict(os.environ, {**base, **env}, clear=True):
        from grupovicaf.settings import base as modulo
        return importlib.reload(modulo)


class EmailSistemaTests(SimpleTestCase):
    def tearDown(self):
        from grupovicaf.settings import base
        importlib.reload(base)

    def test_sin_email_host_usa_el_smtp_del_correo(self):
        m = _cargar_settings(CORREO_ENVIO='smtp', CORREO_SMTP_HOST='email-smtp.us-east-1.amazonaws.com',
                             CORREO_SMTP_PUERTO='587', CORREO_SMTP_USUARIO='AKIA', CORREO_SMTP_CLAVE='clave')
        self.assertEqual(m.EMAIL_HOST, 'email-smtp.us-east-1.amazonaws.com')
        self.assertEqual((m.EMAIL_PORT, m.EMAIL_HOST_USER, m.EMAIL_HOST_PASSWORD), (587, 'AKIA', 'clave'))
        self.assertTrue(m.EMAIL_BACKEND.endswith('smtp.EmailBackend'))

    def test_un_email_host_explicito_manda(self):
        m = _cargar_settings(EMAIL_HOST='smtp.otro.com', CORREO_ENVIO='smtp', CORREO_SMTP_HOST='ses.example')
        self.assertEqual(m.EMAIL_HOST, 'smtp.otro.com')

    def test_sin_nada_sigue_en_consola(self):
        m = _cargar_settings()
        self.assertTrue(m.EMAIL_BACKEND.endswith('console.EmailBackend'))
