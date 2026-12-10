"""Programa del día, medidas y Mis ensayos en la app (api/programa.py, HU-APP-30 a 32): lo mismo que escritorio."""
from datetime import timedelta
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from proyectos.models import CambioResultado, MuestraDetalle, ResultadoEnsayo
from proyectos.test_programa import ProgramaBase


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class BaseApi(ProgramaBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()

    def como(self, u):
        self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(u).access_token}')
        return self.api

    def url(self, n, *a):
        return reverse(f'api:{n}', args=a)

    def hoja(self, fecha=None):
        return self.url('lims_programa_cliente', (fecha or self.ayer).isoformat(), self.cliente.pk)

    def medidas(self, fecha=None):
        return self.url('lims_programa_medidas', (fecha or self.ayer).isoformat(), self.cliente.pk)


class ProgramaDiaApiTests(BaseApi):
    def test_igual_que_escritorio_una_hoja_por_cliente(self):
        otra = self.segunda_recepcion(7, self.ayer - timedelta(days=7))
        d = self.como(self.user_sup).get(self.url('lims_programa_dia'), {'fecha': self.ayer.isoformat()}).json()
        self.assertEqual(len(d['grupos']), 1)
        g = d['grupos'][0]
        self.assertEqual((g['total'], g['edades'], len(g['solicitudes'])), (3, [7, 28], 2))
        self.assertEqual(g['nombre'], 'Constructora Secreta SAC')
        self.assertEqual((d['anterior'], d['es_hoy']), ((self.ayer - timedelta(days=1)).isoformat(), False))
        self.assertNotIn(otra.muestra.codigo_laboratorio, str(d['sin_fecha']))

    def test_hoy_suma_atrasadas_y_sin_fecha(self):
        MuestraDetalle.objects.filter(pk=self.ajena.muestra_id).update(fecha_fabricacion=None)
        d = self.como(self.user_sup).get(self.url('lims_programa_dia')).json()
        self.assertTrue(d['es_hoy'])
        self.assertEqual(d['atrasadas'], 1)
        self.assertEqual(d['sin_fecha_total'], 1)

    def test_tecnico_solo_lo_suyo_con_codigo_confidencial(self):
        d = self.como(self.user_tec).get(self.url('lims_programa_dia'), {'fecha': self.ayer.isoformat()}).json()
        self.assertEqual(d['grupos'][0]['nombre'], 'CLI-0099')
        self.assertEqual(d['total'], 1)
        self.assertNotIn('Constructora Secreta', str(d))
        self.assertNotIn('20123456789', str(d))

    def test_sin_permiso(self):
        self.assertEqual(self.como(self.user_com).get(self.url('lims_programa_dia')).status_code, 403)
        self.api.credentials()
        self.assertEqual(self.api.get(self.url('lims_programa_dia')).status_code, 401)


class HojaApiTests(BaseApi):
    def test_hoja_con_los_datos_de_escritorio(self):
        d = self.como(self.user_sup).get(self.hoja()).json()
        self.assertEqual({l['id'] for l in d['lineas']}, {self.mia.pk, self.ajena.pk})
        linea = next(l for l in d['lineas'] if l['id'] == self.mia.pk)
        self.assertEqual((linea['fc_diseno'], linea['edad_dias'], linea['estado']), ('420', 28, 'por_medir'))
        self.assertEqual(linea['estado_texto'], 'Por medir')
        self.assertEqual(d['revision'][0]['codigo'], 'SOL-2026-0001')
        self.assertEqual({s['tecnico'] for s in d['sesiones']}, {'Ana Ruiz', 'Luis Díaz'})

    def test_hoy_atrasadas_primero_y_vacia_404(self):
        d = self.como(self.user_sup).get(self.hoja(self.hoy)).json()
        self.assertTrue(all(l['atrasada'] for l in d['lineas']))
        self.assertEqual(self.como(self.user_sup).get(self.hoja(self.hoy + timedelta(days=5))).status_code, 404)

    def test_el_tecnico_no_ve_revision_ni_nombre(self):
        d = self.como(self.user_tec).get(self.hoja()).json()
        self.assertEqual(d['revision'], [])
        self.assertEqual(d['nombre'], 'CLI-0099')
        self.assertEqual([l['id'] for l in d['lineas']], [self.mia.pk])


class MedidasApiTests(BaseApi):
    def valores(self, *detalles, masa='3914'):
        return {str(d.pk): {'masa_g': masa, 'd1': '102,1', 'd2': '101.8', 'l1': '205.3', 'l2': '205.2', 'l3': '205.4'}
                for d in detalles}

    def test_formulario(self):
        d = self.como(self.user_sup).get(self.medidas()).json()
        self.assertEqual([c['campo'] for c in d['campos']], ['masa_g', 'd1', 'd2', 'l1', 'l2', 'l3'])
        self.assertEqual(d['fecha_ensayo'], self.ayer.isoformat())
        self.assertEqual(len(d['filas']), 2)

    def test_guardar_de_varias_solicitudes_con_trazabilidad(self):
        otra = self.segunda_recepcion(7, self.ayer - timedelta(days=7))
        api = self.como(self.user_sup)
        r = api.post(self.medidas(), {'fecha_ensayo': self.ayer.isoformat(), 'valores': self.valores(self.mia, otra)},
                     format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['guardadas'], 2)
        for d in (self.mia, otra):
            e = ResultadoEnsayo.objects.get(detalle=d)
            self.assertEqual((e.masa_g, e.d1, e.fecha_ensayo), (Decimal('3914'), Decimal('102.1'), self.ayer))
            self.assertEqual(d.solicitud.__class__.objects.get(pk=d.solicitud_id).estado, 'proceso')
        api.post(self.medidas(), {'fecha_ensayo': self.ayer.isoformat(), 'valores': self.valores(self.mia, masa='3920')},
                 format='json')
        self.assertIn('3920', CambioResultado.objects.filter(resultado__detalle=self.mia, campo='masa_g').last().nuevo)
        self.assertEqual(next(l for l in api.get(self.hoja()).json()['lineas'] if l['id'] == self.mia.pk)['estado'],
                         'medida')

    def test_guardar_valida_todo_o_nada(self):
        valores = self.valores(self.mia)
        valores[str(self.mia.pk)]['d1'] = '1021'
        r = self.como(self.user_sup).post(self.medidas(), {'fecha_ensayo': self.ayer.isoformat(), 'valores': valores},
                                          format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('debe estar entre', r.json()['errores'][0])
        self.assertFalse(ResultadoEnsayo.objects.filter(detalle=self.mia).exists())
        futura = (self.hoy + timedelta(days=1)).isoformat()
        r = self.como(self.user_sup).post(self.medidas(), {'fecha_ensayo': futura, 'valores': self.valores(self.mia)},
                                          format='json')
        self.assertEqual(r.json()['errores'], ['La fecha de ensayo no puede ser futura.'])

    def test_autoguardar_salta_lo_invalido_y_no_crea_vacios(self):
        api = self.como(self.user_sup)
        r = api.post(self.medidas(), {'autoguardar': True, 'fecha_ensayo': self.ayer.isoformat(),
                                      'valores': {str(self.mia.pk): {'masa_g': '3914', 'd1': 'abc'},
                                                  str(self.ajena.pk): {'masa_g': ''}}}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()['omitidos']), 1)
        self.assertEqual(ResultadoEnsayo.objects.get(detalle=self.mia).masa_g, Decimal('3914'))
        self.assertFalse(ResultadoEnsayo.objects.filter(detalle=self.ajena).exists())

    def test_tecnico_solo_mide_lo_suyo_y_sin_registrar_no_entra(self):
        d = self.como(self.user_tec).get(self.medidas()).json()
        self.assertEqual([f['id'] for f in d['filas']], [self.mia.pk])
        self.como(self.user_tec).post(self.medidas(), {'autoguardar': True, 'valores': self.valores(self.ajena)},
                                      format='json')
        self.assertFalse(ResultadoEnsayo.objects.filter(detalle=self.ajena).exists())
        self.assertEqual(self.como(self.user_com).get(self.medidas()).status_code, 403)


class MisEnsayosApiTests(BaseApi):
    def test_pendientes_y_terminados_como_escritorio(self):
        ResultadoEnsayo.objects.create(detalle=self.mia, plantilla=ResultadoEnsayo.PLANTILLA_COMPRESION, masa_g=3900)
        d = self.como(self.user_tec).get(self.url('lims_mis_ensayos')).json()
        self.assertEqual((d['n_pendientes'], d['n_terminados'], d['n_en_curso']), (2, 0, 1))
        fila = next(f for f in d['resultados'] if f['id'] == self.mia.pk)
        self.assertEqual((fila['estado'], fila['estado_texto']), ('en_curso', 'En curso · Continuar'))
        self.assertEqual(fila['ensayo'], 'Compresión de probeta')
        self.assertEqual(fila['fotos_total'], 6)
        self.assertNotIn(self.ajena.pk, [f['id'] for f in d['resultados']])
        ResultadoEnsayo.objects.filter(detalle=self.mia).update(estado=ResultadoEnsayo.ESTADO_TERMINADO)
        t = self.como(self.user_tec).get(self.url('lims_mis_ensayos'), {'vista': 'terminados'}).json()
        self.assertEqual([f['estado'] for f in t['resultados']], ['terminado'])

    def test_sin_registrar_no_entra(self):
        self.assertEqual(self.como(self.user_com).get(self.url('lims_mis_ensayos')).status_code, 403)
