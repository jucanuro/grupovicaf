"""Pruebas de muestras en la app (api/muestras.py, HU-APP-15 a 19): mismas reglas y permisos que la web."""
import json
from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from clientes.models import Cliente
from proyectos.models import (
    DetalleSolicitudEnsayo, MuestraDetalle, Proyecto, RecepcionMuestra, SolicitudEnsayo, TipoMuestra, UnidadMedida,
)
from servicios.models import Cotizacion, CotizacionDetalle, CotizacionGrupo, Servicio
from trabajadores.models import TrabajadorProfile
from trabajadores.testing import crear_trabajador, rol_con_permisos


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class BaseMuestras(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cliente = Cliente.objects.create(ruc='20666666666', razon_social='Constructora Andes SAC',
                                             codigo_confidencial='CONF-99', celular_contacto='976543210')
        cls.cot = Cotizacion.objects.create(
            numero_oferta='VCF-OTE-2026-552', cliente=cls.cliente, estado='Aceptada', asunto_servicio='x',
            persona_contacto='X', correo_contacto='x@x.invalid', telefono_contacto='1',
        )
        cls.proyecto = Proyecto.objects.create(nombre_proyecto='Baños del Inca', codigo_proyecto='PRY-041',
                                               cliente=cls.cliente, cotizacion=cls.cot)
        otra = Cotizacion.objects.create(
            numero_oferta='VCF-OTE-2026-100', cliente=cls.cliente, estado='Aceptada', asunto_servicio='x',
            persona_contacto='X', correo_contacto='x@x.invalid', telefono_contacto='1',
        )
        cls.cerrado = Proyecto.objects.create(nombre_proyecto='Cerrado', codigo_proyecto='PRY-001', cliente=cls.cliente,
                                              cotizacion=otra, estado='FINALIZADO')
        cls.tipo = TipoMuestra.objects.create(nombre='Suelo', sigla='SU')
        cls.unidad = UnidadMedida.objects.get_or_create(codigo='SACO', defaults={'nombre': 'Saco'})[0]
        cls.recep, _ = crear_trabajador('recep', rol_con_permisos('Recepción', 'muestras.ver', 'muestras.crear',
                                                                  'muestras.editar'), 'Raquel Cueva')
        cls.jefe, _ = crear_trabajador('jefe', rol_con_permisos('Jefe', 'muestras.ver', 'muestras.crear', 'muestras.editar',
                                                                  'muestras.exceder'))
        cls.lector, _ = crear_trabajador('lector', rol_con_permisos('Lector', 'muestras.ver'))
        cls.sin, _ = crear_trabajador('sin', rol_con_permisos('Sin', 'correo.ver'))

    def setUp(self):
        self.api = APIClient()

    def como(self, u):
        self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(u).access_token}')
        return self.api

    def url(self, n, *a):
        return reverse(f'api:{n}', args=a)

    def recepcion(self, n=2, cuando=None, **kw):
        r = RecepcionMuestra.objects.create(cotizacion=self.cot, procedencia=kw.get('procedencia', 'CANTERA'),
                                            responsable_cliente='JOSÉ', telefono='976', responsable_recepcion=self.recep,
                                            fecha_recepcion=cuando or timezone.now())
        for i in range(n):
            MuestraDetalle.objects.create(recepcion=r, tipo_muestra=self.tipo, nro_item=i + 1, descripcion=f'M{i}',
                                          masa_aprox=Decimal('1.5'), cantidad=1)
        return r

    def en_solicitud(self, muestra, estado):
        servicio = Servicio.objects.get_or_create(codigo_facturacion='S1', defaults={'nombre': 'Proctor',
                                                                                     'precio_base': Decimal('1')})[0]
        grupo = CotizacionGrupo.objects.get_or_create(cotizacion=self.cot, nombre_grupo='G')[0]
        det = CotizacionDetalle.objects.create(grupo=grupo, servicio=servicio, descripcion_especifica='P',
                                               precio_unitario=Decimal('1'))
        # Una solicitud por recepción (como en el LIMS).
        sol = SolicitudEnsayo.objects.get_or_create(recepcion=muestra.recepcion, defaults=dict(
            codigo_solicitud=f'SOL-{muestra.recepcion_id}', cotizacion=self.cot, estado=estado,
            fecha_solicitud=timezone.localdate(), fecha_entrega_programada=timezone.localdate(),
            elaborado_por=TrabajadorProfile.objects.get(user=self.recep),
        ))[0]
        DetalleSolicitudEnsayo.objects.create(solicitud=sol, muestra=muestra, servicio_cotizado=det,
                                              descripcion_ensayo='P', norma='ASTM',
                                              fecha_entrega_programada=timezone.localdate())

    def cuerpo(self, **kw):
        d = {'proyecto_id': self.proyecto.pk, 'responsable_cliente': 'josé vásquez', 'telefono': '976543210',
             'procedencia': 'obra baños del inca',
             'muestras': [{'tipo_muestra_id': self.tipo.pk, 'cantidad': 2, 'unidad_medida_id': self.unidad.pk,
                           'masa': '12.5', 'descripcion': 'Calicata C-1'},
                          {'tipo_muestra_id': self.tipo.pk, 'cantidad': 1, 'masa': '0', 'observaciones': 'húmeda'}]}
        d.update(kw)
        return d


class VerTests(BaseMuestras):
    def test_permisos(self):
        self.assertEqual(self.api.get(self.url('lims_recepciones')).status_code, 401)
        self.assertEqual(self.como(self.sin).get(self.url('lims_recepciones')).status_code, 403)
        self.assertEqual(self.como(self.sin).get(self.url('lims_catalogos_muestras')).status_code, 403)
        TrabajadorProfile.objects.filter(user=self.lector).update(debe_cambiar_clave=True)
        self.assertEqual(self.como(self.lector).get(self.url('lims_recepciones')).status_code, 403)

    def test_lista_paginada_con_estado_y_sin_datos_prohibidos(self):
        for i in range(22):
            self.recepcion(1, cuando=timezone.now() - timedelta(minutes=i))
        d = self.como(self.lector).get(self.url('lims_recepciones')).json()
        self.assertEqual((d['total'], len(d['resultados']), d['hay_mas'], d['puede_crear']), (22, 20, True, False))
        fila = d['resultados'][0]
        self.assertEqual(fila['cliente'], 'Constructora Andes SAC')
        self.assertEqual(fila['proyecto']['codigo'], 'PRY-041')
        self.assertEqual((fila['muestras'], fila['estado']), (1, 'sin_solicitud'))
        texto = json.dumps(d)
        for prohibido in ('20666666666', 'CONF-99', '"ruc"', 'monto', 'voucher'):
            self.assertNotIn(prohibido, texto)
        self.assertEqual(len(self.como(self.lector).get(self.url('lims_recepciones'), {'pagina': 2}).json()['resultados']), 2)

    def test_busqueda_y_filtros(self):
        vieja = self.recepcion(1, cuando=timezone.now() - timedelta(days=20), procedencia='LA PACCHA')
        nueva = self.recepcion(2)
        self.en_solicitud(nueva.muestras.first(), 'proceso')
        self.en_solicitud(nueva.muestras.last(), 'proceso')
        api = self.como(self.lector)
        ids = lambda **p: [r['id'] for r in api.get(self.url('lims_recepciones'), p).json()['resultados']]  # noqa: E731
        self.assertEqual(ids(q='paccha'), [vieja.pk])
        self.assertEqual(ids(q=f'#{nueva.pk}'), [nueva.pk])
        self.assertEqual(ids(q=nueva.muestras.first().codigo_laboratorio), [nueva.pk])
        self.assertEqual(ids(filtro='hoy'), [nueva.pk])
        self.assertEqual(ids(filtro='sin_solicitud'), [vieja.pk])
        fila = api.get(self.url('lims_recepciones'), {'filtro': 'hoy'}).json()['resultados'][0]
        self.assertEqual(fila['estado'], 'proceso')

    def test_detalle_con_estado_por_muestra(self):
        r = self.recepcion(2)
        self.en_solicitud(r.muestras.first(), 'finalizado')
        d = self.como(self.lector).get(self.url('lims_recepcion', r.pk)).json()
        self.assertEqual([m['estado'] for m in d['muestras']], ['finalizado', 'sin_solicitud'])
        self.assertTrue(d['muestras'][0]['codigo_laboratorio'].startswith('V-M-'))
        self.assertEqual((d['responsable_recepcion'], d['puede_editar']), ('recep', False))
        self.assertEqual(self.como(self.lector).get(self.url('lims_recepcion', 9999)).status_code, 404)

    def test_consultas_fijas_en_la_lista(self):
        self.recepcion(1)
        api = self.como(self.lector)
        api.get(self.url('lims_recepciones'))
        with CaptureQueriesContext(connection) as pocas:
            api.get(self.url('lims_recepciones'))
        for _ in range(5):
            r = self.recepcion(3)
            self.en_solicitud(r.muestras.first(), 'pendiente')
        with CaptureQueriesContext(connection) as muchas:
            api.get(self.url('lims_recepciones'))
        self.assertEqual(len(pocas), len(muchas))

    def test_catalogos_y_proyectos(self):
        d = self.como(self.recep).get(self.url('lims_catalogos_muestras')).json()
        self.assertEqual(d['tipos'][0]['sigla'], 'SU')
        self.assertEqual(d['tipos'][0]['prefijo'], f'V-M-{timezone.now().year}-SU-')  # el ID de laboratorio por adelantado
        self.assertGreaterEqual(d['tipos'][0]['siguiente'], 1)
        proyectos = self.como(self.recep).get(self.url('lims_proyectos_recepcion')).json()
        self.assertEqual([p['codigo'] for p in proyectos], ['PRY-041'])  # el finalizado no sale
        self.assertEqual(self.como(self.lector).get(self.url('lims_proyectos_recepcion')).status_code, 403)


class RegistrarTests(BaseMuestras):
    def test_crear_como_la_web(self):
        r = self.como(self.recep).post(self.url('lims_recepciones'), self.cuerpo(), format='json')
        self.assertEqual(r.status_code, 201, r.content)
        d = r.json()
        rec = RecepcionMuestra.objects.get(pk=d['id'])
        self.assertEqual((rec.procedencia, rec.responsable_cliente), ('OBRA BAÑOS DEL INCA', 'JOSÉ VÁSQUEZ'))
        self.assertEqual(rec.responsable_recepcion, self.recep)
        self.assertEqual([m['item'] for m in d['muestras']], [1, 2])
        self.assertEqual(d['muestras'][0]['unidad']['codigo'], 'SACO')
        self.assertEqual(d['muestras'][1]['masa'], '0.00')
        self.assertTrue(all(m['codigo_laboratorio'].startswith('V-M-') for m in d['muestras']))

    def test_validaciones(self):
        api = self.como(self.recep)
        r = api.post(self.url('lims_recepciones'), self.cuerpo(muestras=[]), format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('muestras', r.json())
        r = api.post(self.url('lims_recepciones'), self.cuerpo(responsable_cliente=''), format='json')
        self.assertEqual(r.json()['responsable_cliente'], ['Escribe quién entrega las muestras.'])
        r = api.post(self.url('lims_recepciones'), self.cuerpo(procedencia=''), format='json')
        self.assertEqual(r.json()['procedencia'], ['Escribe la procedencia o la obra.'])
        malo = self.cuerpo()
        malo['muestras'][0]['cantidad'] = 0
        self.assertEqual(api.post(self.url('lims_recepciones'), malo, format='json').status_code, 400)
        r = api.post(self.url('lims_recepciones'), self.cuerpo(proyecto_id=self.cerrado.pk), format='json')
        self.assertIn('proyecto_id', r.json())
        self.assertEqual(RecepcionMuestra.objects.count(), 0)
        self.assertEqual(self.como(self.lector).post(self.url('lims_recepciones'), self.cuerpo(), format='json').status_code,
                         403)

    def test_nuevo_tipo_de_muestra_como_la_web(self):
        api = self.como(self.recep)
        r = api.post(self.url('lims_tipo_muestra_crear'), {'nombre': 'Roca', 'sigla': 'ro'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()['sigla'], r.json()['siguiente']), ('RO', 1))
        self.assertTrue(TipoMuestra.objects.filter(sigla='RO', nombre='Roca').exists())
        # la misma sigla con otro nombre se rechaza con el aviso de la web
        r = api.post(self.url('lims_tipo_muestra_crear'), {'nombre': 'Otra cosa', 'sigla': 'RO'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('ya la usa', r.json()['detail'])
        self.assertEqual(self.como(self.lector).post(self.url('lims_tipo_muestra_crear'),
                                                      {'nombre': 'X1', 'sigla': 'X'}, format='json').status_code, 403)

    def test_tope_de_muestras_de_la_cotizacion(self):
        """Si la cotización prevé 2, la tercera exige autorización (permiso + motivo) y queda en la bitácora."""
        from django.contrib.admin.models import LogEntry
        Proyecto.objects.filter(pk=self.proyecto.pk).update(numero_muestras=2)
        url = self.url('lims_recepciones')
        tres = self.cuerpo()
        tres['muestras'].append({'tipo_muestra_id': self.tipo.pk, 'cantidad': 1, 'masa': '1'})
        # Quien solo recibe: bloqueado, no se guarda nada.
        r = self.como(self.recep).post(url, tres, format='json')
        self.assertEqual((r.status_code, r.json()['codigo']), (409, 'excede_bloqueado'))
        self.assertEqual((r.json()['previstas'], r.json()['nuevas']), (2, 3))
        self.assertEqual(RecepcionMuestra.objects.count(), 0)
        # Con permiso pero sin motivo: pide confirmar.
        r = self.como(self.jefe).post(url, tres, format='json')
        self.assertEqual((r.status_code, r.json()['codigo']), (409, 'excede_autorizable'))
        self.assertEqual(RecepcionMuestra.objects.count(), 0)
        # Con permiso y motivo: pasa y queda anotado.
        r = self.como(self.jefe).post(url, {**tres, 'motivo_exceso': 'El cliente trajo una calicata más'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertIn('calicata más', LogEntry.objects.latest('id').change_message)
        # Dentro del tope no pide nada (2 previstas: ya hay 3 registradas, ahora cualquier nueva se pasa).
        self.assertEqual(self.como(self.recep).post(
            self.url('lims_recepcion_muestras', r.json()['id']), {'muestras': self.cuerpo()['muestras'][:1]},
            format='json').status_code, 409)

    def test_sin_previstas_no_hay_tope(self):
        self.assertEqual(self.como(self.recep).post(self.url('lims_recepciones'), self.cuerpo(), format='json').status_code, 201)

    def test_misma_clave_no_duplica(self):
        api = self.como(self.recep)
        a = api.post(self.url('lims_recepciones'), self.cuerpo(clave='uuid-1'), format='json').json()
        b = api.post(self.url('lims_recepciones'), self.cuerpo(clave='uuid-1'), format='json').json()
        self.assertEqual(a['id'], b['id'])
        self.assertEqual(RecepcionMuestra.objects.count(), 1)

    def test_agregar_a_continuacion(self):
        r = self.recepcion(2)
        cuerpo = {'muestras': [{'tipo_muestra_id': self.tipo.pk, 'cantidad': 1, 'masa': '3'}], 'clave': 'k'}
        d = self.como(self.recep).post(self.url('lims_recepcion_muestras', r.pk), cuerpo, format='json').json()
        self.assertEqual([m['item'] for m in d['muestras']], [1, 2, 3])
        self.como(self.recep).post(self.url('lims_recepcion_muestras', r.pk), cuerpo, format='json')
        self.assertEqual(r.muestras.count(), 3)
        self.assertEqual(self.como(self.lector).post(self.url('lims_recepcion_muestras', r.pk), cuerpo,
                                                     format='json').status_code, 403)


class CompartirTests(BaseMuestras):
    def test_pdf_firmado_y_whatsapp(self):
        r = self.recepcion(1)
        d = self.como(self.lector).post(self.url('lims_recepcion_pdf', r.pk)).json()
        self.assertIn('/proyectos/recepcion/pdf/', d['url'])
        self.assertEqual(d['expira_en'], 300)
        w = self.como(self.lector).post(self.url('lims_recepcion_whatsapp', r.pk), {}, format='json').json()
        self.assertTrue(w['url'].startswith('https://wa.me/976543210?text='))
        e = self.como(self.lector).post(self.url('lims_recepcion_whatsapp', r.pk), {'telefono': '12'}, format='json')
        self.assertEqual((e.status_code, e.json()['detail']), (400, 'Número de teléfono inválido.'))
