import '../modelos/agenda.dart';
import 'cliente.dart';

/// Llamadas de la agenda (api/agenda.py). El servidor decide quién ve qué y quién puede editar.
class AgendaApi {
  AgendaApi(this.c);
  final ApiCliente c;

  Future<List<CalendarioAgenda>> calendarios() async =>
      ((await c.get('agenda/calendarios/')) as List).map((e) => CalendarioAgenda.json(e as Map<String, dynamic>)).toList();

  Future<List<Invitado>> personas() async =>
      ((await c.get('agenda/personas/')) as List).map((e) => Invitado.json(e as Map<String, dynamic>)).toList();

  /// Actividades que tocan el rango [desde, hasta] (el servidor admite hasta 62 días).
  Future<List<Actividad>> actividades(DateTime desde, DateTime hasta) async => ((await c.get(
    'agenda/actividades/',
    query: {'desde': desde.toUtc().toIso8601String(), 'hasta': hasta.toUtc().toIso8601String()},
  )) as List).map((e) => Actividad.json(e as Map<String, dynamic>)).toList();

  Future<Actividad> crear(BorradorActividad b) async =>
      Actividad.json(await c.post('agenda/actividades/', b.json()) as Map<String, dynamic>);

  Future<Actividad> editar(int id, Map<String, dynamic> cambios) async =>
      Actividad.json(await c.patch('agenda/actividades/$id/', cambios) as Map<String, dynamic>);

  Future<void> eliminar(int id) => c.delete('agenda/actividades/$id/');
}
