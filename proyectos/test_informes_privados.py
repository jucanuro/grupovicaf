"""Los PDF de informes van a una carpeta privada y se siguen leyendo mientras estén en MEDIA_ROOT."""
import os
import shutil
import tempfile
from io import StringIO

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.test import TestCase, override_settings

from proyectos.models import AlmacenInformes


class AlmacenInformesTests(TestCase):
    def setUp(self):
        self.publica = tempfile.mkdtemp()
        self.privada = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.publica, True)
        self.addCleanup(shutil.rmtree, self.privada, True)

    def _almacen(self):
        return override_settings(MEDIA_ROOT=self.publica, INFORMES_PRIVADO_DIR=self.privada)

    def test_guarda_en_la_carpeta_privada_y_no_en_media(self):
        with self._almacen():
            nombre = AlmacenInformes().save('informes_finales/pdfs/2026/12/a.pdf', ContentFile(b'%PDF-1.4 a'))
            self.assertTrue(os.path.isfile(os.path.join(self.privada, nombre)))
            self.assertFalse(os.path.exists(os.path.join(self.publica, nombre)))

    def test_lee_un_informe_antiguo_que_sigue_en_media(self):
        ruta = os.path.join(self.publica, 'informes_finales/pdfs/2026/11/viejo.pdf')
        os.makedirs(os.path.dirname(ruta))
        with open(ruta, 'wb') as f:
            f.write(b'%PDF-1.4 viejo')
        with self._almacen():
            almacen = AlmacenInformes()
            self.assertTrue(almacen.exists('informes_finales/pdfs/2026/11/viejo.pdf'))
            with almacen.open('informes_finales/pdfs/2026/11/viejo.pdf') as f:
                self.assertEqual(f.read(), b'%PDF-1.4 viejo')
            self.assertEqual(almacen.size('informes_finales/pdfs/2026/11/viejo.pdf'), len(b'%PDF-1.4 viejo'))
            self.assertFalse(almacen.exists('informes_finales/pdfs/2026/11/no-existe.pdf'))


class MoverInformesTests(TestCase):
    def test_copia_verifica_y_no_borra_el_original(self):
        publica, privada = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, publica, True)
        self.addCleanup(shutil.rmtree, privada, True)
        origen = os.path.join(publica, 'informes_finales/pdfs/2026/11/x.pdf')
        os.makedirs(os.path.dirname(origen))
        with open(origen, 'wb') as f:
            f.write(b'%PDF-1.4 contenido')
        from unittest import mock
        fila = mock.Mock(archivo_pdf=mock.Mock(name_='x'), codigo_informe='INF-1')
        fila.archivo_pdf.name = 'informes_finales/pdfs/2026/11/x.pdf'
        with override_settings(MEDIA_ROOT=publica, INFORMES_PRIVADO_DIR=privada), \
                mock.patch('proyectos.management.commands.mover_informes_privados.InformeFinal') as modelo:
            modelo.objects.exclude.return_value.only.return_value = [fila]
            salida = StringIO()
            call_command('mover_informes_privados', stdout=salida)              # simulación
            self.assertFalse(os.path.exists(os.path.join(privada, fila.archivo_pdf.name)))
            call_command('mover_informes_privados', '--aplicar', stdout=salida)  # copia
            self.assertEqual(open(os.path.join(privada, fila.archivo_pdf.name), 'rb').read(), b'%PDF-1.4 contenido')
            self.assertTrue(os.path.isfile(origen))                              # el original sigue ahí
            call_command('mover_informes_privados', '--aplicar', stdout=salida)  # repetir no rompe nada
            self.assertIn('ya en la carpeta privada: 1', salida.getvalue())
