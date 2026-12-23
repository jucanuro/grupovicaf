import importlib

from django.apps import apps
from django.test import TestCase

from .models import PermisoModulo
from .testing import rol_con_permisos

migracion_ver_todos = importlib.import_module('trabajadores.migrations.0007_permiso_ensayos_ver_todos')


class PermisoEnsayosVerTodosMigracionTests(TestCase):
    def test_lo_reciben_los_roles_que_ven_ensayos_salvo_tecnicos(self):
        supervisor = rol_con_permisos('Supervisor de Laboratorio', 'ensayos.ver')
        tecnico = rol_con_permisos('Técnico de Laboratorio', 'ensayos.ver')
        comercial = rol_con_permisos('Comercial', 'cotizaciones.ver')
        PermisoModulo.objects.filter(codigo='ensayos.ver_todos').delete()

        migracion_ver_todos.forwards(apps, None)

        self.assertTrue(supervisor.permisos.filter(codigo='ensayos.ver_todos').exists())
        self.assertFalse(tecnico.permisos.filter(codigo='ensayos.ver_todos').exists())
        self.assertFalse(comercial.permisos.filter(codigo='ensayos.ver_todos').exists())


from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse

from .models import TrabajadorProfile
from .testing import crear_trabajador


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class EliminarTrabajadorTests(TestCase):
    """M3 (informe de errores 2026-12-23): la confirmación de eliminar ya no da 500."""

    def setUp(self):
        self.admin, _ = crear_trabajador('admin.personal', rol_con_permisos(
            'Admin personal', 'trabajadores.ver', 'trabajadores.eliminar'))
        _, self.perfil = crear_trabajador('baja.personal', rol_con_permisos('Otro rol', 'ensayos.ver'),
                                          nombre_completo='Pedro Baja')
        self.client.force_login(self.admin)

    def test_confirma_y_elimina(self):
        url = reverse('trabajadores:eliminar_trabajador', args=[self.perfil.pk])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn('Pedro Baja', r.content.decode())
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertFalse(TrabajadorProfile.objects.filter(pk=self.perfil.pk).exists())
        self.assertFalse(User.objects.filter(username='baja.personal').exists())

    def test_sin_permiso_no_elimina(self):
        sin, _ = crear_trabajador('sin.personal', rol_con_permisos('Sin personal', 'trabajadores.ver'))
        self.client.force_login(sin)
        self.assertEqual(self.client.post(reverse('trabajadores:eliminar_trabajador', args=[self.perfil.pk])).status_code,
                         403)
        self.assertTrue(TrabajadorProfile.objects.filter(pk=self.perfil.pk).exists())
