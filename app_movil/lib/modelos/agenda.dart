/// Modelos de la agenda (api/agenda.py): calendarios y actividades del LIMS.
library;

String _txt(Object? v) => (v as String?) ?? '';

/// «#B91C1C» → 0xFFB91C1C (azul si no se entiende).
int argbDe(String color) {
  final h = color.replaceAll('#', '');
  return h.length == 6 ? int.tryParse('FF$h', radix: 16) ?? 0xFF2563EB : 0xFF2563EB;
}

class CalendarioAgenda {
  const CalendarioAgenda(this.id, this.nombre, this.color, {this.personal = false, this.puedeCrear = false});
  final int id;
  final String nombre, color;
  final bool personal, puedeCrear;

  int get argb => argbDe(color);

  factory CalendarioAgenda.json(Map<String, dynamic> j) => CalendarioAgenda(
    j['id'] as int,
    _txt(j['nombre']),
    _txt(j['color']),
    personal: j['tipo'] == 'PERSONAL' || j['tipo'] == 'personal',
    puedeCrear: j['puede_crear'] == true,
  );
}

class Invitado {
  const Invitado(this.trabajadorId, this.nombre, {this.confirmado = false});
  final int trabajadorId;
  final String nombre;
  final bool confirmado;

  factory Invitado.json(Map<String, dynamic> j) =>
      Invitado(j['trabajador_id'] as int, _txt(j['nombre']), confirmado: j['confirmado'] == true);
}

class Actividad {
  const Actividad({
    required this.id,
    required this.titulo,
    required this.descripcion,
    required this.clase,
    required this.claseVisible,
    required this.estado,
    required this.estadoVisible,
    required this.prioridad,
    required this.prioridadVisible,
    required this.calendario,
    required this.inicio,
    required this.fin,
    required this.todoElDia,
    required this.ubicacion,
    required this.enlace,
    required this.automatica,
    required this.participantes,
    required this.recordatorios,
    required this.puedeEditar,
  });

  final int id;
  final String titulo, descripcion, clase, claseVisible, estado, estadoVisible, prioridad, prioridadVisible, ubicacion, enlace;
  final CalendarioAgenda? calendario;
  final DateTime inicio, fin;
  final bool todoElDia, automatica, puedeEditar;
  final List<Invitado> participantes;
  final List<int> recordatorios;

  bool get completada => estado == 'COMPLETADA';
  bool get cancelada => estado == 'CANCELADA';

  /// ¿Cae este día (en hora local)? Las de varios días salen en cada uno.
  bool caeEn(DateTime dia) {
    final d0 = DateTime(dia.year, dia.month, dia.day);
    final d1 = d0.add(const Duration(days: 1));
    // Una actividad que termina justo a las 00:00 no cuenta para ese día.
    return inicio.isBefore(d1) && (fin.isAfter(d0) || (fin == inicio && !inicio.isBefore(d0)));
  }

  factory Actividad.json(Map<String, dynamic> j) {
    final cal = j['calendario'] as Map<String, dynamic>?;
    return Actividad(
      id: j['id'] as int,
      titulo: _txt(j['titulo']),
      descripcion: _txt(j['descripcion']),
      clase: _txt(j['clase']),
      claseVisible: _txt(j['clase_visible']),
      estado: _txt(j['estado']),
      estadoVisible: _txt(j['estado_visible']),
      prioridad: _txt(j['prioridad']),
      prioridadVisible: _txt(j['prioridad_visible']),
      calendario: cal == null ? null : CalendarioAgenda.json(cal),
      inicio: DateTime.parse(j['inicio'] as String).toLocal(),
      fin: DateTime.parse(j['fin'] as String).toLocal(),
      todoElDia: j['todo_el_dia'] == true,
      ubicacion: _txt(j['ubicacion']),
      enlace: _txt(j['enlace']),
      automatica: j['automatica'] == true,
      participantes: [for (final p in (j['participantes'] as List? ?? const [])) Invitado.json(p as Map<String, dynamic>)],
      recordatorios: [for (final m in (j['recordatorios'] as List? ?? const [])) m as int],
      puedeEditar: j['puede_editar'] == true,
    );
  }
}

/// Lo que se manda al crear o editar (solo lo no nulo en una edición).
class BorradorActividad {
  BorradorActividad({
    this.titulo = '',
    this.descripcion = '',
    DateTime? inicio,
    DateTime? fin,
    this.todoElDia = false,
    this.calendarioId,
    this.clase = 'OTRO',
    this.prioridad = 'MEDIA',
    this.ubicacion = '',
    List<Invitado>? participantes,
    List<int>? recordatorios,
  }) : inicio = inicio ?? _proximaHora(),
       fin = fin ?? (inicio ?? _proximaHora()).add(const Duration(hours: 1)),
       participantes = participantes ?? [],
       recordatorios = recordatorios ?? [30];

  String titulo, descripcion, clase, prioridad, ubicacion;
  DateTime inicio, fin;
  bool todoElDia;
  int? calendarioId;
  List<Invitado> participantes;
  List<int> recordatorios;

  static DateTime _proximaHora() {
    final a = DateTime.now().add(const Duration(hours: 1));
    return DateTime(a.year, a.month, a.day, a.hour);
  }

  factory BorradorActividad.de(Actividad a) => BorradorActividad(
    titulo: a.titulo,
    descripcion: a.descripcion,
    inicio: a.inicio,
    fin: a.fin,
    todoElDia: a.todoElDia,
    calendarioId: a.calendario?.id,
    clase: a.clase,
    prioridad: a.prioridad,
    ubicacion: a.ubicacion,
    participantes: [...a.participantes],
    recordatorios: [...a.recordatorios],
  );

  Map<String, dynamic> json() => {
    'titulo': titulo.trim(),
    'descripcion': descripcion.trim(),
    'inicio': inicio.toUtc().toIso8601String(),
    'fin': fin.toUtc().toIso8601String(),
    'todo_el_dia': todoElDia,
    'calendario_id': calendarioId,
    'clase': clase,
    'prioridad': prioridad,
    'ubicacion': ubicacion.trim(),
    'participantes': [for (final p in participantes) p.trabajadorId],
    'recordatorios': recordatorios,
  };
}
