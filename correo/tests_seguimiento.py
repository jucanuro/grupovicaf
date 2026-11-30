"""Seguimiento del correo: estado, responsable, etiquetas, notas, tareas, vínculos, requerimiento y plantillas."""
import re
from datetime import date, timedelta

from django.test import SimpleTestCase
from django.utils import timezone

from . import seguimiento as seg
from .models import (
    Asignacion, Etiqueta, EventoMensaje, NotaInterna, PlantillaRespuesta, RequerimientoEnsayo, TareaCorreo, VinculoHilo,
)
from .tests_plataforma import HOST, BasePlataforma, ruta


class ProponerRequerimientoTests(SimpleTestCase):
    def test_fechas_en_numero_y_en_texto(self):
        ref = date(2026, 11, 30)
        self.assertEqual(seg._buscar_fecha('Vaciado el 23 de noviembre', r'vaciad[oa]s?', ref), date(2026, 11, 23))
        self.assertEqual(seg._buscar_fecha('rotura el 07/12/2026', r'rotura', ref), date(2026, 12, 7))
        self.assertEqual(seg._buscar_fecha('entrega 8 de dic', r'entreg\w+', ref), date(2026, 12, 8))
        self.assertIsNone(seg._buscar_fecha('sin fechas', r'entreg\w+', ref))

    def test_rellenar_no_falla_con_llaves_desconocidas(self):
        self.assertEqual(seg.rellenar('Hola {cliente} {otro}', {'cliente': 'DANORTH'}), 'Hola DANORTH {otro}')


class SeguimientoVistasTests(BasePlataforma):
    def setUp(self):
        super().setUp()
        self.entrar(self.gestor)
        self.hilo = self.m.hilo

    def test_estado_prioridad_y_responsable_quedan_en_el_historial(self):
        r = self.post('seguimiento', self.hilo.pk, usuario=self.gestor.pk, estado='en_proceso', prioridad='alta')
        self.assertEqual(r.status_code, 302)
        a = Asignacion.objects.get(hilo=self.hilo)
        self.assertEqual((a.estado, a.prioridad, a.asignado_a_id), ('en_proceso', 'alta', self.gestor.pk))
        self.assertIsNotNone(a.vence_en, 'Al tomar el correo se le pone el plazo de la cuenta')
        tipos = set(self.hilo.eventos.values_list('tipo', flat=True))
        self.assertTrue({EventoMensaje.ASIGNO, EventoMensaje.ESTADO, EventoMensaje.PRIORIDAD} <= tipos)

    def test_un_correo_puede_tener_estado_sin_responsable(self):
        self.post('seguimiento', self.hilo.pk, estado='esperando')
        a = Asignacion.objects.get(hilo=self.hilo)
        self.assertIsNone(a.asignado_a_id)
        self.assertEqual(a.estado, 'esperando')

    def test_solo_lectura_no_puede_cambiar_el_seguimiento(self):
        self.client.logout()
        self.entrar(self.lector)
        self.assertEqual(self.post('seguimiento', self.hilo.pk, estado='cerrado').status_code, 403)

    def test_etiquetas_se_guardan_y_se_crean_nuevas(self):
        rotura = Etiqueta.objects.get(nombre='Rotura de probetas')
        self.post('etiquetas', self.hilo.pk, etiqueta=[rotura.pk], nueva='Urgente')
        nombres = set(self.hilo.etiquetas.values_list('nombre', flat=True))
        self.assertEqual(nombres, {'Rotura de probetas', 'Urgente'})

    def test_notas_internas_no_salen_en_los_mensajes(self):
        self.post('nota_crear', self.hilo.pk, texto='Coordinar con laboratorio')
        nota = NotaInterna.objects.get(hilo=self.hilo)
        self.assertEqual(nota.autor_id, self.gestor.pk)
        self.assertNotIn('Coordinar', self.hilo.mensajes.first().cuerpo_texto)

    def test_tarea_se_crea_y_se_marca_hecha(self):
        self.post('tarea_crear', self.hilo.pk, titulo='Llamar al cliente', vence_en='2026-12-07T08:00', aviso_horas='24')
        t = TareaCorreo.objects.get(hilo=self.hilo)
        self.assertEqual(t.titulo, 'Llamar al cliente')
        self.assertEqual(t.aviso_horas, 24)
        self.post('tarea_hecha', self.hilo.pk, t.pk)
        t.refresh_from_db()
        self.assertTrue(t.hecha)

    def test_vincular_con_un_codigo_inexistente_no_crea_nada(self):
        self.post('vincular', self.hilo.pk, tipo='cotizacion', codigo='NO-EXISTE')
        self.assertFalse(VinculoHilo.objects.filter(hilo=self.hilo).exists())

    def test_requerimiento_se_propone_y_se_confirma(self):
        url = ruta('requerimiento_nuevo', self.hilo.pk)
        pagina = self.client.get(url, HTTP_HOST=HOST)
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, 'Confirmar y crear')
        r = self.client.post(url, {
            'tipo_ensayo': 'Rotura de probetas', 'cantidad_probetas': '12', 'resistencia': "f'c 350 kg/cm²",
            'fecha_entrega': '2026-12-08', 'responsable': self.gestor.pk,
        }, HTTP_HOST=HOST)
        self.assertEqual(r.status_code, 302)
        req = RequerimientoEnsayo.objects.get(hilo=self.hilo)
        self.assertEqual((req.cantidad_probetas, req.estado), (12, RequerimientoEnsayo.CONFIRMADO))
        self.assertEqual(req.fecha_entrega, date(2026, 12, 8))

    def test_el_sistema_propone_los_datos_leidos_del_correo(self):
        from .mensajeria import crear_mensaje
        m = crear_mensaje(
            self.informes, 'entrada', de='obra@cliente.example', de_nombre='Obra Sur', asunto='Rotura de probetas de grout',
            html=("<p>Solicitamos rotura de 12 probetas de grout f'c 350 kg/cm2.</p>"
                  '<p>Proyecto: Obra Sur</p><p>Elemento: Zapata Z-3</p><p>Códigos: G-01 a G-12</p>'
                  '<p>Vaciado el 23 de noviembre. Rotura programada el 7 de diciembre. Entrega 8 de diciembre.</p>'),
            message_id='<req-1@cliente.example>', fecha=timezone.now(),
        )
        propuesta = seg.proponer_requerimiento(m.hilo)
        self.assertEqual(propuesta['cantidad_probetas'], 12)
        self.assertIn('350', propuesta['resistencia'])
        self.assertEqual(propuesta['tipo_ensayo'], 'Rotura de probetas')
        self.assertEqual(propuesta['proyecto'], 'Obra Sur')
        self.assertEqual(propuesta['fecha_vaciado'].month, 11)
        self.assertEqual(propuesta['fecha_ensayo'].day, 7)
        self.assertEqual(propuesta['fecha_entrega'].day, 8)
        self.assertIn('cliente', propuesta['por_revisar'])  # el remitente no está ligado a un cliente

    def test_plantilla_se_rellena_con_los_datos_del_requerimiento(self):
        RequerimientoEnsayo.objects.create(
            hilo=self.hilo, tipo_ensayo='Rotura', cantidad_probetas=12, proyecto='Obra Sur',
            fecha_entrega=date(2026, 12, 8), creado_por=self.gestor,
        )
        plantilla = PlantillaRespuesta.objects.get(nombre='Informar plazo de entrega')
        url = ruta('api_plantilla', plantilla.pk)
        datos = self.client.get(url, {'hilo': self.hilo.pk}, HTTP_HOST=HOST).json()
        self.assertIn('08/12/2026', datos['html'])
        self.assertIn('Obra Sur', datos['html'])

    def test_vencimientos_lista_los_correos_con_fecha(self):
        Asignacion.objects.create(hilo=self.hilo, estado='pendiente', prioridad='alta',
                                  vence_en=timezone.now() - timedelta(hours=1))
        pagina = self.client.get(ruta('vencimientos'), HTTP_HOST=HOST)
        self.assertContains(pagina, 'vencido')

    def test_la_lista_se_filtra_por_estado_y_responsable(self):
        Asignacion.objects.create(hilo=self.hilo, asignado_a=self.gestor, estado='en_proceso')
        base = ruta('bandeja_cuenta', 'informes')
        con = self.client.get(base, {'estado': 'en_proceso'}, HTTP_HOST=HOST)
        sin = self.client.get(base, {'estado': 'cerrado'}, HTTP_HOST=HOST)
        self.assertEqual(len(con.context['filas']), 1)
        self.assertEqual(len(sin.context['filas']), 0)


class RediseñoZeroScrollTests(BasePlataforma):
    """Lista compacta, inspector con pestañas, ventana de requerimiento y respuesta rápida."""

    def setUp(self):
        super().setUp()
        self.entrar(self.gestor)
        self.hilo = self.m.hilo

    def test_la_lectura_trae_el_inspector_con_sus_tres_pestanas(self):
        r = self.get('bandeja_cuenta', 'informes', h=self.hilo.pk)
        for texto in ('data-inspector', 'id="panel-gestion"', 'id="panel-lab"', 'id="panel-historial"',
                      '+ Req. Ensayo', '+ Tarea', 'Respuesta rápida'):
            self.assertContains(r, texto)

    def test_la_tarjeta_lleva_el_borde_de_prioridad_y_el_contador_de_adjuntos(self):
        Asignacion.objects.create(hilo=self.hilo, estado='en_proceso', prioridad='alta')
        r = self.get('bandeja_cuenta', 'informes')
        self.assertContains(r, 'fila--prio-alta')
        self.assertContains(r, 'adjunto')           # 📎 N
        self.assertNotContains(r, 'adj-chip')        # ya no se listan los nombres de los archivos

    def test_filtros_activos_se_muestran_como_chips_que_se_pueden_quitar(self):
        r = self.get('bandeja_cuenta', 'informes', estado='en_proceso', vencidos='1')
        self.assertContains(r, 'chip-filtro')
        self.assertContains(r, 'Quitar este filtro')

    def test_la_ventana_de_requerimiento_es_un_fragmento_sin_el_resto_de_la_pagina(self):
        r = self.get('requerimiento_nuevo', self.hilo.pk, modal='1')
        self.assertContains(r, 'Crear requerimiento de ensayo')
        self.assertContains(r, 'Código (SOL-XXXX)')
        self.assertNotContains(r, '<html')

    def test_requerimiento_guarda_el_codigo_sol_y_tiene_codigo_req(self):
        self.post('requerimiento_nuevo', self.hilo.pk, tipo_ensayo='Proctor Modificado', codigo_solicitud='sol-0123',
                  cantidad_probetas='3', archivo='planos.pdf')
        req = RequerimientoEnsayo.objects.get(hilo=self.hilo)
        self.assertEqual(req.codigo_solicitud, 'SOL-0123')
        self.assertEqual(req.adjuntos_origen, ['planos.pdf'])
        self.assertRegex(req.codigo, r'^REQ-\d{4}-\d{4}$')

    def test_responder_con_plantilla_rellena_el_borrador(self):
        plantilla = PlantillaRespuesta.objects.get(nombre='Confirmar recepción')
        r = self.get('redactar', responder=self.m.pk, plantilla=plantilla.pk)
        self.assertEqual(r.status_code, 302)
        from .models import Mensaje
        borrador = Mensaje.objects.filter(estado_envio=Mensaje.BORRADOR, hilo=self.hilo).latest('pk')
        self.assertIn('Confirmamos la recepción', borrador.cuerpo_html)

    def test_los_colores_de_las_etiquetas_salen_como_hoja_de_estilos(self):
        r = self.get('etiquetas_css')
        self.assertEqual(r['Content-Type'].split(';')[0], 'text/css')
        self.assertContains(r, '--e: #B91C1C')

    def test_el_inspector_no_usa_estilos_en_linea(self):
        Etiqueta.objects.get(nombre='Queja')
        self.hilo.etiquetas.add(Etiqueta.objects.get(nombre='Queja'))
        r = self.get('bandeja_cuenta', 'informes', h=self.hilo.pk)
        self.assertNotContains(r, 'style="--e')  # la CSP del correo no admite estilos en línea
