"""Pruebas de la autenticación de la app móvil (VCF-APP, /api/v1/auth/)."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from trabajadores.models import AccionPermiso, ModuloSistema, PermisoModulo, RolTrabajador, TrabajadorProfile

CLAVE = 'clave-segura-123'


def _permiso(modulo, accion):
    m, _ = ModuloSistema.objects.get_or_create(codigo=modulo, defaults={'nombre': f'M {modulo}'})
    a, _ = AccionPermiso.objects.get_or_create(codigo=accion, defaults={'nombre': f'A {accion}'})
    p, _ = PermisoModulo.objects.get_or_create(modulo_sistema=m, accion=a)
    return p


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class BaseAPITest(TestCase):
    def setUp(self):
        cache.clear()
        self.cliente = APIClient()
        self.rol = RolTrabajador.objects.create(nombre='Técnico API')
        self.rol.permisos.add(_permiso('ensayos', 'registrar'), _permiso('ensayos', 'ver'))
        self.user = User.objects.create_user('tecnico1', 'tecnico1@grupovicaf.com', CLAVE)
        self.perfil = TrabajadorProfile.objects.create(
            user=self.user, rol=self.rol, nombre_completo='Ana Técnica',
            titulo_profesional='Bach.', telefono_contacto='999888777',
            firma_electronica='firmas/secreta.png',
        )

    def login(self, usuario='tecnico1', clave=CLAVE, **extra):
        return self.cliente.post(reverse('api:login'), {'username': usuario, 'password': clave}, format='json', **extra)


class LoginTests(BaseAPITest):
    def test_login_devuelve_tokens_y_usuario(self):
        r = self.login()
        self.assertEqual(r.status_code, 200)
        datos = r.json()
        self.assertTrue(datos['access'] and datos['refresh'])
        self.assertEqual(datos['access_expira_en'], 15 * 60)
        self.assertEqual(datos['usuario']['username'], 'tecnico1')
        self.assertEqual(datos['usuario']['rol']['nombre'], 'Técnico API')
        self.assertEqual(datos['usuario']['permisos'], ['ensayos.registrar', 'ensayos.ver'])

    def test_login_con_correo(self):
        r = self.login(usuario='TECNICO1@grupovicaf.com')
        self.assertEqual(r.status_code, 200)

    def test_clave_incorrecta_401_con_mensaje_generico(self):
        r = self.login(clave='otra-clave')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()['detail'], 'Usuario o contraseña incorrectos.')
        r2 = self.login(usuario='no-existe')
        self.assertEqual(r2.json()['detail'], 'Usuario o contraseña incorrectos.')

    def test_usuario_inactivo_no_entra(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.login().status_code, 401)

    def test_faltan_campos_400(self):
        r = self.cliente.post(reverse('api:login'), {'username': 'tecnico1'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_solo_post(self):
        self.assertEqual(self.cliente.get(reverse('api:login')).status_code, 405)

    def test_no_crea_sesion_web(self):
        self.login()
        self.assertNotIn('gv_lab_sessionid', self.cliente.cookies)

    def test_actualiza_ultimo_acceso(self):
        self.login()
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.last_login)


class LimiteIntentosTests(BaseAPITest):
    def test_bloquea_por_usuario_tras_5_intentos(self):
        for _ in range(5):
            self.assertEqual(self.login(clave='mala').status_code, 401)
        r = self.login()  # aun con la clave buena
        self.assertEqual(r.status_code, 429)
        self.assertIn('Retry-After', r.headers)

    def test_el_limite_por_usuario_ignora_mayusculas(self):
        for _ in range(5):
            self.login(usuario='Tecnico1', clave='mala')
        self.assertEqual(self.login(usuario=' TECNICO1 ').status_code, 429)

    def test_bloquea_por_ip_aunque_cambie_de_usuario(self):
        for i in range(10):
            self.login(usuario=f'otro{i}', clave='mala')
        self.assertEqual(self.login().status_code, 429)

    def test_otra_ip_no_queda_bloqueada(self):
        for i in range(10):
            self.login(usuario=f'otro{i}', clave='mala', REMOTE_ADDR='10.0.0.1')
        self.assertEqual(self.login(REMOTE_ADDR='10.0.0.2').status_code, 200)


class RefreshLogoutTests(BaseAPITest):
    def test_refresh_rota_y_anula_el_anterior(self):
        refresh = self.login().json()['refresh']
        r = self.cliente.post(reverse('api:refresh'), {'refresh': refresh}, format='json')
        self.assertEqual(r.status_code, 200)
        nuevo = r.json()
        self.assertTrue(nuevo['access'])
        self.assertNotEqual(nuevo['refresh'], refresh)
        # El refresh ya usado no vuelve a servir.
        r2 = self.cliente.post(reverse('api:refresh'), {'refresh': refresh}, format='json')
        self.assertEqual(r2.status_code, 401)

    def test_refresh_invalido_401(self):
        r = self.cliente.post(reverse('api:refresh'), {'refresh': 'basura'}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_refresh_de_usuario_desactivado_no_sirve(self):
        refresh = self.login().json()['refresh']
        self.user.is_active = False
        self.user.save()
        r = self.cliente.post(reverse('api:refresh'), {'refresh': refresh}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_logout_anula_el_refresh(self):
        refresh = self.login().json()['refresh']
        r = self.cliente.post(reverse('api:logout'), {'refresh': refresh}, format='json')
        self.assertEqual(r.status_code, 204)
        r2 = self.cliente.post(reverse('api:refresh'), {'refresh': refresh}, format='json')
        self.assertEqual(r2.status_code, 401)

    def test_logout_con_token_invalido_400(self):
        r = self.cliente.post(reverse('api:logout'), {'refresh': 'basura'}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.cliente.post(reverse('api:logout'), {}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_access_no_sirve_como_refresh(self):
        access = self.login().json()['access']
        r = self.cliente.post(reverse('api:refresh'), {'refresh': access}, format='json')
        self.assertEqual(r.status_code, 401)


class MeTests(BaseAPITest):
    CAMPOS = {
        'id', 'username', 'email', 'nombre_completo', 'titulo_profesional', 'foto',
        'es_superusuario', 'debe_cambiar_clave', 'trabajador_id', 'rol', 'permisos',
    }

    def autenticar(self):
        access = self.login().json()['access']
        self.cliente.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')

    def test_sin_token_401(self):
        self.assertEqual(self.cliente.get(reverse('api:me')).status_code, 401)

    def test_token_invalido_401(self):
        self.cliente.credentials(HTTP_AUTHORIZATION='Bearer basura')
        self.assertEqual(self.cliente.get(reverse('api:me')).status_code, 401)

    def test_refresh_no_sirve_como_access(self):
        refresh = self.login().json()['refresh']
        self.cliente.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh}')
        self.assertEqual(self.cliente.get(reverse('api:me')).status_code, 401)

    def test_devuelve_perfil_rol_y_permisos_con_lista_blanca(self):
        self.autenticar()
        r = self.cliente.get(reverse('api:me'))
        self.assertEqual(r.status_code, 200)
        datos = r.json()
        self.assertEqual(set(datos), self.CAMPOS)
        self.assertEqual(datos['nombre_completo'], 'Ana Técnica')
        self.assertEqual(datos['trabajador_id'], self.perfil.pk)
        self.assertEqual(datos['rol'], {'id': self.rol.pk, 'nombre': 'Técnico API'})
        self.assertEqual(datos['permisos'], ['ensayos.registrar', 'ensayos.ver'])
        self.assertFalse(datos['es_superusuario'])
        texto = r.content.decode()
        self.assertNotIn('firma', texto)
        self.assertNotIn('secreta', texto)
        self.assertNotIn('999888777', texto)

    def test_permisos_coinciden_con_trabajador_tiene_permiso(self):
        from trabajadores.permissions import trabajador_tiene_permiso
        _permiso('informes', 'aprobar')
        self.autenticar()
        permisos = self.cliente.get(reverse('api:me')).json()['permisos']
        for p in PermisoModulo.objects.values_list('codigo', flat=True):
            self.assertEqual(p in permisos, trabajador_tiene_permiso(self.user, p), p)

    def test_superusuario_tiene_todos_los_permisos(self):
        User.objects.create_superuser('jefe', 'jefe@grupovicaf.com', CLAVE)
        access = self.login(usuario='jefe').json()['access']
        self.cliente.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        datos = self.cliente.get(reverse('api:me')).json()
        self.assertTrue(datos['es_superusuario'])
        self.assertIsNone(datos['rol'])
        self.assertEqual(set(datos['permisos']), set(PermisoModulo.objects.values_list('codigo', flat=True)))

    def test_usuario_sin_ficha_no_tiene_permisos(self):
        User.objects.create_user('suelto', 'suelto@grupovicaf.com', CLAVE)
        access = self.login(usuario='suelto').json()['access']
        self.cliente.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        datos = self.cliente.get(reverse('api:me')).json()
        self.assertEqual(datos['permisos'], [])
        self.assertIsNone(datos['rol'])

    def test_avisa_clave_temporal(self):
        self.perfil.debe_cambiar_clave = True
        self.perfil.save()
        self.autenticar()
        self.assertTrue(self.cliente.get(reverse('api:me')).json()['debe_cambiar_clave'])

    def test_access_vencido_401(self):
        from rest_framework_simplejwt.tokens import AccessToken
        token = AccessToken.for_user(self.user)
        token.set_exp(lifetime=-timedelta(seconds=1))
        self.cliente.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(self.cliente.get(reverse('api:me')).status_code, 401)

    def test_sesion_web_no_entra_a_la_api(self):
        self.cliente.force_login(self.user)
        self.assertEqual(self.cliente.get(reverse('api:me')).status_code, 401)


class EsquemaYRolesTests(BaseAPITest):
    def test_esquema_pide_usuario(self):
        self.assertEqual(self.cliente.get(reverse('api:schema')).status_code, 401)
        self.cliente.force_login(self.user)
        r = self.cliente.get(reverse('api:schema'))
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'/api/v1/auth/login/', r.content)

    @override_settings(ROOT_URLCONF='grupovicaf.urls_web')
    def test_la_web_publica_no_expone_la_api(self):
        self.assertEqual(self.cliente.post('/api/v1/auth/login/', {}, format='json').status_code, 404)

    @override_settings(ROOT_URLCONF='grupovicaf.urls_correo')
    def test_el_host_del_correo_no_expone_la_api(self):
        self.assertEqual(self.cliente.post('/api/v1/auth/login/', {}, format='json').status_code, 404)


class CambiarClaveTests(BaseAPITest):
    NUEVA = 'otra-clave-larga-9'

    def autenticar(self):
        datos = self.login().json()
        self.cliente.credentials(HTTP_AUTHORIZATION=f'Bearer {datos["access"]}')
        return datos

    def cambiar(self, actual=CLAVE, nueva=None):
        return self.cliente.post(reverse('api:cambiar_clave'),
                                 {'clave_actual': actual, 'clave_nueva': nueva or self.NUEVA}, format='json')

    def test_cambia_la_clave_y_devuelve_tokens_nuevos(self):
        anterior = self.autenticar()
        r = self.cambiar()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()['access'] and r.json()['refresh'])
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.NUEVA))
        # El refresh de antes (y de otros celulares) quedó anulado.
        r2 = self.cliente.post(reverse('api:refresh'), {'refresh': anterior['refresh']}, format='json')
        self.assertEqual(r2.status_code, 401)
        r3 = self.cliente.post(reverse('api:refresh'), {'refresh': r.json()['refresh']}, format='json')
        self.assertEqual(r3.status_code, 200)

    def test_clave_actual_incorrecta(self):
        self.autenticar()
        r = self.cambiar(actual='mala')
        self.assertEqual(r.status_code, 400)
        self.assertIn('clave_actual', r.json())

    def test_reglas_de_la_clave_nueva(self):
        self.autenticar()
        for mala in ('123', '1234567890123', CLAVE):
            r = self.cambiar(nueva=mala)
            self.assertEqual(r.status_code, 400, mala)
            self.assertIn('clave_nueva', r.json())

    def test_sin_token_401(self):
        self.assertEqual(self.cambiar().status_code, 401)

    def test_limite_de_intentos(self):
        self.autenticar()
        for _ in range(5):
            self.cambiar(actual='mala')
        self.assertEqual(self.cambiar().status_code, 429)

    def test_apaga_la_clave_temporal(self):
        self.perfil.debe_cambiar_clave = True
        self.perfil.save()
        self.autenticar()
        self.assertEqual(self.cambiar().status_code, 200)
        self.perfil.refresh_from_db()
        self.assertFalse(self.perfil.debe_cambiar_clave)


@override_settings(ROOT_URLCONF='api.tests_urls')
class ClaveTemporalBloqueaTests(BaseAPITest):
    """Todo endpoint nuevo hereda SinClaveTemporal de los permisos por defecto."""

    def test_con_clave_temporal_solo_me_y_cambiar_clave(self):
        self.perfil.debe_cambiar_clave = True
        self.perfil.save()
        access = self.login().json()['access']
        self.cliente.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        r = self.cliente.get('/api/v1/prueba/')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['detail'], 'Debes cambiar tu contraseña temporal antes de continuar.')
        self.assertEqual(self.cliente.get('/api/v1/auth/me/').status_code, 200)

    def test_sin_clave_temporal_entra(self):
        access = self.login().json()['access']
        self.cliente.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        self.assertEqual(self.cliente.get('/api/v1/prueba/').status_code, 200)
