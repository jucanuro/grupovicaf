"""HU-LIMS-71: estado del equipo, hoja de vida, programa anual y avisos de vencimiento."""
from datetime import date, timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from calidad.models import NoConformidad
from core.notificaciones import avisos_de
from proyectos.equipos import programa_anual, registrar_evento, vencimientos
from proyectos.models import Equipo, EventoEquipo
from trabajadores.testing import crear_trabajador, rol_con_permisos


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class EquiposPlanTests(TestCase):

    def setUp(self):
        rol = rol_con_permisos('Responsable de equipos', 'equipos.ver', 'equipos.editar')
        self.user, self.perfil = crear_trabajador('equipos', rol, 'Elsa Equipos')
        rol_ver = rol_con_permisos('Ve equipos', 'equipos.ver')
        self.user_ver, _ = crear_trabajador('mira', rol_ver)
        self.hoy = timezone.localdate()
        self.prensa = Equipo.objects.create(
            codigo='PRC-001', nombre='Prensa', tipo=Equipo.TIPO_PRENSA,
            vence_calibracion=self.hoy + timedelta(days=5), frecuencia_verificacion_meses=6,
            proxima_verificacion=self.hoy + timedelta(days=60),
        )

    def test_verificacion_conforme_corre_la_proxima_fecha(self):
        ev = EventoEquipo(tipo=EventoEquipo.TIPO_VERIFICACION, fecha=date(2026, 3, 31),
                          resultado=EventoEquipo.RESULTADO_CONFORME)
        self.assertIsNone(registrar_evento(self.prensa, ev, self.perfil))
        self.prensa.refresh_from_db()
        self.assertEqual(self.prensa.proxima_verificacion, date(2026, 9, 30))
        self.assertTrue(self.prensa.operativo)

    def test_no_conforme_saca_de_servicio_y_abre_nc(self):
        ev = EventoEquipo(tipo=EventoEquipo.TIPO_MANTENIMIENTO, fecha=self.hoy,
                          resultado=EventoEquipo.RESULTADO_NO_CONFORME, descripcion='Fuga de aceite')
        nc = registrar_evento(self.prensa, ev, self.perfil)
        self.prensa.refresh_from_db()
        self.assertEqual(self.prensa.estado, Equipo.ESTADO_FUERA)
        self.assertFalse(self.prensa.puede_usarse())
        self.assertEqual(nc.origen, 'equipo')
        self.assertEqual(nc.equipo, self.prensa)
        self.assertNotIn(self.prensa, Equipo.disponibles(Equipo.TIPO_PRENSA))

    def test_hoja_de_vida_registra_por_pantalla_y_solo_con_editar(self):
        url = reverse('proyectos:hoja_vida_equipo', args=[self.prensa.pk])
        datos = {'tipo': 'verificacion', 'fecha': self.hoy.isoformat(), 'resultado': 'no_conforme',
                 'descripcion': 'Lectura fuera de tolerancia'}
        self.client.force_login(self.user_ver)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, datos).status_code, 403)
        self.client.force_login(self.user)
        r = self.client.post(url, datos, follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.prensa.eventos.count(), 1)
        self.assertEqual(NoConformidad.objects.filter(equipo=self.prensa).count(), 1)
        self.assertContains(r, NoConformidad.objects.get().codigo)
        self.assertEqual(self.client.get(url + '?excel=1')['Content-Type'][:30],
                         'application/vnd.openxmlformats')

    def test_vencimientos_programa_y_campana(self):
        filas = vencimientos(hoy=self.hoy)
        self.assertEqual([(f[0], f[1]) for f in filas], [(self.prensa, 'calibracion')])
        meses = programa_anual(self.hoy.year + 1)
        # Verificación cada 6 meses: aparece dos veces el año siguiente.
        self.assertEqual(sum(1 for m in meses.values() for e, et, _ in m if et.startswith('Verificación')), 2)
        r = self.client.get(reverse('proyectos:programa_equipos'))  # sin sesión
        self.assertEqual(r.status_code, 302)
        self.client.force_login(self.user)
        r = self.client.get(reverse('proyectos:programa_equipos'))
        self.assertContains(r, 'PRC-001')
        self.assertIn('equipos_por_vencer', [a['clave'] for a in avisos_de(self.user)])
