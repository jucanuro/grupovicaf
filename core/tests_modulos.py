"""HU-LIMS-59: inicio por módulos según permisos."""
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from correo.models import AccesoCuenta, CuentaCorreo
from trabajadores.models import PermisoModulo
from trabajadores.testing import crear_trabajador, rol_con_permisos

from .modulos import CATALOGO, modulos_de


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab', CORREO_OMITIR_ENTRADA=True)
class InicioModulosTests(TestCase):
    def claves(self, user):
        return [m.clave for m in modulos_de(user)]

    def usuario(self, nombre, *permisos):
        user, _ = crear_trabajador(nombre, rol_con_permisos(f'Rol {nombre}', *permisos))
        return user

    def test_migracion_crea_permisos_nuevos(self):
        for codigo in ('contabilidad.ver', 'documentos.ver'):
            self.assertTrue(PermisoModulo.objects.filter(codigo=codigo).exists(), codigo)

    def test_superusuario_ve_todos(self):
        admin = User.objects.create_superuser('root', password='x')
        self.assertEqual(self.claves(admin), [m.clave for m in CATALOGO])

    def test_cada_modulo_pide_su_permiso(self):
        casos = {
            'contabilidad.ver': 'contabilidad', 'documentos.ver': 'documentos', 'clientes.ver': 'clientes',
            'trabajadores.ver': 'personal', 'roles.permisos': 'personal', 'calendario.ver': 'agenda',
            'reportes.ver': 'analisis', 'correo.ver': 'correo', 'ensayos.ver': 'laboratorio',
        }
        for permiso, clave in casos.items():
            user = self.usuario('u_' + permiso.replace('.', '_'), permiso)
            self.assertEqual(self.claves(user), [clave], permiso)

    def test_contable_no_entra_al_laboratorio(self):
        user = self.usuario('carmen', 'contabilidad.ver', 'documentos.ver')
        self.assertNotIn('laboratorio', self.claves(user))

    def test_sin_perfil_o_sin_permisos_no_ve_nada(self):
        self.assertEqual(self.claves(User.objects.create_user('sinperfil', password='x')), [])
        self.assertEqual(self.claves(self.usuario('vacio')), [])

    def test_un_solo_modulo_entra_directo(self):
        user = self.usuario('contable', 'contabilidad.ver')
        self.client.force_login(user)
        r = self.client.get(reverse('inicio'))
        self.assertRedirects(r, reverse('modulo_pendiente', args=['contabilidad']), fetch_redirect_response=False)

    def test_dos_modulos_ven_solo_sus_tarjetas(self):
        user = self.usuario('tec', 'ensayos.ver', 'calendario.ver')
        self.client.force_login(user)
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertIn('data-tarjeta="laboratorio"', html)
        self.assertIn('data-tarjeta="agenda"', html)
        for clave in ('correos', 'contabilidad', 'documentos', 'clientes', 'personal', 'analisis'):
            self.assertNotIn(f'data-tarjeta="{clave}"', html)
        self.assertIn('Ves 2 de 8 módulos', html)

    def test_sin_modulos_muestra_aviso(self):
        self.client.force_login(self.usuario('nada'))
        self.assertContains(self.client.get(reverse('inicio')), 'no tiene módulos asignados')

    def test_correo_unico_sin_cuentas_no_redirige(self):
        user = self.usuario('solo_correo', 'correo.ver')
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse('inicio')), 'Correo no disponible')

    def test_correo_unico_con_cuenta_entra_directo(self):
        user = self.usuario('solo_correo2', 'correo.ver')
        cuenta = CuentaCorreo.objects.create(direccion='a@grupovicaf.com', nombre='A', slug='a')
        AccesoCuenta.objects.create(usuario=user, cuenta=cuenta, rol=AccesoCuenta.LECTURA)
        self.client.force_login(user)
        self.assertRedirects(self.client.get(reverse('inicio')), reverse('correo:abrir'), fetch_redirect_response=False)

    def test_pagina_en_construccion_exige_permiso(self):
        self.client.force_login(self.usuario('sin_conta', 'ensayos.ver'))
        self.assertEqual(self.client.get(reverse('modulo_pendiente', args=['contabilidad'])).status_code, 403)
        self.assertEqual(self.client.get(reverse('modulo_pendiente', args=['inexistente'])).status_code, 404)
        self.client.force_login(self.usuario('con_conta', 'contabilidad.ver'))
        self.assertContains(self.client.get(reverse('modulo_pendiente', args=['contabilidad'])), 'en construcción')
