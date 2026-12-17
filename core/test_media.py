"""Media protegida: solo con sesión, salvo correo/firmas/; sin salirse de MEDIA_ROOT; con X-Accel-Redirect en producción."""
import os
import shutil
import tempfile

from django.contrib.auth.models import User
from django.test import TestCase, override_settings


class MediaProtegidaTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)
        for ruta, datos in (('vouchers/pago.pdf', b'%PDF-1.4 pago'), ('correo/firmas/logo.png', b'\x89PNG logo'),
                            ('clientes/logos/a.png', b'\x89PNG a'), ('vouchers/nota.txt', b'hola')):
            destino = os.path.join(self.media, ruta)
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            with open(destino, 'wb') as f:
                f.write(datos)
        self.user = User.objects.create_user('tec', 'tec@grupovicaf.com', 'Clave-tec-2026')
        # Fuera de este secreto, el archivo secreto del directorio padre no debe poder leerse con ../
        with open(os.path.join(os.path.dirname(self.media), 'secreto.txt'), 'w') as f:
            f.write('no')

    def _con(self, **extra):
        return override_settings(MEDIA_ROOT=self.media, ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab', **extra)

    def test_sin_sesion_es_404_salvo_las_firmas_de_correo(self):
        with self._con(MEDIA_ACCEL_PREFIX=''):
            self.assertEqual(self.client.get('/media/vouchers/pago.pdf').status_code, 404)
            self.assertEqual(self.client.get('/media/clientes/logos/a.png').status_code, 404)
            self.assertEqual(self.client.get('/media/correo/firmas/logo.png').status_code, 200)

    def test_con_sesion_entrega_el_archivo(self):
        self.client.force_login(self.user)
        with self._con(MEDIA_ACCEL_PREFIX=''):
            r = self.client.get('/media/vouchers/pago.pdf')
            self.assertEqual(r.status_code, 200)
            self.assertEqual(b''.join(r.streaming_content), b'%PDF-1.4 pago')
            self.assertEqual(r['X-Content-Type-Options'], 'nosniff')
            self.assertTrue(r['Content-Disposition'].startswith('inline'))
            # lo que no es imagen ni PDF se descarga
            self.assertTrue(self.client.get('/media/vouchers/nota.txt')['Content-Disposition'].startswith('attachment'))

    def test_no_sale_de_media_root(self):
        self.client.force_login(self.user)
        with self._con(MEDIA_ACCEL_PREFIX=''):
            for ruta in ('../secreto.txt', '..%2fsecreto.txt', 'vouchers/../../secreto.txt', '%2e%2e/secreto.txt'):
                self.assertEqual(self.client.get('/media/' + ruta).status_code, 404, ruta)

    def test_en_produccion_delega_en_nginx(self):
        self.client.force_login(self.user)
        with self._con(MEDIA_ACCEL_PREFIX='/_protegido/'):
            r = self.client.get('/media/vouchers/pago.pdf')
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r['X-Accel-Redirect'], '/_protegido/vouchers/pago.pdf')
            self.assertEqual(r.content, b'')
