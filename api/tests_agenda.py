"""Pruebas de la agenda en la app (api/agenda.py): las mismas reglas de visibilidad y permisos del calendario web."""
from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from actividades.models import CalendarioActividad, CalendarioCategoria, CalendarioMiembro
from trabajadores.testing import crear_trabajador, rol_con_permisos


# La API solo existe en el host del LIMS: sin esto las pruebas fallan con SITE_ROLE=web (CI).
@override_settings(ROOT_URLCONF='grupovicaf.urls_lab')
class BaseAgenda(TestCase):
    def setUp(self):
        full = rol_con_permisos('Agenda completa', 'calendario.ver', 'calendario.crear', 'calendario.editar',
                                'calendario.eliminar')
        solo_ver = rol_con_permisos('Solo ver', 'calendario.ver')
        self.ana, self.perfil_ana = crear_trabajador('ana', full, 'Ana Quispe')
        self.beto, self.perfil_beto = crear_trabajador('beto', full, 'Beto Díaz')
        self.lector, _ = crear_trabajador('lector', solo_ver)
        self.sin, _ = crear_trabajador('sin', rol_con_permisos('Sin agenda', 'correo.ver'))
        self.api = APIClient()
        self.equipo = CalendarioCategoria.objects.create(nombre='Laboratorio', color='#2563eb')
        self.privado_ana = CalendarioCategoria.objects.create(
            nombre='Mi agenda', tipo=CalendarioCategoria.TIPO_PERSONAL, propietario=self.ana)
        self.ahora = timezone.now().replace(minute=0, second=0, microsecond=0)

    def como(self, u):
        self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(u).access_token}')
        return self.api

    def url(self, n, *a):
        return reverse(f'api:{n}', args=a)

    def evento(self, **kw):
        kw.setdefault('titulo', 'Reunión')
        kw.setdefault('fecha_inicio', self.ahora + timedelta(hours=1))
        kw.setdefault('fecha_fin', self.ahora + timedelta(hours=2))
        kw.setdefault('creado_por', self.ana)
        kw.setdefault('categoria', self.equipo)
        return CalendarioActividad.objects.create(**kw)

    def cuerpo(self, **kw):
        d = {'titulo': 'Visita a obra', 'inicio': (self.ahora + timedelta(days=1)).isoformat(),
             'fin': (self.ahora + timedelta(days=1, hours=1)).isoformat(), 'calendario_id': self.equipo.pk}
        d.update(kw)
        return d


class VerTests(BaseAgenda):
    def test_sin_permiso_403_y_sin_token_401(self):
        self.assertEqual(self.api.get(self.url('agenda_actividades')).status_code, 401)
        self.assertEqual(self.como(self.sin).get(self.url('agenda_actividades')).status_code, 403)
        self.assertEqual(self.como(self.sin).get(self.url('agenda_calendarios')).status_code, 403)

    def test_calendarios_y_puede_crear(self):
        r = self.como(self.lector).get(self.url('agenda_calendarios'))
        self.assertEqual([c['nombre'] for c in r.json()], ['Laboratorio'])  # el personal de Ana no se ve
        self.assertFalse(r.json()[0]['puede_crear'])
        r = self.como(self.ana).get(self.url('agenda_calendarios'))
        self.assertEqual({c['nombre'] for c in r.json()}, {'Laboratorio', 'Mi agenda'})
        self.assertTrue(all(c['puede_crear'] for c in r.json()))

    def test_lista_por_rango_y_oculta_personal_ajeno(self):
        self.evento(titulo='Hoy')
        self.evento(titulo='Lejos', fecha_inicio=self.ahora + timedelta(days=20), fecha_fin=self.ahora + timedelta(days=20, hours=1))
        self.evento(titulo='Privado', categoria=self.privado_ana)
        r = self.como(self.beto).get(self.url('agenda_actividades'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual([a['titulo'] for a in r.json()], ['Hoy', 'Lejos'])
        r = self.como(self.beto).get(self.url('agenda_actividades'), {
            'desde': self.ahora.isoformat(), 'hasta': (self.ahora + timedelta(days=2)).isoformat()})
        self.assertEqual([a['titulo'] for a in r.json()], ['Hoy'])
        r = self.como(self.ana).get(self.url('agenda_actividades'))
        self.assertIn('Privado', [a['titulo'] for a in r.json()])

    def test_rango_demasiado_largo_o_invalido(self):
        api = self.como(self.ana)
        r = api.get(self.url('agenda_actividades'), {'desde': self.ahora.isoformat(),
                                                       'hasta': (self.ahora + timedelta(days=200)).isoformat()})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(api.get(self.url('agenda_actividades'), {'desde': 'mañana'}).status_code, 400)

    def test_con_participantes_solo_ellos_y_quien_la_creo(self):
        e = self.evento(titulo='Solo ellas')
        e.participantes.create(trabajador=self.perfil_ana, rol='RESPONSABLE')
        e.creado_por = self.ana
        e.save()
        self.assertEqual(self.como(self.beto).get(self.url('agenda_actividad', e.pk)).status_code, 404)
        self.assertEqual(self.como(self.ana).get(self.url('agenda_actividad', e.pk)).status_code, 200)

    def test_personal_ajeno_404_aunque_exista(self):
        e = self.evento(categoria=self.privado_ana)
        self.assertEqual(self.como(self.beto).get(self.url('agenda_actividad', e.pk)).status_code, 404)


class CrearEditarTests(BaseAgenda):
    def test_crear_con_participantes_y_recordatorios(self):
        r = self.como(self.ana).post(self.url('agenda_actividades'), self.cuerpo(
            participantes=[self.perfil_beto.pk], recordatorios=[15, 60], clase='VISITA', ubicacion='Obra Baños'), format='json')
        self.assertEqual(r.status_code, 201, r.content)
        d = r.json()
        self.assertEqual(d['clase_visible'], 'Visita')
        self.assertEqual(d['recordatorios'], [15, 60])
        self.assertEqual([p['nombre'] for p in d['participantes']], [str(self.perfil_beto)])
        a = CalendarioActividad.objects.get(pk=d['id'])
        self.assertEqual((a.creado_por, a.tipo, a.cliente_nombre_manual), (self.ana, 'MANUAL', 'Actividad interna'))
        # con participantes, quien no participa no la ve
        self.assertEqual(self.como(self.beto).get(self.url('agenda_actividad', a.pk)).status_code, 200)
        self.assertEqual(self.como(self.lector).get(self.url('agenda_actividad', a.pk)).status_code, 404)

    def test_validaciones(self):
        api = self.como(self.ana)
        malo = lambda **kw: api.post(self.url('agenda_actividades'), self.cuerpo(**kw), format='json')  # noqa: E731
        self.assertEqual(malo(titulo='<b>x</b>').status_code, 400)
        self.assertEqual(malo(fin=(self.ahora - timedelta(days=1)).isoformat()).status_code, 400)
        self.assertEqual(malo(clase='ENSAYO').status_code, 400)  # el ensayo se crea desde su proyecto
        self.assertEqual(malo(participantes=[99999]).status_code, 400)
        self.assertEqual(malo(calendario_id=self.privado_ana.pk + 99).status_code, 400)

    def test_lector_no_crea_ni_edita_ni_elimina(self):
        api = self.como(self.lector)
        self.assertEqual(api.post(self.url('agenda_actividades'), self.cuerpo(), format='json').status_code, 403)
        e = self.evento()
        self.assertEqual(api.patch(self.url('agenda_actividad', e.pk), {'titulo': 'X'}, format='json').status_code, 403)
        self.assertEqual(api.delete(self.url('agenda_actividad', e.pk)).status_code, 403)
        self.assertTrue(CalendarioActividad.objects.filter(pk=e.pk).exists())

    def test_calendario_con_miembros_sin_permiso_de_crear(self):
        cerrado = CalendarioCategoria.objects.create(nombre='Gerencia')
        CalendarioMiembro.objects.create(calendario=cerrado, user=self.beto, puede_crear=False)
        r = self.como(self.beto).post(self.url('agenda_actividades'), self.cuerpo(calendario_id=cerrado.pk), format='json')
        self.assertEqual(r.status_code, 403)

    def test_editar_parcial_completar_y_eliminar(self):
        e = self.evento()
        e.participantes.create(trabajador=self.perfil_beto)
        api = self.como(self.ana)
        r = api.patch(self.url('agenda_actividad', e.pk), {'estado': 'COMPLETADA'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        e.refresh_from_db()
        self.assertEqual((e.estado, e.titulo, e.actualizado_por), ('COMPLETADA', 'Reunión', self.ana))
        self.assertEqual(e.participantes.count(), 1)  # no tocó lo que no se envió
        r = api.patch(self.url('agenda_actividad', e.pk), {'titulo': 'Reunión con Frank', 'participantes': []}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(e.participantes.count(), 0)
        self.assertEqual(api.delete(self.url('agenda_actividad', e.pk)).status_code, 204)
        self.assertFalse(CalendarioActividad.objects.filter(pk=e.pk).exists())

    def test_automatica_sin_edicion_manual(self):
        e = self.evento(es_automatica=True, permite_edicion_manual=False, tipo='SISTEMA')
        api = self.como(self.ana)
        self.assertFalse(api.get(self.url('agenda_actividad', e.pk)).json()['puede_editar'])
        self.assertEqual(api.patch(self.url('agenda_actividad', e.pk), {'titulo': 'X'}, format='json').status_code, 403)
        self.assertEqual(api.delete(self.url('agenda_actividad', e.pk)).status_code, 403)

    def test_personas_para_invitar(self):
        r = self.como(self.ana).get(self.url('agenda_personas'))
        self.assertIn('Beto Díaz', [p['nombre'] for p in r.json()])
