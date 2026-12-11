"""Pruebas de ensayos en la app (api/ensayos.py, HU-APP-23 a 26): mismas reglas y permisos que escritorio."""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from clientes.models import Cliente
from proyectos.models import (
    DetalleSolicitudEnsayo, IncidenciaSolicitud, MuestraDetalle, Proyecto, RecepcionMuestra, ResultadoEnsayo,
    SolicitudEnsayo, TipoMuestra,
)
from servicios.models import Cotizacion, CotizacionDetalle, CotizacionGrupo, Servicio
from trabajadores.testing import crear_trabajador, rol_con_permisos


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class BaseEnsayos(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cliente = Cliente.objects.create(ruc='20777777777', razon_social='Constructora Andes SAC',
                                             codigo_confidencial='CONF-77')
        cls.cot = Cotizacion.objects.create(
            numero_oferta='VCF-OTE-2026-077', cliente=cls.cliente, estado='Aceptada', asunto_servicio='x',
            persona_contacto='X', correo_contacto='x@x.invalid', telefono_contacto='1',
        )
        grupo = CotizacionGrupo.objects.create(cotizacion=cls.cot, nombre_grupo='Concreto')
        cls.compresion = Servicio.objects.create(codigo_facturacion='EC-1', nombre='Compresión de probetas',
                                                 precio_base=Decimal('30'))
        cls.granulo = Servicio.objects.create(codigo_facturacion='SU-1', nombre='Granulometría', precio_base=Decimal('50'))
        cls.extra = Servicio.objects.create(codigo_facturacion='SU-9', nombre='Contenido de humedad',
                                            precio_base=Decimal('20'))
        cls.lin_comp = CotizacionDetalle.objects.create(grupo=grupo, servicio=cls.compresion, descripcion_especifica='C',
                                                        precio_unitario=Decimal('30'), cantidad=3, norma_manual='ASTM C39')
        cls.lin_gran = CotizacionDetalle.objects.create(grupo=grupo, servicio=cls.granulo, descripcion_especifica='G',
                                                        precio_unitario=Decimal('50'), cantidad=1)
        cls.proyecto = Proyecto.objects.create(nombre_proyecto='Losa', codigo_proyecto='PRY-077', cliente=cls.cliente,
                                               cotizacion=cls.cot, numero_muestras=3)
        cls.tipo = TipoMuestra.objects.create(nombre='Probeta', sigla='PC')
        cls.jefe, cls.perfil_jefe = crear_trabajador(
            'jefe', rol_con_permisos('Jefe', 'proyectos.ver', 'ensayos.ver', 'ensayos.crear', 'ensayos.editar',
                                     'ensayos.ver_todos'), 'Rosa Jefe')
        cls.asistente, _ = crear_trabajador('asistente', rol_con_permisos('Asistente', 'ensayos.ver', 'ensayos.crear',
                                                                          'ensayos.ver_todos'), 'Ana Asistente')
        cls.tecnico, cls.perfil_tec = crear_trabajador('tecnico', rol_con_permisos('Técnico', 'ensayos.ver'), 'Luis Técnico')
        cls.otro_tec, cls.perfil_otro = crear_trabajador('otro', rol_con_permisos('Técnico 2', 'ensayos.ver'), 'Otro Técnico')
        cls.sin, _ = crear_trabajador('sin', rol_con_permisos('Sin', 'correo.ver'))
        cls.recepcion = RecepcionMuestra.objects.create(cotizacion=cls.cot, procedencia='OBRA', responsable_cliente='J',
                                                        telefono='9', responsable_recepcion=cls.jefe)
        cls.muestras = [MuestraDetalle.objects.create(recepcion=cls.recepcion, tipo_muestra=cls.tipo, nro_item=i + 1,
                                                      descripcion=f'P{i + 1}', masa_aprox=Decimal('1'))
                        for i in range(3)]

    def setUp(self):
        self.api = APIClient()

    def como(self, u):
        self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(u).access_token}')
        return self.api

    def url(self, n, *a):
        return reverse(f'api:{n}', args=a)

    def entrega(self, dias=10):
        return (date.today() + timedelta(days=dias)).isoformat()

    def asignar(self, user=None, **kw):
        cuerpo = {
            'fecha_entrega': self.entrega(),
            'lineas': [{'muestra_id': m.pk, 'servicio': str(self.lin_comp.pk), 'norma': 'ASTM C39', 'metodo': '',
                        'tecnico_id': self.perfil_tec.pk, 'entrega': self.entrega(7)} for m in self.muestras],
        }
        cuerpo.update(kw)
        return self.como(user or self.jefe).post(self.url('lims_proyecto_asignacion', self.proyecto.pk), cuerpo,
                                                 format='json')


class AsignarTests(BaseEnsayos):
    def test_estado_para_asignar(self):
        d = self.como(self.jefe).get(self.url('lims_proyecto_asignacion', self.proyecto.pk)).json()
        self.assertIsNone(d['solicitud'])
        self.assertEqual([p['nombre'] for p in d['pendientes']], ['Compresión de probetas', 'Granulometría'])
        self.assertEqual(d['pendientes'][0]['norma'], 'ASTM C39')
        # Una fila por unidad cotizada: la app y escritorio abren 3 filas de compresión y 1 de granulometría.
        self.assertEqual([p['cantidad'] for p in d['pendientes']], [3, 1])
        # Tipos de muestra preferidos para el prellenado (códigos de prueba sin familia del tarifario: ninguno).
        self.assertEqual([p['tipos_muestra'] for p in d['pendientes']], [[], []])
        self.assertEqual(len(d['muestras']), 3)
        self.assertIn('Luis Técnico', [t['nombre'] for t in d['tecnicos']])
        self.assertTrue(d['puede_editar'])
        self.assertNotIn('CONF-77', str(d))
        self.assertNotIn('20777777777', str(d))

    def test_crea_la_solicitud_como_escritorio(self):
        r = self.asignar(incidencias=[{'detalle': 'Probeta 2 con fisura', 'cliente': 'Juan', 'autorizada': True}])
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        s = SolicitudEnsayo.objects.get()
        self.assertEqual(s.codigo_solicitud, f'SOL-077-{date.today().year}-001')
        self.assertEqual((s.recepcion, s.estado, s.elaborado_por), (self.recepcion, 'pendiente', self.perfil_jefe))
        self.assertEqual(s.detalles.count(), 3)
        self.assertEqual(d['grupos'][0]['ensayo'], 'Compresión de probetas')
        self.assertEqual(len(d['grupos'][0]['lineas']), 3)
        self.assertEqual((d['bloqueadas'], d['omitidas']), (0, 0))
        # Resumen al guardar (el mismo de escritorio): ensayos con sus filas, incidencias y total.
        res = d['resumen']
        self.assertEqual((res['codigo'], res['total_lineas'], len(res['incidencias'])), (s.codigo_solicitud, 3, 1))
        self.assertEqual(res['ensayos'][0]['nombre'], 'Compresión de probetas')
        self.assertEqual(res['ensayos'][0]['lineas'][0]['tipo'], 'Probeta')
        self.assertNotIn('CONF-77', str(res))
        inc = IncidenciaSolicitud.objects.get()
        self.assertTrue(inc.esta_autorizada)
        self.assertEqual(inc.autorizado_por, self.perfil_jefe)
        # Lo ya guardado no se repite y el ensayo ya no figura como pendiente.
        self.asignar()
        self.assertEqual(s.detalles.count(), 3)
        e = self.como(self.jefe).get(self.url('lims_proyecto_asignacion', self.proyecto.pk)).json()
        self.assertEqual([p['nombre'] for p in e['pendientes']], ['Granulometría'])
        self.assertEqual(e['solicitud']['codigo'], s.codigo_solicitud)

    def test_ensayo_con_unidades_faltantes_sigue_pendiente(self):
        # 3 cotizadas y solo 1 guardada: quedan 2 por asignar, sin repetir la muestra ya usada.
        r = self.asignar(lineas=[{'muestra_id': self.muestras[0].pk, 'servicio': str(self.lin_comp.pk), 'norma': 'ASTM C39',
                                  'metodo': '', 'tecnico_id': self.perfil_tec.pk, 'entrega': self.entrega(7)}])
        self.assertEqual(r.status_code, 200, r.content)
        e = self.como(self.jefe).get(self.url('lims_proyecto_asignacion', self.proyecto.pk)).json()
        comp = next(p for p in e['pendientes'] if p['nombre'] == 'Compresión de probetas')
        self.assertEqual((comp['cantidad'], comp['cotizadas'], comp['muestras_asignadas']), (2, 3, [self.muestras[0].pk]))
        self.assertEqual(r.json()['resumen']['por_asignar'], 3)   # 2 de compresión + 1 de granulometría
        # Con las 3 guardadas ya no está pendiente.
        self.asignar()
        e = self.como(self.jefe).get(self.url('lims_proyecto_asignacion', self.proyecto.pk)).json()
        self.assertEqual([p['nombre'] for p in e['pendientes']], ['Granulometría'])

    def test_filas_incompletas_y_validaciones(self):
        r = self.asignar(fecha_entrega=None)
        self.assertEqual(r.status_code, 400)
        r = self.asignar(lineas=[{'muestra_id': 99999, 'servicio': str(self.lin_comp.pk), 'tecnico_id': self.perfil_tec.pk,
                                  'entrega': self.entrega()}])
        self.assertEqual(r.json()['omitidas'], 1)
        sin_recepcion = Proyecto.objects.create(nombre_proyecto='X', codigo_proyecto='PRY-X', cliente=self.cliente,
                                                cotizacion=Cotizacion.objects.create(
                                                    numero_oferta='VCF-OTE-2026-078', cliente=self.cliente,
                                                    estado='Aceptada', asunto_servicio='x', persona_contacto='X',
                                                    correo_contacto='x@x.invalid', telefono_contacto='1'))
        r = self.como(self.jefe).post(self.url('lims_proyecto_asignacion', sin_recepcion.pk),
                                      {'fecha_entrega': self.entrega()}, format='json')
        self.assertEqual(r.json()['detail'], 'No existe una Recepción para esta Cotización.')

    def test_corregir_y_quitar_solo_sin_resultado(self):
        self.asignar()
        s = SolicitudEnsayo.objects.get()
        a, b, c = s.detalles.order_by('id')
        ResultadoEnsayo.objects.create(detalle=c)
        r = self.asignar(lineas=[], ediciones=[
            {'detalle_id': a.pk, 'tecnico_id': self.perfil_otro.pk, 'entrega': self.entrega(3)},
            {'detalle_id': c.pk, 'tecnico_id': self.perfil_otro.pk, 'entrega': self.entrega(3)},
        ], quitar=[b.pk])
        self.assertEqual(r.json()['bloqueadas'], 1)
        a.refresh_from_db()
        c.refresh_from_db()
        self.assertEqual(a.tecnico_asignado, self.perfil_otro)
        self.assertEqual(c.tecnico_asignado, self.perfil_tec)
        self.assertFalse(DetalleSolicitudEnsayo.objects.filter(pk=b.pk).exists())
        e = self.como(self.jefe).get(self.url('lims_proyecto_asignacion', self.proyecto.pk)).json()
        self.assertTrue(next(x for x in e['asignados'] if x['detalle_id'] == c.pk)['bloqueado'])

    def test_ensayo_adicional_requiere_editar(self):
        linea = {'muestra_id': self.muestras[0].pk, 'servicio': f'x{self.extra.pk}', 'tecnico_id': self.perfil_tec.pk,
                 'entrega': self.entrega()}
        r = self.asignar(user=self.asistente, lineas=[linea])
        self.assertEqual(r.json()['omitidas'], 1)
        self.assertFalse(CotizacionDetalle.objects.filter(servicio=self.extra).exists())
        r = self.asignar(lineas=[linea])
        self.assertEqual(r.json()['omitidas'], 0)
        nueva = CotizacionDetalle.objects.get(servicio=self.extra)
        self.assertEqual((nueva.precio_unitario, nueva.grupo.nombre_grupo),
                         (Decimal('0.00'), 'Ensayos adicionales (agregados en la solicitud)'))

    def test_misma_clave_no_duplica(self):
        self.asignar(clave='k1', incidencias=[{'detalle': 'Una'}])
        self.asignar(clave='k1', incidencias=[{'detalle': 'Otra'}])
        self.assertEqual(IncidenciaSolicitud.objects.count(), 1)

    def test_permisos(self):
        self.assertEqual(self.api.get(self.url('lims_proyecto_asignacion', self.proyecto.pk)).status_code, 401)
        self.assertEqual(self.como(self.tecnico).get(self.url('lims_proyecto_asignacion', self.proyecto.pk)).status_code, 403)
        self.assertEqual(self.asignar(user=self.tecnico).status_code, 403)
        self.assertEqual(self.como(self.sin).get(self.url('lims_proyecto_solicitudes', self.proyecto.pk)).status_code, 403)
        self.assertEqual(self.como(self.sin).get(self.url('lims_catalogo_servicios')).status_code, 403)


class VerTests(BaseEnsayos):
    def test_lista_del_proyecto_por_etapa(self):
        self.asignar()
        d = self.como(self.jefe).get(self.url('lims_proyecto_solicitudes', self.proyecto.pk)).json()
        fila = d['resultados'][0]
        self.assertEqual((fila['etapa'], fila['ensayos'], fila['terminados'], fila['avance']), ('iniciar', 3, 0, 0))
        self.assertEqual(fila['cliente'], 'Constructora Andes SAC')
        self.assertTrue(fila['puede_iniciar'])
        self.assertEqual(next(e for e in d['etapas'] if e['clave'] == 'iniciar')['cantidad'], 1)
        self.assertEqual(d['muestras_sin_ensayo'], 0)
        self.assertTrue(d['puede_asignar'])

    def test_tecnico_solo_lo_suyo_y_con_codigo_confidencial(self):
        self.asignar()
        d = self.como(self.tecnico).get(self.url('lims_proyecto_solicitudes', self.proyecto.pk)).json()
        self.assertEqual(d['resultados'][0]['cliente'], 'CONF-77')
        self.assertFalse(d['resultados'][0]['puede_iniciar'])
        self.assertEqual(self.como(self.otro_tec).get(self.url('lims_proyecto_solicitudes', self.proyecto.pk)).json()
                         ['resultados'], [])
        s = SolicitudEnsayo.objects.get()
        self.assertEqual(self.como(self.otro_tec).get(self.url('lims_solicitud', s.pk)).status_code, 403)
        self.assertEqual(self.como(self.tecnico).get(self.url('lims_solicitud', s.pk)).status_code, 200)

    def test_iniciar(self):
        self.asignar()
        s = SolicitudEnsayo.objects.get()
        self.assertEqual(self.como(self.tecnico).post(self.url('lims_solicitud_iniciar', s.pk)).status_code, 403)
        r = self.como(self.jefe).post(self.url('lims_solicitud_iniciar', s.pk))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()['estado'], r.json()['etapa']), ('proceso', 'registrar'))
        r = self.como(self.jefe).post(self.url('lims_solicitud_iniciar', s.pk))
        self.assertEqual(r.json()['detail'], 'La solicitud ya está iniciada.')

    def test_pdf_firmado(self):
        self.asignar()
        s = SolicitudEnsayo.objects.get()
        url = self.como(self.jefe).post(self.url('lims_solicitud_pdf', s.pk)).json()['url']
        self.assertIn('/proyectos/ensayo/pdf/', url)
        self.assertEqual(self.client.get('/proyectos/ensayo/pdf/falso/').status_code, 404)

    def test_catalogo(self):
        d = self.como(self.jefe).get(self.url('lims_catalogo_servicios'), {'q': 'humedad'}).json()
        self.assertEqual([x['nombre'] for x in d['resultados']], ['Contenido de humedad'])

    def test_panel_hace_asignar_en_la_app(self):
        d = self.como(self.jefe).get(self.url('lims_panel_proyecto', self.proyecto.pk)).json()
        self.assertEqual(d['avance']['accion']['tipo'], 'solicitud')
        self.assertTrue(d['avance']['accion']['en_app'])
        self.assertTrue(d['puede_asignar_ensayos'])

    def test_cada_fila_con_su_tecnico(self):
        """Una línea por fila, cada una con su propio técnico y entrega (Decisión Gerente 2026-12-10)."""
        r = self.asignar(lineas=[
            {'muestra_id': self.muestras[0].pk, 'servicio': str(self.lin_comp.pk), 'tecnico_id': self.perfil_tec.pk, 'entrega': self.entrega(3)},
            {'muestra_id': self.muestras[1].pk, 'servicio': str(self.lin_comp.pk), 'tecnico_id': self.perfil_otro.pk, 'entrega': self.entrega(5)},
        ])
        self.assertEqual(r.status_code, 200, r.content)
        lineas = SolicitudEnsayo.objects.get().detalles.order_by('muestra_id')
        self.assertEqual([(d.tecnico_asignado, d.fecha_entrega_programada.isoformat()) for d in lineas],
                         [(self.perfil_tec, self.entrega(3)), (self.perfil_otro, self.entrega(5))])

