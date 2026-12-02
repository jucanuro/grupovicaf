"""Fase A: edad en horas (HU-LIMS-50), corrección T/HR (HU-LIMS-51) y
certificados vigentes (HU-LIMS-52). Casos del libro VCF-INF-2026-5160."""
import datetime
import unittest
from decimal import Decimal

from django.test import TestCase, override_settings

from .calibracion import Ajuste
from .certificados import SinCertificado, ajustes_ambiente, corregir_ambiente
from .edad import Edad, HorasRequeridas, calcular_edad, exige_hora_moldeo

D = datetime.date
H = datetime.time


# Coeficientes de TMG-006 (libro 5160): A_T 1,02037; B_T −0,47531; A_HR 1,24804; B_HR −13,57386.
# Los puntos se eligen de modo que la regresión dé exactamente esos coeficientes.
DATOS_TMG_006 = {
    'temperatura': [
        {'lectura': '10', 'correccion': '-0.27161'},
        {'lectura': '20', 'correccion': '-0.06791'},
        {'lectura': '30', 'correccion': '0.13579'},
    ],
    'humedad': [
        {'lectura': '50', 'correccion': '-1.17186'},
        {'lectura': '70', 'correccion': '3.78894'},
        {'lectura': '90', 'correccion': '8.74974'},
    ],
}



def certificar_termohigrometros(desde=D(2000, 1, 1)):
    """Certificado vigente de prueba para los termohigrómetros de la base (REQ-LIMS-R10)."""
    from .models import CertificadoCalibracion, Equipo
    for equipo in Equipo.objects.filter(tipo=Equipo.TIPO_TERMOHIGROMETRO):
        CertificadoCalibracion.objects.create(
            equipo=equipo, numero='PRUEBA', fecha_emision=desde, vigente_desde=desde,
            datos=DATOS_TMG_006,
        )


class EdadTests(unittest.TestCase):
    # REQ-LIMS-R03: edad = fecha-hora de ensayo − fecha-hora de moldeo.
    def test_tres_dias_exactos_se_informan_en_dias(self):
        edad = calcular_edad(D(2026, 11, 28), H(10, 0), D(2026, 12, 1), H(10, 0))
        self.assertEqual(edad, Edad(dias=3, horas=None))
        self.assertEqual(edad.texto, "3 d")

    # REQ-LIMS-R05: menos de 3 días, horas enteras (71,5 h → 71).
    def test_menos_de_tres_dias_en_horas_enteras(self):
        edad = calcular_edad(D(2026, 11, 28), H(10, 0), D(2026, 12, 1), H(9, 30))
        self.assertEqual(edad, Edad(dias=None, horas=71))
        self.assertEqual(edad.texto, "71 h")

    def test_horas_enteras_redondean_hacia_abajo(self):
        edad = calcular_edad(D(2026, 11, 30), H(8, 0), D(2026, 12, 1), H(14, 20))
        self.assertEqual(edad.horas, 30)
        self.assertIsNone(edad.dias)

    # REQ-LIMS-R02: menos de 3 días sin hora de moldeo o de ensayo no se termina.
    def test_menos_de_tres_dias_sin_hora_se_rechaza(self):
        with self.assertRaises(HorasRequeridas):
            calcular_edad(D(2026, 11, 30), None, D(2026, 12, 1), H(9, 0))
        with self.assertRaises(HorasRequeridas):
            calcular_edad(D(2026, 11, 30), H(8, 0), D(2026, 12, 1), None)

    def test_tres_dias_o_mas_sin_hora_se_acepta_en_dias(self):
        edad = calcular_edad(D(2026, 11, 20), None, D(2026, 12, 1), None)
        self.assertEqual(edad, Edad(dias=11, horas=None))

    def test_sin_fechas_no_hay_edad(self):
        self.assertIsNone(calcular_edad(None, None, D(2026, 12, 1), H(9, 0)))

    def test_ensayo_anterior_al_moldeo_es_error(self):
        with self.assertRaises(ValueError):
            calcular_edad(D(2026, 12, 2), H(8, 0), D(2026, 12, 1), H(9, 0))

    # REQ-LIMS-R02: la edad solicitada menor a 3 días exige hora de moldeo.
    def test_exige_hora_moldeo_bajo_tres_dias(self):
        self.assertTrue(exige_hora_moldeo(0))
        self.assertTrue(exige_hora_moldeo(2))
        self.assertFalse(exige_hora_moldeo(3))
        self.assertFalse(exige_hora_moldeo(None))


class CorreccionAmbienteTests(unittest.TestCase):
    def test_ajuste_coincide_con_el_libro(self):
        a_t, a_hr = ajustes_ambiente(DATOS_TMG_006)
        self.assertEqual(a_t.a, Decimal('1.02037'))
        self.assertEqual(a_t.b, Decimal('-0.47531'))
        self.assertEqual(a_hr.a, Decimal('1.24804'))
        self.assertEqual(a_hr.b, Decimal('-13.57386'))

    # REQ-LIMS-R08: T 19,5 → 19,42; HR 75,3 → 80,40.
    def test_caso_de_referencia_del_libro(self):
        a_t, a_hr = ajustes_ambiente(DATOS_TMG_006)
        t, hr = corregir_ambiente(a_t, a_hr, Decimal('19.5'), Decimal('75.3'))
        self.assertEqual(t, Decimal('19.42'))
        self.assertEqual(hr, Decimal('80.40'))

    def test_sin_puntos_es_sin_certificado(self):
        # REQ-LIMS-R10: sin puntos no se puede usar el termohigrómetro.
        with self.assertRaises(SinCertificado):
            ajustes_ambiente({'temperatura': [], 'humedad': []})
        with self.assertRaises(SinCertificado):
            ajustes_ambiente({})

    def test_puntos_con_una_sola_lectura_es_sin_certificado(self):
        datos = {'temperatura': [{'lectura': '20', 'correccion': '0'}] * 3,
                 'humedad': DATOS_TMG_006['humedad']}
        with self.assertRaises(SinCertificado):
            ajustes_ambiente(datos)

    def test_ajuste_identidad_no_cambia_el_valor(self):
        identidad = Ajuste(a=Decimal('1'), b=Decimal('0'))
        self.assertEqual(corregir_ambiente(identidad, identidad, Decimal('22.5'), Decimal('51')),
                         (Decimal('22.50'), Decimal('51.00')))


class CertificadoVigenteTests(TestCase):
    """REQ-LIMS-R14: cada ensayo usa el certificado vigente en su fecha."""

    def setUp(self):
        from .models import CertificadoCalibracion, Equipo
        self.equipo = Equipo.objects.create(
            codigo='TMG-006', nombre='Termohigrómetro', tipo=Equipo.TIPO_TERMOHIGROMETRO,
        )
        self.antiguo = CertificadoCalibracion.objects.create(
            equipo=self.equipo, numero='C-2025', fecha_emision=D(2025, 1, 10),
            vigente_desde=D(2025, 1, 10), vigente_hasta=D(2026, 1, 9),
            datos=DATOS_TMG_006,
        )
        self.vigente = CertificadoCalibracion.objects.create(
            equipo=self.equipo, numero='C-2026', fecha_emision=D(2026, 1, 10),
            vigente_desde=D(2026, 1, 10), vigente_hasta=None,
            datos=DATOS_TMG_006,
        )

    def test_usa_el_certificado_de_la_fecha(self):
        from .models import CertificadoCalibracion
        self.assertEqual(CertificadoCalibracion.vigente_a(self.equipo, D(2025, 6, 1)), self.antiguo)
        self.assertEqual(CertificadoCalibracion.vigente_a(self.equipo, D(2026, 6, 1)), self.vigente)

    def test_sin_certificado_en_la_fecha(self):
        from .models import CertificadoCalibracion
        self.assertIsNone(CertificadoCalibracion.vigente_a(self.equipo, D(2024, 6, 1)))

    def test_sesion_corrige_con_el_certificado_de_su_fecha(self):
        from .models import SesionEnsayo
        sesion = SesionEnsayo(
            fecha=D(2025, 6, 1), termohigrometro=self.equipo,
            temperatura_inicial=Decimal('19.5'), humedad_inicial=Decimal('75.3'),
            temperatura_final=Decimal('20.0'), humedad_final=Decimal('70.0'),
        )
        sesion.corregir_ambiente()
        self.assertEqual(sesion.certificado_ambiente, self.antiguo)
        self.assertEqual(sesion.temperatura_inicial_corregida, Decimal('19.42'))
        self.assertEqual(sesion.humedad_inicial_corregida, Decimal('80.40'))
        self.assertIsNotNone(sesion.temperatura_final_corregida)

    def test_informe_imprime_los_valores_corregidos(self):
        # REQ-LIMS-R09: el FOR-039 usa la corregida; una sesión sin corregir muestra la cruda.
        from .models import SesionEnsayo
        sesion = SesionEnsayo(
            fecha=D(2025, 6, 1), termohigrometro=self.equipo,
            temperatura_inicial=Decimal('19.5'), humedad_inicial=Decimal('75.3'),
        )
        self.assertEqual(sesion.t_inicial_informe, Decimal('19.5'))
        sesion.corregir_ambiente()
        self.assertEqual(sesion.t_inicial_informe, Decimal('19.42'))
        self.assertEqual(sesion.hr_inicial_informe, Decimal('80.40'))
        self.assertIsNone(sesion.t_final_informe)

    def test_sesion_sin_certificado_no_se_corrige(self):
        from .models import SesionEnsayo
        sesion = SesionEnsayo(
            fecha=D(2024, 6, 1), termohigrometro=self.equipo,
            temperatura_inicial=Decimal('19.5'), humedad_inicial=Decimal('75.3'),
        )
        with self.assertRaises(SinCertificado):
            sesion.corregir_ambiente()
        self.assertIsNone(sesion.temperatura_inicial_corregida)

    def test_formulario_rechaza_termohigrometro_sin_puntos(self):
        # REQ-LIMS-R10 en el formulario de apertura de sesión.
        from .forms_compresion import _tiene_ajuste_ambiente
        self.assertTrue(_tiene_ajuste_ambiente(self.equipo, D(2026, 6, 1)))
        self.vigente.datos = {}
        self.vigente.save()
        self.assertFalse(_tiene_ajuste_ambiente(self.equipo, D(2026, 6, 1)))


class CargaCertificadosPruebaTests(TestCase):
    """Datos de prueba del libro 5160 para local (solo DEBUG)."""

    def test_se_niega_fuera_de_debug(self):
        from io import StringIO
        from django.core.management import CommandError, call_command
        with self.assertRaises(CommandError):
            call_command('cargar_certificados_prueba', stdout=StringIO())

    def test_carga_tmg_006_con_los_valores_del_libro(self):
        from io import StringIO
        from django.core.management import call_command
        from django.test import override_settings
        from .models import CertificadoCalibracion, Equipo
        # El equipo ya viene cargado por la migración de datos; no se duplica.
        self.assertTrue(Equipo.objects.filter(codigo='VCF-EQ-TMG-006').exists())
        with override_settings(DEBUG=True):
            call_command('cargar_certificados_prueba', stdout=StringIO())
            call_command('cargar_certificados_prueba', stdout=StringIO())  # idempotente
        cert = CertificadoCalibracion.objects.get(equipo__codigo='VCF-EQ-TMG-006')
        from .certificados import ajustes_ambiente, corregir_ambiente
        a_t, a_hr = ajustes_ambiente(cert.datos)
        self.assertEqual(corregir_ambiente(a_t, a_hr, Decimal('19.5'), Decimal('75.3')),
                         (Decimal('19.42'), Decimal('80.40')))


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class PantallaCertificadosTests(TestCase):
    """HU-LIMS-52: cargar certificados desde la pantalla (solo equipos.editar, R16)."""

    def setUp(self):
        from trabajadores.testing import crear_trabajador, rol_con_permisos
        from .models import Equipo
        self.tmg = Equipo.objects.get(codigo='VCF-EQ-TMG-006')
        self.prensa = Equipo.objects.get(codigo='VCF-EQ-PRC-001')
        rol_ver = rol_con_permisos('Lectura equipos', 'equipos.ver')
        rol_editor = rol_con_permisos('Editor equipos', 'equipos.ver', 'equipos.editar')
        self.user_ver, _ = crear_trabajador('lector', rol_ver)
        self.user_editor, self.editor = crear_trabajador('editor', rol_editor, 'Carla Pérez')

    def url(self, equipo):
        from django.urls import reverse
        return reverse('proyectos:certificados_equipo', args=[equipo.pk])

    def datos_tmg(self, **sobre):
        datos = {
            'numero': 'TMG-006-2026', 'fecha_emision': '2026-01-10', 'vigente_desde': '2026-01-10',
            'vigente_hasta': '',
        }
        for magnitud, lista in DATOS_TMG_006.items():
            m = magnitud[0]
            for i, punto in enumerate(lista, 1):
                datos[f'{m}_lec{i}'] = punto['lectura']
                datos[f'{m}_cor{i}'] = punto['correccion']
        datos.update(sobre)
        return datos

    def test_quien_solo_ve_no_puede_cargar(self):
        self.client.force_login(self.user_ver)
        self.assertEqual(self.client.get(self.url(self.tmg)).status_code, 200)
        self.assertEqual(self.client.post(self.url(self.tmg), self.datos_tmg()).status_code, 403)

    def test_editor_guarda_certificado_del_termohigrometro(self):
        from .models import CertificadoCalibracion
        self.client.force_login(self.user_editor)
        antes = CertificadoCalibracion.objects.filter(equipo=self.tmg).count()
        r = self.client.post(self.url(self.tmg), self.datos_tmg())
        self.assertEqual(r.status_code, 302)
        self.assertEqual(CertificadoCalibracion.objects.filter(equipo=self.tmg).count(), antes + 1)
        nuevo = CertificadoCalibracion.objects.get(equipo=self.tmg, numero='TMG-006-2026')
        self.assertEqual(nuevo.registrado_por, self.editor)
        self.assertEqual(nuevo.datos['temperatura'][0], {'lectura': '10', 'correccion': '-0.27161'})

    def test_termohigrometro_con_lecturas_iguales_se_rechaza(self):
        from .models import CertificadoCalibracion
        self.client.force_login(self.user_editor)
        malo = self.datos_tmg(t_lec1='20', t_lec2='20', t_lec3='20', numero='MALO')
        r = self.client.post(self.url(self.tmg), malo)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(CertificadoCalibracion.objects.filter(numero='MALO').exists())

    def test_prensa_necesita_dos_cargas_con_incertidumbre(self):
        from .models import CertificadoCalibracion
        self.client.force_login(self.user_editor)
        datos = {
            'numero': 'PRC-001-2026', 'fecha_emision': '2026-01-10', 'vigente_desde': '2026-01-10',
            'resolucion_kn': '0.01', 'carga1': '101', 'u1': '0.41',
        }
        self.client.post(self.url(self.prensa), datos)
        self.assertFalse(CertificadoCalibracion.objects.filter(numero='PRC-001-2026').exists())
        datos.update({'carga2': '200', 'u2': '0.23'})
        self.client.post(self.url(self.prensa), datos)
        cert = CertificadoCalibracion.objects.get(numero='PRC-001-2026')
        self.assertEqual(cert.datos['tabla'], [{'carga_kn': '101', 'u_pct': '0.41'}, {'carga_kn': '200', 'u_pct': '0.23'}])


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class RenderCertificadosTests(TestCase):
    """La pantalla de certificados se dibuja para cada tipo de equipo."""

    def setUp(self):
        from trabajadores.testing import crear_trabajador, rol_con_permisos
        from .models import Equipo
        rol = rol_con_permisos('Editor equipos', 'equipos.ver', 'equipos.editar')
        self.user, _ = crear_trabajador('editor_render', rol, 'Carla Pérez')
        self.equipos = {e.tipo: e for e in Equipo.objects.filter(
            tipo__in=[Equipo.TIPO_TERMOHIGROMETRO, Equipo.TIPO_VERNIER, Equipo.TIPO_PRENSA])}

    def test_cada_tipo_muestra_sus_campos(self):
        from django.urls import reverse
        self.client.force_login(self.user)
        for tipo, marca in [('TMG', 'Temperatura'), ('VER', 'Resolución (mm)'), ('PRC', 'Incertidumbre')]:
            equipo = self.equipos[tipo]
            r = self.client.get(reverse('proyectos:certificados_equipo', args=[equipo.pk]))
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, marca)
            self.assertContains(r, 'cert-pagina')


from . import test_compresion as tc  # noqa: E402  (base con usuarios, probetas y fotos en carpeta temporal)


class IncertidumbrePorProbetaTests(tc.CompresionBase):
    """HU-LIMS-54: la U se calcula al terminar la probeta y se guarda siempre."""

    def setUp(self):
        from datetime import date, timedelta
        super().setUp()
        self.hace_un_dia = (date.today() - timedelta(days=1)).isoformat()

    def cargar_datos_de_prueba(self):
        from io import StringIO
        from django.core.management import call_command
        from django.test import override_settings
        with override_settings(DEBUG=True):
            call_command('cargar_certificados_prueba', stdout=StringIO())

    def terminar(self, **medidas):
        self.client.force_login(self.user_tec)
        self.abrir_sesion()
        self.subir_las_cinco(self.mia)
        datos = {'accion': 'terminar', 'fecha_ensayo': self.hace_un_dia, 'observaciones': '',
                 **tc.TerminarTests.MEDIDAS_P1, **medidas}
        self.client.post(self.url_registro(self.mia), datos)
        from .models import ResultadoEnsayo
        return ResultadoEnsayo.objects.get(detalle=self.mia)

    def test_con_certificados_y_repetibilidad_guarda_la_u(self):
        self.cargar_datos_de_prueba()
        e = self.terminar()
        self.assertTrue(e.terminado)
        self.assertIsNotNone(e.incertidumbre_u)
        self.assertEqual(e.incertidumbre_aviso, '')
        self.assertGreater(e.incertidumbre_u, Decimal('0'))
        self.assertTrue(e.incertidumbre_datos['repetibilidad']['del_laboratorio'])
        self.assertEqual(e.incertidumbre_datos['prensa_certificado'], 'PRUEBA-LIBRO-5160')

    def test_sin_certificados_termina_igual_y_avisa(self):
        e = self.terminar()
        self.assertTrue(e.terminado)
        self.assertIsNone(e.incertidumbre_u)
        self.assertIn('Falta', e.incertidumbre_aviso)

    def test_carga_fuera_de_la_tabla_no_inventa_u(self):
        # E-03, DP-LIMS-29 A: 50 kN está bajo los 101 kN calibrados.
        self.cargar_datos_de_prueba()
        e = self.terminar(carga_kn='50')
        self.assertTrue(e.terminado)
        self.assertIsNone(e.incertidumbre_u)
        self.assertIn('fuera de la tabla', e.incertidumbre_aviso)

    def test_el_informe_solo_imprime_la_u_si_el_cliente_la_pide(self):
        from django.template.loader import render_to_string
        from .informe_editor import datos_informe
        self.cargar_datos_de_prueba()
        e = self.terminar()
        solicitud = e.detalle.solicitud
        for pide, esperado in ((False, False), (True, True)):
            solicitud.pide_incertidumbre = pide
            solicitud.save(update_fields=['pide_incertidumbre'])
            datos = datos_informe(solicitud)
            linea = datos['lineas'][str(e.detalle.pk)]
            html = render_to_string('proyectos/informe_bloques/resultados.html', {'linea': linea, 'datos': datos})
            self.assertEqual('± ' in html, esperado)

    def test_la_nota_de_incertidumbre_sigue_lo_que_pidio_el_cliente(self):
        from .informe_compresion import NOTA_INCERTIDUMBRE_NO, NOTA_INCERTIDUMBRE_SI, notas_informe
        self.assertEqual(notas_informe('x', False)[-1], NOTA_INCERTIDUMBRE_NO)
        self.assertEqual(notas_informe('x', True)[-1], NOTA_INCERTIDUMBRE_SI)

    def test_solo_quien_ve_todo_marca_la_incertidumbre(self):
        from django.urls import reverse
        e = self.terminar()
        solicitud = e.detalle.solicitud
        url = reverse('proyectos:marcar_incertidumbre', args=[solicitud.pk])
        self.client.force_login(self.user_tec)
        self.assertEqual(self.client.post(url, {'pide': '1'}).status_code, 403)
        self.client.force_login(self.user_sup)
        self.assertEqual(self.client.post(url, {'pide': '1'}).status_code, 302)
        solicitud.refresh_from_db()
        self.assertTrue(solicitud.pide_incertidumbre)

    def _revision(self, accion_extra):
        from django.urls import reverse
        if not hasattr(self, 'user_jefe'):
            from trabajadores.testing import crear_trabajador, rol_con_permisos
            rol = rol_con_permisos('Jefe', 'informes.aprobar', 'informes.ver')
            self.user_jefe, _ = crear_trabajador('jefe_u', rol, 'Carla Jefa')
        self.client.force_login(self.user_jefe)
        url = reverse('proyectos:revision_compresion', args=[self.mia.solicitud_id])
        return self.client.post(url, {'accion': 'u_manual', 'detalle_id': self.mia.pk, **accion_extra})

    def test_u_manual_exige_motivo_y_deja_traza(self):
        from .models import CambioResultado
        self.cargar_datos_de_prueba()
        e = self.terminar()
        calculada = e.incertidumbre_u
        self._revision({'valor': '12,50', 'motivo': ''})
        e.refresh_from_db()
        self.assertFalse(e.incertidumbre_manual)
        self.assertEqual(e.incertidumbre_u, calculada)
        self._revision({'valor': '12,50', 'motivo': 'Prensa recalibrada'})
        e.refresh_from_db()
        self.assertTrue(e.incertidumbre_manual)
        self.assertEqual(e.incertidumbre_u, Decimal('12.50'))
        self.assertTrue(CambioResultado.objects.filter(resultado=e, campo='incertidumbre_u').exists())
        # El cálculo automático no pisa el valor manual.
        e.guardar_incertidumbre()
        self.assertEqual(e.incertidumbre_u, Decimal('12.50'))
        # Valor vacío = vuelve al cálculo.
        self._revision({'valor': '', 'motivo': ''})
        e.refresh_from_db()
        self.assertFalse(e.incertidumbre_manual)
        self.assertEqual(e.incertidumbre_u, calculada)

    def test_u_manual_la_pone_solo_quien_aprueba(self):
        from django.urls import reverse
        e = self.terminar()   # queda con la sesión del técnico
        self.client.post(reverse('proyectos:revision_compresion', args=[self.mia.solicitud_id]),
                         {'accion': 'u_manual', 'detalle_id': self.mia.pk, 'valor': '7', 'motivo': 'y'})
        e.refresh_from_db()
        self.assertFalse(e.incertidumbre_manual)

    def test_anexo_for152_muestra_el_presupuesto(self):
        from django.template.loader import render_to_string
        from .informe_editor import datos_informe
        self.cargar_datos_de_prueba()
        e = self.terminar()
        self.assertIn('u_prensa_cal', e.incertidumbre_datos)
        self.assertEqual(e.anexo_incertidumbre['U'], f"{float(e.incertidumbre_u):.2f}".replace('.', ','))
        solicitud = e.detalle.solicitud
        solicitud.pide_incertidumbre = True
        solicitud.save(update_fields=['pide_incertidumbre'])
        datos = datos_informe(solicitud)
        html = render_to_string('proyectos/informe_bloques/resultados.html',
                                {'linea': datos['lineas'][str(e.detalle.pk)], 'datos': datos})
        self.assertIn('ANEXO FOR-152', html)
        solicitud.pide_incertidumbre = False
        solicitud.save(update_fields=['pide_incertidumbre'])
        datos = datos_informe(solicitud)
        html = render_to_string('proyectos/informe_bloques/resultados.html',
                                {'linea': datos['lineas'][str(e.detalle.pk)], 'datos': datos})
        self.assertNotIn('ANEXO FOR-152', html)


class RepetibilidadTests(TestCase):
    """DP-LIMS-22 C: el estudio del técnico y, si no tiene, el del laboratorio."""

    def test_tecnico_con_estudio_propio_y_sin_el(self):
        from trabajadores.testing import crear_trabajador, rol_con_permisos
        from .models import EstudioRepetibilidad
        rol = rol_con_permisos('Técnico', 'ensayos.ver')
        _, con = crear_trabajador('con_estudio', rol, 'Ana')
        _, sin = crear_trabajador('sin_estudio', rol, 'Luis')
        lab = EstudioRepetibilidad.objects.create(sigma_kgcm2=Decimal('4.8643'), vigente_desde=D(2026, 1, 1))
        propio = EstudioRepetibilidad.objects.create(tecnico=con, sigma_kgcm2=Decimal('3.0000'), vigente_desde=D(2026, 1, 1))
        self.assertEqual(EstudioRepetibilidad.vigente_para(con, D(2026, 6, 1)), (propio, False))
        self.assertEqual(EstudioRepetibilidad.vigente_para(sin, D(2026, 6, 1)), (lab, True))
        self.assertEqual(EstudioRepetibilidad.vigente_para(sin, D(2025, 6, 1)), (None, None))

    def test_u_rep_es_sigma_entre_raiz_de_tres(self):
        from .models import EstudioRepetibilidad
        e = EstudioRepetibilidad(sigma_kgcm2=Decimal('4.8643'))
        self.assertAlmostEqual(e.u_rep_kgcm2, 2.8084, places=3)


class PantallaRepetibilidadTests(tc.CompresionBase):
    def test_lista_y_alta_de_estudio(self):
        from datetime import date
        from django.urls import reverse
        from .models import EstudioRepetibilidad
        url = reverse('proyectos:repetibilidad')
        self.client.force_login(self.user_tec)
        self.assertIn(self.client.get(url).status_code, (200, 403))
        from trabajadores.testing import crear_trabajador, rol_con_permisos
        rol = rol_con_permisos('Editor equipos', 'equipos.ver', 'equipos.editar')
        user, _ = crear_trabajador('editor_rep', rol, 'Carla Pérez')
        self.client.force_login(user)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        r = self.client.post(url, {'tecnico': '', 'sigma_kgcm2': '4.8643', 'referencia': 'IC-1',
                                   'vigente_desde': date.today().isoformat(), 'vigente_hasta': ''})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(EstudioRepetibilidad.objects.filter(tecnico__isnull=True, referencia='IC-1').exists())
        r = self.client.post(url, {'tecnico': '', 'sigma_kgcm2': '-1', 'vigente_desde': date.today().isoformat()})
        self.assertEqual(r.status_code, 200)
