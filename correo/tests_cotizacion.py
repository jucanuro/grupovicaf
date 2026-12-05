"""HU-LIMS-50: «+ Cotización» desde el correo (en lugar de «+ Req. Ensayo») y «Nueva tarea» en una ventana."""
import json
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from clientes.models import Cliente
from servicios.models import Cotizacion, Servicio
from trabajadores.models import TrabajadorProfile
from trabajadores.testing import rol_con_permisos

from . import cotizacion as cot
from .mensajeria import crear_mensaje
from .models import Contacto, TareaCorreo, VinculoHilo
from .tests_plataforma import HOST, BasePlataforma, ruta


class Base(BasePlataforma):
    def setUp(self):
        super().setUp()
        # Quien cotiza: gestiona la cuenta «informes» y puede crear cotizaciones en el LIMS.
        rol = rol_con_permisos('Comercial', 'correo.ver', 'cotizaciones.ver', 'cotizaciones.crear', 'clientes.ver')
        TrabajadorProfile.objects.filter(user=self.gestor).update(rol=rol)
        self.gestor.refresh_from_db()
        self.probetas = Servicio.objects.create(
            codigo_facturacion='EC001', nombre='Resistencia a la compresión de probetas cilíndricas de concreto',
            precio_base=Decimal('25'))
        self.proctor = Servicio.objects.create(
            codigo_facturacion='ES010', nombre='Proctor Modificado', precio_base=Decimal('120'))
        self.cbr = Servicio.objects.create(codigo_facturacion='ES011', nombre='CBR', precio_base=Decimal('320'))
        self.cliente = Cliente.objects.create(
            ruc='20601234567', razon_social='Constructora Andina SAC', correo_contacto='compras@andina.example')

    def correo(self, de='ing@andina.example', asunto='Solicitud de cotización', html='', nombre='Ing. Rosa Díaz'):
        return crear_mensaje(self.informes, 'entrada', de=de, de_nombre=nombre, asunto=asunto, html=html,
                             message_id=f'<{timezone.now().timestamp()}@x>', fecha=timezone.now())


class ProponerCotizacionTests(Base):
    def test_identifica_al_cliente_por_el_dominio_y_lee_ensayos_y_cantidades(self):
        m = self.correo(html=(
            '<p>Buenas tardes, por favor cotizar para la obra:</p>'
            '<p>Proyecto: Pavimentación Jr. Amalia Puga</p>'
            '<p>- 3 ensayos de Proctor Modificado</p><p>- CBR: 2</p>'
            '<p>- Rotura de 12 probetas de concreto f\'c 210 kg/cm2</p>'
            '<p>Ref. SOL-2026-118 · Cel. 976 543 210</p>'))
        p = cot.proponer_cotizacion(m.hilo)
        self.assertEqual(p['cliente'], self.cliente)
        self.assertIn('dominio', p['cliente_como'])
        cantidades = {i['servicio_id']: i['cantidad'] for i in p['items']}
        self.assertEqual(cantidades, {self.proctor.pk: 3, self.cbr.pk: 2, self.probetas.pk: 12})
        self.assertEqual(p['referencia'], 'SOL-2026-118')
        self.assertEqual(p['proyecto_asociado'], 'Pavimentación Jr. Amalia Puga')
        self.assertEqual(p['telefono_contacto'], '976543210')
        self.assertEqual(p['persona_contacto'], 'Ing. Rosa Díaz')
        self.assertNotIn('cliente', p['por_revisar'])

    def test_un_correo_gratuito_no_identifica_por_dominio_pero_si_por_el_ruc(self):
        m = self.correo(de='rosa.diaz@gmail.com', html='<p>RUC 20601234567. Necesito un CBR.</p>')
        p = cot.proponer_cotizacion(m.hilo)
        self.assertEqual(p['cliente'], self.cliente)
        self.assertIn('RUC', p['cliente_como'])

    def test_el_contacto_ligado_al_cliente_gana(self):
        otro = Cliente.objects.create(ruc='20500000001', razon_social='Otra Empresa SAC')
        Contacto.objects.create(correo='ing@andina.example', cliente=otro)
        p = cot.proponer_cotizacion(self.correo(html='<p>Cotizar CBR</p>').hilo)
        self.assertEqual(p['cliente'], otro)

    def test_sin_datos_queda_todo_en_ambar(self):
        p = cot.proponer_cotizacion(self.correo(de='x@desconocido.example', nombre='', asunto='Consulta',
                                                html='<p>Hola</p>').hilo)
        self.assertIsNone(p['cliente'])
        self.assertIn('cliente', p['por_revisar'])
        self.assertIn('items', p['por_revisar'])

    def test_proctor_sin_variante_queda_para_revisar(self):
        p = cot.proponer_cotizacion(self.correo(html='<p>Necesitamos 2 proctor para la subrasante</p>').hilo)
        self.assertEqual(p['items'][0]['servicio_id'], self.proctor.pk)
        self.assertTrue(p['items'][0]['dudoso'])
        self.assertEqual(p['items'][0]['cantidad'], 2)

    def test_un_anio_o_la_resistencia_no_se_leen_como_cantidad(self):
        p = cot.proponer_cotizacion(self.correo(html="<p>Probetas f'c 280 kg/cm2 del 2026</p>").hilo)
        self.assertFalse(p['items'][0]['cantidad_leida'])
        self.assertEqual(p['items'][0]['cantidad'], 1)


class VentanaCotizacionTests(Base):
    def setUp(self):
        super().setUp()
        self.m = self.correo(html='<p>Cotizar 3 ensayos de Proctor Modificado. Ref SOL-0123</p>')
        self.entrar(self.gestor)

    def test_el_boton_req_ensayo_se_quito_y_esta_cotizacion(self):
        r = self.get('bandeja_cuenta', 'informes', h=self.m.hilo.pk)
        self.assertNotContains(r, '+ Req. Ensayo')
        self.assertNotContains(r, '+ Generar desde este correo')
        self.assertContains(r, '+ Cotización')
        self.assertContains(r, '+ Crear cotización desde este correo')
        self.assertContains(r, 'data-dialogo-cotizacion')

    def test_sin_permiso_de_cotizar_no_ve_el_boton_ni_la_ventana(self):
        self.client.logout()
        self.entrar(self.jefe)  # administra la cuenta, pero su rol no crea cotizaciones
        r = self.get('bandeja_cuenta', 'informes', h=self.m.hilo.pk)
        self.assertNotContains(r, '+ Cotización')
        self.assertEqual(self.get('cotizacion_desde_correo', self.m.hilo.pk).status_code, 403)

    def test_solo_lectura_no_abre_la_ventana(self):
        self.client.logout()
        self.entrar(self.lector)
        self.assertEqual(self.get('cotizacion_desde_correo', self.m.hilo.pk).status_code, 403)

    def test_la_ventana_es_un_fragmento_con_verde_y_ambar(self):
        r = self.get('cotizacion_desde_correo', self.m.hilo.pk)
        self.assertContains(r, 'Crear cotización desde este correo')
        self.assertContains(r, 'req__campo--leido')
        self.assertContains(r, 'req__campo--revisar')  # p. ej. el teléfono no viene en el correo
        self.assertContains(r, 'Proctor Modificado')
        self.assertContains(r, 'data-buscador')  # la lista de clientes trae buscador
        self.assertNotContains(r, '<html')

    def test_continuar_devuelve_un_enlace_firmado_al_lims_sin_crear_la_cotizacion(self):
        r = self.client.post(ruta('cotizacion_desde_correo', self.m.hilo.pk), {
            'cliente': self.cliente.pk, 'persona_contacto': 'Rosa', 'correo_contacto': 'ing@andina.example',
            'asunto_servicio': 'Ensayos de suelo', 'referencia': 'sol-0123',
            'item_servicio': [self.proctor.pk, self.cbr.pk], 'item_cantidad': ['3', '1'],
            'item_incluir': [self.proctor.pk], 'encontrado': ['cliente', 'asunto_servicio'],
        }, HTTP_HOST=HOST, HTTP_X_REQUESTED_WITH='fetch')
        self.assertEqual(r.status_code, 200)
        url = urlparse(json.loads(r.content)['url'])
        self.assertEqual(url.path, '/servicios/cotizaciones/crear/')
        carga = cot.leer_token(parse_qs(url.query)['desde_correo'][0], self.gestor)
        self.assertEqual(carga['c'], self.cliente.pk)
        self.assertEqual(carga['i'], [[self.proctor.pk, 3]])  # el CBR se desmarcó
        self.assertEqual(carga['rf'], 'SOL-0123')
        self.assertFalse(Cotizacion.objects.exists(), 'Abrir la ventana no gasta número de oferta')
        self.assertIsNone(cot.leer_token(parse_qs(url.query)['desde_correo'][0], self.lector), 'El enlace es personal')


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab', SITE_ROLE='lab')
class NuevaCotizacionDesdeCorreoTests(Base):
    def setUp(self):
        super().setUp()
        self.m = self.correo(html='<p>Cotizar</p>')
        self.token = cot.token_cotizacion(self.gestor, self.m.hilo, {
            'cliente_id': self.cliente.pk, 'persona_contacto': 'Rosa Díaz', 'correo_contacto': 'ing@andina.example',
            'telefono_contacto': '', 'asunto_servicio': 'Ensayos para pavimento', 'proyecto_asociado': 'Jr. Amalia Puga',
            'referencia': 'SOL-0123', 'items': [(self.proctor.pk, 3)], 'encontrados': ['cliente', 'persona_contacto'],
        })
        self.entrar(self.gestor)
        self.url = reverse('servicios:crear_cotizacion')

    def test_la_pantalla_de_siempre_abre_con_los_datos_del_correo(self):
        r = self.client.get(self.url, {'desde_correo': self.token})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Datos traídos del correo')
        self.assertContains(r, 'desde-correo__chip--ok')
        self.assertContains(r, 'desde-correo__chip--falta')  # el teléfono
        self.assertContains(r, 'value="Rosa Díaz"')
        self.assertContains(r, 'Ensayos para pavimento (Ref. SOL-0123)')
        self.assertEqual(r.context['cotizacion'].cliente_id, self.cliente.pk)
        detalles = json.loads(r.context['detalles_cotizacion_json'])
        self.assertEqual((detalles[0]['servicio_id'], detalles[0]['cantidad'], detalles[0]['precio_unitario']),
                         (self.proctor.pk, '3', '120.00'))
        self.assertIsNone(r.context['cotizacion'].pk)

    def test_un_enlace_de_otra_persona_abre_la_cotizacion_vacia(self):
        self.client.logout()
        self.entrar(self.jefe)
        TrabajadorProfile.objects.filter(user=self.jefe).update(rol=self.gestor.trabajadorprofile.rol)
        r = self.client.get(self.url, {'desde_correo': self.token})
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.context['desde_correo'])
        self.assertNotContains(r, 'Datos traídos del correo')

    def test_al_guardar_queda_vinculada_al_correo(self):
        detalles = [{'tipo_fila': 'servicio', 'servicio_id': self.proctor.pk, 'cantidad': '3', 'precio_unitario': '120'}]
        r = self.client.post(self.url, {
            'cliente': self.cliente.pk, 'detalles_json': json.dumps(detalles), 'asunto_servicio': 'Ensayos',
            'persona_contacto': 'Rosa', 'correo_contacto': 'ing@andina.example', 'telefono_contacto': '976543210',
            'forma_pago': 'Contado', 'tasa_igv': '0.18', 'desde_correo': self.token,
            'proyecto_asociado': 'Jr. Amalia Puga',
        })
        self.assertEqual(r.status_code, 302)
        c = Cotizacion.objects.get()
        self.assertEqual(c.proyecto_asociado, 'Jr. Amalia Puga')
        v = VinculoHilo.objects.get(hilo=self.m.hilo)
        self.assertEqual((v.tipo, v.objeto_id, v.codigo), (VinculoHilo.COTIZACION, c.pk, c.numero_oferta))

    def test_sin_enlace_la_cotizacion_funciona_como_siempre(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.context['desde_correo'])
        self.assertEqual(r.context['detalles_cotizacion_json'], '[]')


class TareaEnVentanaTests(Base):
    def setUp(self):
        super().setUp()
        self.entrar(self.gestor)
        self.hilo = self.m.hilo

    def test_el_panel_abre_la_ventana_en_vez_del_campo_de_una_linea(self):
        r = self.get('bandeja_cuenta', 'informes', h=self.hilo.pk)
        self.assertContains(r, 'data-dialogo-tarea')
        self.assertContains(r, 'name="vence_fecha"')
        self.assertContains(r, 'Correo vinculado')
        self.assertNotContains(r, 'Enter para agregar')

    def test_la_tarea_guarda_fecha_hora_prioridad_y_responsable(self):
        self.post('tarea_crear', self.hilo.pk, titulo='Llamar a la obra', vence_fecha='2026-12-07', vence_hora='10:30',
                  prioridad='alta', responsable=self.jefe.pk)
        t = TareaCorreo.objects.get(hilo=self.hilo)
        local = timezone.localtime(t.vence_en)
        self.assertEqual((local.day, local.hour, local.minute), (7, 10, 30))
        self.assertEqual((t.prioridad, t.responsable_id), ('alta', self.jefe.pk))

    def test_sin_titulo_usa_el_asunto_y_sin_hora_queda_a_las_18(self):
        self.post('tarea_crear', self.hilo.pk, titulo='', vence_fecha='2026-12-07', vence_hora='')
        t = TareaCorreo.objects.get(hilo=self.hilo)
        self.assertEqual(t.titulo, self.hilo.asunto)
        self.assertEqual(timezone.localtime(t.vence_en).hour, 18)
