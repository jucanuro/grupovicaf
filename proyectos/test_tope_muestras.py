"""Tope de muestras por cotización en el guardado de la web (Decisión Gerente 2026-12-10)."""
from django.contrib.admin.models import LogEntry
from django.http import QueryDict
from django.test import TestCase

from clientes.models import Cliente
from servicios.models import Cotizacion
from trabajadores.testing import crear_trabajador, rol_con_permisos

from .models import MuestraDetalle, Proyecto, RecepcionMuestra, TipoMuestra
from .recepciones import ExcedeMuestras, guardar_desde_web


def _post(n, motivo=''):
    q = QueryDict(mutable=True)
    q.update({'procedencia': 'Cantera', 'responsable_entrega': 'Luis', 'telefono_entrega': '1'})
    for _ in range(n):
        q.update({'tipo_muestra_id[]': str(TipoMuestra.objects.first().pk), 'cantidad[]': '1', 'masa[]': '1',
                  'descripcion[]': 'M', 'observaciones[]': ''})
    if motivo:
        q['motivo_exceso'] = motivo
    return q


class TopeMuestrasWeb(TestCase):
    @classmethod
    def setUpTestData(cls):
        cli = Cliente.objects.create(ruc='20111111111', razon_social='Cli SAC', codigo_confidencial='C-1')
        cot = Cotizacion.objects.create(numero_oferta='VCF-OTE-2026-1', cliente=cli, estado='Aceptada', asunto_servicio='x',
                                        persona_contacto='X', correo_contacto='x@x.invalid', telefono_contacto='1')
        cls.proyecto = Proyecto.objects.create(nombre_proyecto='P', codigo_proyecto='P-1', cliente=cli, cotizacion=cot,
                                               numero_muestras=2)
        TipoMuestra.objects.create(nombre='Suelo', sigla='SU')
        cls.recibe, _ = crear_trabajador('recibe', rol_con_permisos('Recibe', 'muestras.crear'))
        cls.jefe, _ = crear_trabajador('jefe', rol_con_permisos('Jefe', 'muestras.crear', 'muestras.exceder'))

    def test_dentro_del_tope_pasa(self):
        _, creadas = guardar_desde_web(self.proyecto, self.recibe, _post(2))
        self.assertEqual(len(creadas), 2)

    def test_pasarse_sin_permiso_bloquea_y_no_guarda(self):
        with self.assertRaises(ExcedeMuestras) as e:
            guardar_desde_web(self.proyecto, self.recibe, _post(3))
        self.assertFalse(e.exception.puede_autorizar)
        self.assertEqual(RecepcionMuestra.objects.count(), 0)
        self.assertEqual(MuestraDetalle.objects.count(), 0)

    def test_con_permiso_pasa_y_queda_en_la_bitacora(self):
        guardar_desde_web(self.proyecto, self.jefe, _post(3, motivo='Una calicata más'))
        self.assertEqual(MuestraDetalle.objects.count(), 3)
        self.assertIn('Una calicata más', LogEntry.objects.latest('id').change_message)

    def test_sin_previstas_no_hay_tope(self):
        Proyecto.objects.filter(pk=self.proyecto.pk).update(numero_muestras=0)
        self.proyecto.refresh_from_db()
        _, creadas = guardar_desde_web(self.proyecto, self.recibe, _post(5))
        self.assertEqual(len(creadas), 5)
