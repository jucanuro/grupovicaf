"""Icono del calendario del LIMS en la barra superior del correo."""
from django.test import override_settings

from .tests_plataforma import HOST, BasePlataforma, ruta


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class IconoCalendarioTests(BasePlataforma):
    def test_la_barra_del_correo_enlaza_al_calendario_del_lims(self):
        self.entrar(self.gestor)
        respuesta = self.client.get(ruta('bandeja'), HTTP_HOST=HOST)
        self.assertContains(respuesta, 'aria-label="Calendario de actividades"')
        self.assertContains(respuesta, '/actividades/calendario/')
        # Se abre en la misma pestaña: ya hay iconos para ir y volver.
        self.assertNotContains(respuesta, 'aria-label="Calendario de actividades (abre en otra pestaña)"')


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class CalendarioLateralTests(BasePlataforma):
    def test_el_calendario_lateral_enlaza_al_calendario_del_lims(self):
        self.entrar(self.gestor)
        respuesta = self.client.get(ruta('bandeja'), HTTP_HOST=HOST)
        self.assertContains(respuesta, 'data-mini-cal data-url="')
        self.assertContains(respuesta, 'href="http')  # el título del mini calendario lleva al LIMS

    def test_solo_la_cuenta_personal_viene_desplegada(self):
        from .models import AccesoCuenta
        self.lab.personal = True
        self.lab.save(update_fields=['personal'])
        AccesoCuenta.objects.create(usuario=self.gestor, cuenta=self.lab, rol=AccesoCuenta.GESTIONA)
        self.entrar(self.gestor)
        html = self.client.get(ruta('bandeja'), HTTP_HOST=HOST).content.decode()
        bloques = html.split('<details class="grupo-cuenta"')[1:]
        abiertas = [b for b in bloques if b.lstrip().startswith('open')]
        self.assertEqual(len(bloques), 2)
        self.assertEqual(len(abiertas), 1)
        self.assertIn('data-cuenta="laboratorio"', abiertas[0].split('>')[0])


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class IconoDashboardTests(BasePlataforma):
    def test_la_barra_enlaza_al_dashboard_del_lims_en_la_misma_pestana(self):
        self.entrar(self.gestor)
        html = self.client.get(ruta('bandeja'), HTTP_HOST=HOST).content.decode()
        self.assertIn('aria-label="Dashboard del sistema LIMS"', html)
        enlace = html.split('aria-label="Dashboard del sistema LIMS')[0].rsplit('<a ', 1)[1]
        self.assertIn('/dashboard/', enlace)
        self.assertNotIn('target="_blank"', enlace)



@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class ActividadesDeHoyTests(BasePlataforma):
    """Lista «Actividades para hoy» bajo el calendario lateral (pedido de Frank, 2026-12-22)."""

    def _crear(self, titulo, dias=0, **extra):
        from datetime import datetime, time, timedelta

        from django.utils import timezone

        from actividades.models import CalendarioActividad
        dia = timezone.localdate() + timedelta(days=dias)
        inicio = timezone.make_aware(datetime.combine(dia, time(9, 30)))
        return CalendarioActividad.objects.create(
            titulo=titulo, fecha_inicio=inicio, fecha_fin=inicio + timedelta(hours=1),
            creado_por=self.gestor, **extra)

    def _html(self, usuario):
        self.entrar(usuario)
        return self.client.get(ruta('bandeja'), HTTP_HOST=HOST).content.decode()

    def test_muestra_las_de_hoy_y_no_las_de_otros_dias_ni_canceladas(self):
        from trabajadores.testing import crear_trabajador, rol_con_permisos

        from .models import AccesoCuenta
        agenda, _ = crear_trabajador('agenda', rol_con_permisos('Correo y agenda', 'correo.ver', 'calendario.ver'))
        AccesoCuenta.objects.create(usuario=agenda, cuenta=self.informes, rol=AccesoCuenta.GESTIONA)
        self._crear('Visita a obra hoy')
        self._crear('Reunión de mañana', dias=1)
        self._crear('Llamada cancelada', estado='CANCELADA')
        html = self._html(agenda)
        self.assertIn('Actividades para hoy', html)
        self.assertIn('Visita a obra hoy', html)
        self.assertIn('09:30', html)
        self.assertNotIn('Reunión de mañana', html)
        self.assertNotIn('Llamada cancelada', html)

    def test_sin_permiso_de_calendario_no_aparece(self):
        self._crear('Visita a obra hoy')
        html = self._html(self.gestor)  # su rol no tiene calendario.ver
        self.assertNotIn('Actividades para hoy', html)
        self.assertNotIn('Visita a obra hoy', html)


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class CuerpoClaroEnOscuroTests(BasePlataforma):
    """El cuerpo del correo va sobre blanco también en modo oscuro (Frank, 2026-12-22)."""

    def test_el_cuerpo_no_se_oscurece_con_la_cookie_de_tema(self):
        self.entrar(self.gestor)
        self.client.cookies['vicaf_tema'] = 'oscuro'
        respuesta = self.client.get(ruta('mensaje_cuerpo', self.m.pk), HTTP_HOST=HOST)
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertNotIn('class="oscuro"', html)
        self.assertNotIn('invert(', html)
