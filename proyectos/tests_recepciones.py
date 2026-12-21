"""Guardado de recepciones compartido por la web y la app (proyectos/recepciones.py, DP-APP-13).

La web debe guardar exactamente igual que antes del refactor.
"""
from decimal import Decimal
from unittest import mock
from urllib.parse import unquote

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clientes.models import Cliente
from proyectos.models import MuestraDetalle, Proyecto, RecepcionMuestra, TipoMuestra, UnidadMedida
from proyectos.recepciones import (
    enlace_whatsapp, estado_de_muestra, estado_de_recepcion, leer_token_pdf, token_pdf,
)
from servicios.models import Cotizacion
from trabajadores.testing import crear_trabajador, rol_con_permisos


@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class RecepcionWebTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cliente = Cliente.objects.create(ruc='20555555555', razon_social='Obra Cinco SAC', celular_contacto='976 543 210')
        cot = Cotizacion.objects.create(
            numero_oferta='VCF-OTE-2026-970', cliente=cls.cliente, estado='Aceptada', asunto_servicio='x',
            persona_contacto='X', correo_contacto='x@x.invalid', telefono_contacto='1',
        )
        cls.proyecto = Proyecto.objects.create(nombre_proyecto='Obra', codigo_proyecto='P-CINCO', cliente=cls.cliente,
                                               cotizacion=cot)
        cls.tipo = TipoMuestra.objects.create(nombre='Suelo', sigla='SU')
        cls.unidad = UnidadMedida.objects.get_or_create(codigo='SACO', defaults={'nombre': 'Saco'})[0]
        cls.usuario, _ = crear_trabajador('recep5', rol_con_permisos('Recepción', 'muestras.ver', 'muestras.crear',
                                                                     'muestras.editar'))
        cls.sin_permiso, _ = crear_trabajador('sinmuestras', rol_con_permisos('Nada', 'correo.ver'))

    def setUp(self):
        self.client.force_login(self.usuario)

    def test_nueva_en_mayusculas_con_fecha_y_tolerancia_de_siempre(self):
        resp = self.client.post(reverse('proyectos:crear_recepcion_desde_proyecto', args=[self.proyecto.pk]), {
            'procedencia': 'cantera la paccha', 'responsable_entrega': 'josé vásquez', 'telefono_entrega': '976',
            'fecha_recepcion': '2026-12-09', 'hora_recepcion': '10:42',
            'tipo_muestra_id[]': [self.tipo.pk, '', self.tipo.pk],
            'cantidad[]': ['x', '', '3'], 'unidad_medida_id[]': [self.unidad.pk, '', ''],
            'masa[]': ['abc', '', '2.5'], 'descripcion[]': ['A', '', 'B'], 'observaciones[]': ['', '', 'húmeda'],
        })
        self.assertEqual(resp.status_code, 302)
        rec = RecepcionMuestra.objects.get()
        self.assertEqual((rec.procedencia, rec.responsable_cliente), ('CANTERA LA PACCHA', 'JOSÉ VÁSQUEZ'))
        self.assertEqual(timezone.localtime(rec.fecha_recepcion).strftime('%H:%M'), '10:42')
        muestras = list(rec.muestras.order_by('nro_item'))
        # La fila vacía se salta pero el número de ítem conserva la posición del formulario (como antes).
        self.assertEqual([m.nro_item for m in muestras], [1, 3])
        self.assertEqual((muestras[0].cantidad, muestras[0].masa_aprox), (1, Decimal('0.00')))
        self.assertEqual((muestras[1].cantidad, muestras[1].masa_aprox), (3, Decimal('2.50')))
        self.assertTrue(muestras[0].codigo_laboratorio.startswith('V-M-'))

    def test_editar_agrega_a_continuacion(self):
        rec = RecepcionMuestra.objects.create(cotizacion=self.proyecto.cotizacion, procedencia='X',
                                              responsable_cliente='Y', telefono='1', responsable_recepcion=self.usuario)
        MuestraDetalle.objects.create(recepcion=rec, tipo_muestra=self.tipo, nro_item=1, descripcion='ya', masa_aprox=1)
        self.client.post(reverse('proyectos:editar_recepcion', args=[rec.pk]), {
            'tipo_muestra_id[]': [self.tipo.pk], 'cantidad[]': ['1'], 'masa[]': ['1'], 'descripcion[]': ['nueva'],
        })
        self.assertEqual(list(rec.muestras.order_by('nro_item').values_list('nro_item', 'descripcion')),
                         [(1, 'ya'), (2, 'nueva')])
        self.assertEqual(RecepcionMuestra.objects.count(), 1)

    def test_whatsapp_web_sigue_igual(self):
        rec = RecepcionMuestra.objects.create(cotizacion=self.proyecto.cotizacion, procedencia='X',
                                              responsable_cliente='Y', telefono='1', responsable_recepcion=self.usuario)
        url = reverse('proyectos:enviar_recepcion_whatsapp', args=[rec.pk])
        r = self.client.post(url).json()
        self.assertTrue(r['whatsapp_url'].startswith('https://wa.me/976543210?text='))
        self.assertIn(f'N° {rec.id:05d}', unquote(r['whatsapp_url']))
        self.assertEqual(self.client.post(url, {'telefono': '<b>'}).status_code, 400)
        self.assertEqual(self.client.post(url, {'telefono': '123'}).json()['message'], 'Número de teléfono inválido.')

    def test_enlace_whatsapp_sin_numero(self):
        self.cliente.celular_contacto = ''
        self.cliente.save()
        rec = RecepcionMuestra.objects.create(cotizacion=self.proyecto.cotizacion, procedencia='X',
                                              responsable_cliente='Y', telefono='1', responsable_recepcion=self.usuario)
        rec.refresh_from_db()
        self.assertEqual(enlace_whatsapp(rec, '', 'http://x')[1], 'No se encontró un número válido de WhatsApp.')

    def test_pdf_firmado_sin_sesion_y_vencido(self):
        rec = RecepcionMuestra.objects.create(cotizacion=self.proyecto.cotizacion, procedencia='X',
                                              responsable_cliente='Y', telefono='1', responsable_recepcion=self.usuario)
        self.client.logout()
        with mock.patch('proyectos.views.HTML') as html:
            html.return_value.write_pdf.return_value = b'%PDF-1.7'
            r = self.client.get(reverse('proyectos:pdf_recepcion_firmado', args=[token_pdf(rec, self.usuario)]))
            self.assertEqual((r.status_code, r['Content-Type']), (200, 'application/pdf'))
            self.assertEqual(self.client.get(reverse('proyectos:pdf_recepcion_firmado', args=['falso'])).status_code, 404)
            # Quien no tiene muestras.ver no sirve aunque la firma sea buena.
            r = self.client.get(reverse('proyectos:pdf_recepcion_firmado', args=[token_pdf(rec, self.sin_permiso)]))
            self.assertEqual(r.status_code, 404)
        with mock.patch('django.core.signing.time.time', return_value=1_000_000_000):
            viejo = token_pdf(rec, self.usuario)  # firmado hace años: ya venció
        self.assertIsNone(leer_token_pdf(viejo))
        self.assertEqual(leer_token_pdf(token_pdf(rec, self.usuario)), (rec.pk, self.usuario.pk))

    def test_estados(self):
        self.assertEqual(estado_de_muestra([]), 'sin_solicitud')
        self.assertEqual(estado_de_muestra(['pendiente', 'proceso']), 'proceso')
        self.assertEqual(estado_de_muestra(['finalizado']), 'finalizado')
        self.assertEqual(estado_de_muestra(['finalizado', 'pendiente']), 'pendiente')
        self.assertEqual(estado_de_recepcion({'finalizado', 'sin_solicitud'}), 'sin_solicitud')
        self.assertEqual(estado_de_recepcion({'finalizado'}), 'finalizado')
