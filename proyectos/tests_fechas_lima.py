"""Fechas en la hora de Lima, no en UTC (pedido del Gerente 2026-12-23).

Desde las 19:00 de Lima ya es el día siguiente en UTC. `timezone.now()` da la
hora en UTC: su `.date()`, `.year` o `.strftime()` daban el día (o el año)
siguiente. Se usa `timezone.localdate()` / `timezone.localtime()`.
"""
from datetime import date, datetime, timedelta, timezone as tz_utc
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from actividades.models import CalendarioActividad, CalendarioCategoria
from clientes.models import Cliente
from proyectos.models import MuestraDetalle, Proyecto, TipoMuestra
from servicios.models import Cotizacion
from trabajadores.testing import crear_trabajador, rol_con_permisos
from web_acreditacion.models import Acreditacion

# 22 de diciembre, 21:30 en Lima = 23 de diciembre, 02:30 en UTC.
NOCHE_LIMA = datetime(2026, 12, 23, 2, 30, tzinfo=tz_utc.utc)
# 31 de diciembre de 2026, 22:00 en Lima = 1 de enero de 2027 en UTC.
FIN_DE_ANIO = datetime(2027, 1, 1, 3, 0, tzinfo=tz_utc.utc)


def a_las(momento):
    return mock.patch('django.utils.timezone.now', return_value=momento)


class LocaldateTest(TestCase):
    def test_de_noche_hoy_sigue_siendo_el_dia_de_lima(self):
        with a_las(NOCHE_LIMA):
            self.assertEqual(timezone.now().date(), date(2026, 12, 23))  # el error de antes
            self.assertEqual(timezone.localdate(), date(2026, 12, 22))


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class RecepcionFechaHoraTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cliente = Cliente.objects.create(ruc='20444444444', razon_social='Noche SAC')
        cot = Cotizacion.objects.create(
            numero_oferta='VCF-OTE-2026-960', cliente=cliente, estado='Aceptada', asunto_servicio='x',
            persona_contacto='X', correo_contacto='x@x.invalid', telefono_contacto='1',
        )
        cls.proyecto = Proyecto.objects.create(nombre_proyecto='Noche', codigo_proyecto='P-NOCHE',
                                               cliente=cliente, cotizacion=cot)
        cls.usuario, _ = crear_trabajador('recep_noche', rol_con_permisos('Recepción', 'muestras.ver', 'muestras.crear'))

    def test_nueva_recepcion_propone_la_fecha_y_hora_de_lima(self):
        self.client.force_login(self.usuario)
        with a_las(NOCHE_LIMA):
            resp = self.client.get(reverse('proyectos:crear_recepcion_desde_proyecto', args=[self.proyecto.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['fecha_hoy'], '2026-12-22')
        self.assertEqual(resp.context['hora_ahora'], '21:30')

    def test_el_codigo_de_muestra_usa_el_anio_de_lima(self):
        tipo = TipoMuestra.objects.create(nombre='Suelo noche', sigla='SN')
        with a_las(FIN_DE_ANIO):
            codigo = MuestraDetalle(tipo_muestra=tipo).generar_codigo_laboratorio()
        self.assertTrue(codigo.startswith('V-M-2026-SN-'), codigo)

    def test_el_codigo_confidencial_del_cliente_usa_el_anio_de_lima(self):
        with a_las(FIN_DE_ANIO):
            cliente = Cliente.objects.create(ruc='20555555555', razon_social='Año Viejo SAC')
        self.assertTrue(cliente.codigo_confidencial.startswith('CLI-26-'), cliente.codigo_confidencial)


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class GanttActividadDiaLimaTest(TestCase):
    def test_una_actividad_de_noche_cae_en_su_dia(self):
        usuario, _ = crear_trabajador('gantt_noche', rol_con_permisos('Gantt', 'gantt.ver', 'calendario.ver'))
        calendario = CalendarioCategoria.objects.create(nombre='Laboratorio', color='#0891b2')
        inicio = NOCHE_LIMA  # 21:30 del 22 en Lima
        CalendarioActividad.objects.create(
            titulo='Vaciado nocturno', categoria=calendario, creado_por=usuario,
            fecha_inicio=inicio, fecha_fin=inicio + timedelta(hours=1),
        )
        self.client.force_login(usuario)
        with a_las(NOCHE_LIMA):
            datos = self.client.get(reverse('actividades:gantt_actividades_json'), {'ensayos': 'false'}).json()
        fila = next(x for x in datos if x.get('name') == 'Vaciado nocturno')
        # Una actividad de un solo día va del 22 al 23 (antes: del 23 al 24).
        self.assertEqual((fila['start'], fila['end']), ('2026-12-22', '2026-12-23'))


class AcreditacionVigenteTest(TestCase):
    def test_vence_hoy_en_lima_sigue_vigente_de_noche(self):
        acreditacion = Acreditacion(vigencia_hasta=date(2026, 12, 22))
        with a_las(NOCHE_LIMA):
            self.assertTrue(acreditacion.vigente)
