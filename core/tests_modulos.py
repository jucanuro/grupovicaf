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
            'capacitaciones.ver': 'capacitaciones', 'capacitaciones.administrar': 'capacitaciones',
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

    def test_dos_modulos_ven_solo_sus_tarjetas_sin_agenda_ni_analisis(self):
        user = self.usuario('tec', 'ensayos.ver', 'calendario.ver')
        self.client.force_login(user)
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertIn('data-tarjeta="laboratorio"', html)
        for clave in ('agenda', 'correos', 'contabilidad', 'documentos', 'clientes', 'personal', 'analisis'):
            self.assertNotIn(f'data-tarjeta="{clave}"', html)
        self.assertIn('Ves 2 de 9 módulos', html)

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


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class MenuPorModuloTests(TestCase):
    """Clientes y Personal son sistemas propios: su menú no mezcla el del laboratorio."""

    def setUp(self):
        self.admin = User.objects.create_superuser('root', password='x')
        self.client.force_login(self.admin)

    def test_clientes_tiene_su_propio_menu(self):
        html = self.client.get(reverse('clientes:lista_clientes')).content.decode()
        self.assertIn('menu-lateral__nombre">Clientes<', html)
        self.assertNotIn(reverse('servicios:lista_cotizaciones') + '"', html.split('id="mobile-menu"')[0])
        self.assertNotIn(reverse('trabajadores:lista_trabajadores') + '"', html.split('id="mobile-menu"')[0])

    def test_personal_tiene_su_propio_menu(self):
        html = self.client.get(reverse('trabajadores:lista_trabajadores')).content.decode()
        self.assertIn('menu-lateral__nombre">Personal<', html)
        menu = html.split('id="mobile-menu"')[0]
        self.assertIn(reverse('trabajadores:lista_roles'), menu)
        self.assertNotIn(reverse('clientes:lista_clientes') + '"', menu)

    def test_el_laboratorio_ya_no_lista_clientes_ni_personal(self):
        html = self.client.get(reverse('dashboard')).content.decode()
        menu = html.split('id="mobile-menu"')[0]
        self.assertIn('menu-lateral__nombre">Laboratorio<', html)
        self.assertNotIn(reverse('clientes:lista_clientes') + '"', menu)
        self.assertNotIn(reverse('trabajadores:lista_trabajadores') + '"', menu)
        self.assertIn(reverse('servicios:lista_cotizaciones'), menu)


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class DireccionesPersonalTests(TestCase):
    def test_personal_vive_en_su_prefijo(self):
        self.assertEqual(reverse('trabajadores:lista_trabajadores'), '/personal/')
        self.assertEqual(reverse('trabajadores:lista_roles'), '/personal/roles/')

    def test_direcciones_viejas_redirigen_con_301(self):
        r = self.client.get('/trabajadores/roles/?q=a')
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r['Location'], '/personal/roles/?q=a')
        self.assertEqual(self.client.get('/trabajadores/').status_code, 301)


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab', CORREO_OMITIR_ENTRADA=False)
class TarjetaCapacitacionesTests(TestCase):
    """Tarjeta «Capacitaciones» en el inicio: la ve quien está en su personal, aunque su rol no tenga permisos."""

    def test_personal_de_capacitaciones_ve_la_tarjeta(self):
        from capacitaciones import operaciones as op
        user, trabajador = crear_trabajador('tecnica', rol_con_permisos('Rol tec', 'ensayos.ver'))
        self.assertNotIn('capacitaciones', [m.clave for m in modulos_de(user)])
        op.alta_persona(nombre='Técnica', correo='tecnica@grupovicaf.com', trabajador=trabajador)
        self.assertIn('capacitaciones', [m.clave for m in modulos_de(user)])
        self.client.force_login(user)
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertIn('data-tarjeta="capacitaciones"', html)
        self.assertIn(reverse('capacitaciones:abrir'), html)
        self.assertIn('en el plan', html)
        self.assertIn('title="Capacitaciones"', html)  # también en la barra superior del inicio

    def test_icono_en_la_barra_del_correo(self):
        from django.test import RequestFactory

        from capacitaciones import operaciones as op
        from correo.templatetags.correo_tags import url_capacitaciones_lab
        user, trabajador = crear_trabajador('lectora', rol_con_permisos('Rol lec', 'correo.ver'))
        req = RequestFactory().get('/', HTTP_HOST='email.localhost')
        req.user = user
        self.assertEqual(url_capacitaciones_lab({'request': req}), '')
        op.alta_persona(nombre='Lectora', correo='lectora@grupovicaf.com', trabajador=trabajador)
        self.assertIn('/capacitaciones/abrir/', url_capacitaciones_lab({'request': req}))


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class MenuMovilCapacitacionesTests(TestCase):
    """El menú lateral del celular también trae el acceso a Capacitaciones (como el icono de escritorio)."""

    def test_menu_movil_con_y_sin_perfil(self):
        from capacitaciones import operaciones as op
        user, trabajador = crear_trabajador('tec_movil', rol_con_permisos('Rol movil', 'ensayos.ver'))
        self.client.force_login(user)
        html = self.client.get(reverse('proyectos:lista_solicitudes')).content.decode()
        self.assertNotIn('data-acceso-capacitaciones', html)
        op.alta_persona(nombre='Técnico', correo='tec.movil@grupovicaf.com', trabajador=trabajador)
        html = self.client.get(reverse('proyectos:lista_solicitudes')).content.decode()
        self.assertIn('data-acceso-capacitaciones', html)
        self.assertIn(reverse('capacitaciones:abrir'), html)
