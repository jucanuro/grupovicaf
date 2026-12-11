"""Registro de la probeta en la app (api/registro.py, Entrega B): pasa por las mismas funciones de escritorio."""
from datetime import date, timedelta
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from proyectos.models import CambioResultado, Equipo, FotoEnsayo, ResultadoEnsayo, SesionEnsayo
from proyectos.test_compresion import FOTOS_TMP, CompresionBase, jpeg


@override_settings(ENSAYOS_FOTOS_DIR=FOTOS_TMP, ROOT_URLCONF='grupovicaf.urls_lab')
class BaseRegistro(CompresionBase):
    MEDIDAS = {
        'masa_g': '3914', 'd1': '102.12', 'd2': '101.82',
        'l1': '205.32', 'l2': '205.26', 'l3': '205.48', 'carga_kn': '497.32', 'tipo_fractura': '3',
        'verif_perpendicularidad': '1', 'verif_planitud': '1',
    }

    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.ayer = (date.today() - timedelta(days=1)).isoformat()

    def como(self, u):
        self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(u).access_token}')
        return self.api

    def url(self, n, *a):
        return reverse(f'api:{n}', args=a)

    def post(self, datos, detalle=None, user=None):
        return self.como(user or self.user_tec).post(self.url('lims_registro', (detalle or self.mia).pk), datos)

    def datos_sesion(self, **extra):
        datos = {'fecha': self.ayer, 'temperatura_inicial': '22.5', 'humedad_inicial': '51', 'neopreno_usos': '59-60'}
        for campo, tipo in SesionEnsayo.EQUIPOS + SesionEnsayo.ACCESORIOS:
            datos[campo] = Equipo.objects.filter(tipo=tipo).first().pk
        for clave, _, _, esperado in SesionEnsayo.COMPROBACION:
            datos['comp_' + clave] = '1' if esperado else '0'
        datos.update(extra)
        return datos

    def subir_seis(self, detalle=None, user=None):
        api = self.como(user or self.user_tec)
        for tipo in FotoEnsayo.TIPOS_COMPRESION:
            ancho, alto = FotoEnsayo.PROPORCIONES[tipo]
            r = api.post(self.url('lims_registro_foto', (detalle or self.mia).pk, tipo),
                         {'foto': jpeg(ancho * 100, alto * 100)}, format='multipart')
            self.assertEqual(r.status_code, 200, r.content)


class EstadoTests(BaseRegistro):
    def test_estado_como_la_pantalla(self):
        d = self.como(self.user_tec).get(self.url('lims_registro', self.mia.pk)).json()
        self.assertTrue(d['es_compresion'])
        self.assertEqual([f['tipo'] for f in d['fotos']], FotoEnsayo.ORDEN_TOMA)
        self.assertEqual(d['muestra']['fc_diseno'], '420.00')
        self.assertIsNone(d['sesion'])
        self.assertEqual(d['opciones']['fracturas'], [1, 2, 3, 4, 5, 6])
        self.assertNotIn('Constructora Secreta', str(d))

    def test_linea_ajena_404_y_sin_permiso_403(self):
        self.assertEqual(self.como(self.user_tec).get(self.url('lims_registro', self.ajena.pk)).status_code, 404)
        self.assertEqual(self.como(self.user_com).get(self.url('lims_registro', self.mia.pk)).status_code, 403)


class GuardarTests(BaseRegistro):
    def test_autoguardar_tolerante_con_calculo_del_servidor(self):
        r = self.post({'accion': 'autoguardar', 'fecha_ensayo': self.ayer, **self.MEDIDAS, 'd2': 'abc'})
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual(len(d['omitidos']), 1)
        e = ResultadoEnsayo.objects.get(detalle=self.mia)
        self.assertEqual((e.masa_g, e.d2), (Decimal('3914'), None))
        # Con todo, el servidor calcula como la hoja del laboratorio.
        d = self.post({'accion': 'autoguardar', 'fecha_ensayo': self.ayer, **self.MEDIDAS}).json()
        e = ResultadoEnsayo.objects.get(detalle=self.mia)
        self.assertEqual(d['registro']['resultado']['resistencia_kgcm2'], str(e.calcular().resistencia_kgcm2))
        self.assertTrue(d['registro']['verificacion_diametro']['cumple'])

    def test_guardar_valida_y_corrige_con_trazabilidad(self):
        r = self.post({'accion': 'guardar', 'fecha_ensayo': self.ayer, **self.MEDIDAS, 'd1': '1021'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('debe estar entre', r.json()['detail'])
        self.assertEqual(self.post({'accion': 'guardar', 'fecha_ensayo': self.ayer, **self.MEDIDAS}).status_code, 200)
        self.post({'accion': 'guardar', 'fecha_ensayo': self.ayer, **self.MEDIDAS, 'masa_g': '3920'})
        self.assertTrue(CambioResultado.objects.filter(resultado__detalle=self.mia, campo='masa_g').exists())

    def test_datos_del_cliente_y_fc_en_mpa(self):
        self.post({'accion': 'guardar', 'fecha_ensayo': self.ayer, 'muestra-fc_diseno': '21', 'muestra-fc_unidad': 'mpa',
                   'muestra-fecha_fabricacion': (date.today() - timedelta(days=29)).isoformat(),
                   'muestra-edad_ensayo_dias': '28', 'muestra-codigo_cliente': 'P-1',
                   'muestra-elemento_estructural': 'Losa'})
        self.mia.muestra.refresh_from_db()
        self.assertEqual(str(self.mia.muestra.fc_diseno), '214.14')


class TerminarTests(BaseRegistro):
    def test_flujo_completo_sesion_fotos_y_terminar(self):
        api = self.como(self.user_tec)
        # Sin sesión no termina, igual que escritorio.
        self.subir_seis()
        r = self.post({'accion': 'terminar', 'fecha_ensayo': self.ayer, **self.MEDIDAS})
        self.assertEqual(r.status_code, 400)
        self.assertIn('Abre primero tu sesión', r.json()['detail'])
        # La sesión con un equipo que no pasa la comprobación no se abre.
        malo = self.datos_sesion(comp_prensa_fugas='1')
        r = api.post(self.url('lims_sesion_abrir'), malo)
        self.assertEqual(r.status_code, 400)
        self.assertIn('no pasa la comprobación', r.json()['detail'])
        r = api.post(self.url('lims_sesion_abrir'), self.datos_sesion())
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNotNone(api.get(self.url('lims_sesion')).json()['sesion'])
        r = self.post({'accion': 'terminar', 'fecha_ensayo': self.ayer, **self.MEDIDAS})
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertTrue(d['terminado'])
        self.assertIn('terminada', d['mensaje'])
        e = ResultadoEnsayo.objects.get(detalle=self.mia)
        self.assertEqual((e.estado, e.tecnico, e.sesion.tecnico), (ResultadoEnsayo.ESTADO_TERMINADO, self.tecnico, self.tecnico))
        # Terminado: ya no se modifica.
        r = self.post({'accion': 'guardar', 'fecha_ensayo': self.ayer, **self.MEDIDAS, 'masa_g': '3999'})
        self.assertEqual(r.status_code, 400)
        r = api.post(self.url('lims_sesion_cerrar'), {'temperatura_final': '23', 'humedad_final': '50'})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn('Sesión cerrada con 1 probeta', r.json()['mensaje'])

    def test_fecha_distinta_a_la_sesion(self):
        api = self.como(self.user_tec)
        api.post(self.url('lims_sesion_abrir'), self.datos_sesion())
        self.subir_seis()
        hoy = date.today().isoformat()
        r = self.post({'accion': 'terminar', 'fecha_ensayo': hoy, **self.MEDIDAS})
        self.assertEqual(r.status_code, 400)
        self.assertIn('no coincide con la de tu sesión', r.json()['detail'])

    def test_supervisor_registra_a_nombre_del_tecnico(self):
        sup = self.como(self.user_sup)
        r = sup.post(self.url('lims_sesion_abrir') + f'?tecnico={self.tecnico.pk}', self.datos_sesion())
        self.assertEqual(r.status_code, 200, r.content)
        self.subir_seis(user=self.user_sup)
        r = self.post({'accion': 'terminar', 'fecha_ensayo': self.ayer, **self.MEDIDAS}, user=self.user_sup)
        self.assertEqual(r.status_code, 200, r.content)
        e = ResultadoEnsayo.objects.get(detalle=self.mia)
        self.assertEqual(e.tecnico, self.tecnico)
        self.assertEqual(e.registrado_por.user, self.user_sup)


class FotosTests(BaseRegistro):
    def test_sube_recorta_y_sirve_solo_a_quien_ve_la_linea(self):
        r = self.como(self.user_tec).post(self.url('lims_registro_foto', self.mia.pk, 'carga'),
                                          {'foto': jpeg(2000, 1000)}, format='multipart')
        self.assertEqual(r.status_code, 200, r.content)
        foto_id = next(f['foto_id'] for f in r.json()['registro']['fotos'] if f['tipo'] == 'carga')
        self.assertIsNotNone(foto_id)
        g = self.como(self.user_tec).get(self.url('lims_foto', foto_id))
        self.assertEqual((g.status_code, g['Content-Type']), (200, 'image/jpeg'))
        self.assertEqual(self.como(self.user_otro).get(self.url('lims_foto', foto_id)).status_code, 404)
        # Reemplazarla queda en la trazabilidad.
        self.como(self.user_tec).post(self.url('lims_registro_foto', self.mia.pk, 'carga'),
                                      {'foto': jpeg(2000, 1000)}, format='multipart')
        self.assertTrue(CambioResultado.objects.filter(resultado__detalle=self.mia).exists())
        self.assertEqual(self.como(self.user_tec).post(self.url('lims_registro_foto', self.ajena.pk, 'carga'),
                                                       {'foto': jpeg(200, 100)}, format='multipart').status_code, 404)


class ResultadosSolicitudTests(BaseRegistro):
    """La pantalla «Resultados de la solicitud» de escritorio, en la app (pasos, líneas, sesión, medir y pesar)."""

    def test_pasos_lineas_y_sesion_como_escritorio(self):
        r = self.como(self.user_tec).get(self.url('lims_solicitud_resultados', self.mia.solicitud_id))
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual([p['titulo'] for p in d['pasos']], ['Iniciar', 'Registrar resultados', 'Revisión', 'Informe'])
        linea = next(x for x in d['lineas'] if x['id'] == self.mia.pk)
        self.assertEqual((linea['estado'], linea['empezado'], linea['fotos_total']), ('Sin empezar', False, 6))
        self.assertEqual(len(d['sesiones']), 1)
        self.assertIsNone(d['sesiones'][0]['sesion'])
        self.assertNotIn('Constructora Secreta', str(d['lineas']))
        # El otro técnico solo ve su línea; sin permiso de ensayos, 403.
        otro = self.como(self.user_otro).get(self.url('lims_solicitud_resultados', self.mia.solicitud_id)).json()
        self.assertNotIn(self.mia.pk, [x['id'] for x in otro['lineas']])
        self.assertEqual(self.como(self.user_com).get(
            self.url('lims_solicitud_resultados', self.mia.solicitud_id)).status_code, 403)

    def test_medir_y_pesar_todas_de_la_solicitud(self):
        url = self.url('lims_solicitud_medidas', self.mia.solicitud_id)
        d = self.como(self.user_tec).get(url).json()
        self.assertIn(self.mia.pk, [f['id'] for f in d['filas']])
        r = self.como(self.user_tec).post(url, {'autoguardar': True, 'fecha_ensayo': self.ayer,
                                                'valores': {str(self.mia.pk): {'masa_g': '3914'}}}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(ResultadoEnsayo.objects.get(detalle=self.mia).masa_g, Decimal('3914'))
