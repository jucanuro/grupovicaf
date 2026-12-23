// Capacitaciones del personal (api/capacitaciones.py). Objetos delgados sobre el JSON del servidor: las reglas
// (plazos, notas, etapas, qué se puede eliminar) las decide siempre el servidor.

DateTime? _fecha(Object? v) => v == null || v == '' ? null : DateTime.tryParse('$v')?.toLocal();
double? _num(Object? v) => v is num ? v.toDouble() : double.tryParse('${v ?? ''}');
List<Map<String, dynamic>> _lista(Object? v) => [for (final x in (v as List? ?? const [])) x as Map<String, dynamic>];

const _meses = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'set', 'oct', 'nov', 'dic'];

/// «15 ene 2027».
String fechaCap(DateTime? d) => d == null ? '—' : '${d.day} ${_meses[d.month - 1]} ${d.year}';

/// «2027-01-15» para la API.
String fechaIso(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

/// «4,25».
String nota(double? n) => n == null ? '—' : n.toStringAsFixed(2).replaceAll('.', ',');

class Eleccion {
  const Eleccion(this.valor, this.texto);
  final String valor;
  final String texto;
  static List<Eleccion> lista(Object? v) => [for (final x in _lista(v)) Eleccion('${x['valor']}', '${x['texto']}')];
}

class PersonaCap {
  PersonaCap(this.j);
  final Map<String, dynamic> j;
  int get id => j['id'] as int;
  String get nombre => j['nombre'] as String? ?? '';
  String get cargo => j['cargo'] as String? ?? '';
  String get area => j['area'] as String? ?? '';
  String get correo => j['correo'] as String? ?? '';
  bool get activo => j['activo'] as bool? ?? true;
  bool get convocado => j['convocado'] as bool? ?? false;
  bool get yo => j['yo'] as bool? ?? false;
  bool get usaLims => j['usa_lims'] as bool? ?? false;
  String get detalle => [if (cargo.isNotEmpty) cargo, if (area.isNotEmpty) area, if (correo.isNotEmpty) correo].join(' · ');
  static PersonaCap? de(Object? v) => v == null ? null : PersonaCap(v as Map<String, dynamic>);
}

class CapCorta {
  CapCorta(this.j);
  final Map<String, dynamic> j;
  int get id => j['id'] as int;
  String get tema => j['tema'] as String? ?? '';
  String get tipo => j['tipo'] as String? ?? '';
  String get tipoVisible => j['tipo_visible'] as String? ?? '';
  String get clasificacion => j['clasificacion'] as String? ?? '';
  String get clasificacionVisible => j['clasificacion_visible'] as String? ?? '';
  String get estado => j['estado'] as String? ?? '';
  String get estadoVisible => j['estado_visible'] as String? ?? '';
  DateTime? get fechaProgramada => _fecha(j['fecha_programada']);
  DateTime? get fechaReal => _fecha(j['fecha_real']);
  DateTime? get fecha => _fecha(j['fecha']);
  String? get horaInicio => j['hora_inicio'] as String?;
  String get horario => j['horario'] as String? ?? '';
  String get cuando => j['cuando'] as String? ?? '';
  double get duracion => _num(j['duracion_horas']) ?? 1;
  PersonaCap? get capacitador => PersonaCap.de(j['capacitador']);
  String get capacitadorExterno => j['capacitador_externo'] as String? ?? '';
  String get nombreCapacitador => j['nombre_capacitador'] as String? ?? '—';
  bool get programada => estado == 'programada';
  bool get ejecutada => estado == 'ejecutada';
  bool get cancelada => estado == 'cancelada';

  /// Solo para la lista de «a mi cargo».
  bool get examenEntregado => j['examen_entregado'] as bool? ?? false;
  bool get examenPublicado => j['examen_publicado'] as bool? ?? false;
  bool get examenBorrador => j['examen_borrador'] as bool? ?? false;
  int get nFotos => j['fotos'] as int? ?? 0;
  bool get esTarea => j['es_tarea'] as bool? ?? false;
}

class ResultadoCap {
  ResultadoCap(this.j);
  final Map<String, dynamic> j;
  int get id => j['id'] as int;
  double? get nota => _num(j['nota']);
  bool get eficaz => j['eficaz'] as bool? ?? false;
  int get aciertos => j['aciertos'] as int? ?? 0;
  DateTime? get enviadoEn => _fecha(j['enviado_en']);
  String get retroalimentacion => j['retroalimentacion'] as String? ?? '';
  static ResultadoCap? de(Object? v) => v == null ? null : ResultadoCap(v as Map<String, dynamic>);
}

class RecuperacionCap {
  RecuperacionCap(this.j);
  final Map<String, dynamic> j;
  int get id => j['id'] as int;
  String get estado => j['estado'] as String? ?? '';
  String get estadoVisible => j['estado_visible'] as String? ?? '';
  String get justificacion => j['justificacion'] as String? ?? '';
  String get justificacionVisible => j['justificacion_visible'] as String? ?? '';
  String get modalidad => j['modalidad'] as String? ?? '';
  String get modalidadVisible => j['modalidad_visible'] as String? ?? '';
  PersonaCap? get responsable => PersonaCap.de(j['responsable']);
  DateTime? get fechaPrevista => _fecha(j['fecha_prevista']);
  DateTime? get fechaEfectiva => _fecha(j['fecha_efectiva']);
  String get recursoUrl => j['recurso_url'] as String? ?? '';
  String get observacion => j['observacion'] as String? ?? '';
  String get persona => j['persona'] as String? ?? '';
  CapCorta? get capacitacion => j['capacitacion'] == null ? null : CapCorta(j['capacitacion'] as Map<String, dynamic>);
  bool get admin => j['admin'] as bool? ?? false;
  Map<String, dynamic> get opciones => j['opciones'] as Map<String, dynamic>? ?? const {};
  static RecuperacionCap? de(Object? v) => v == null ? null : RecuperacionCap(v as Map<String, dynamic>);
}

/// Situación de la evaluación de una persona (op.situacion): sin_examen, no_aplica, esperando, abierta, vencida,
/// respondida.
class SituacionCap {
  SituacionCap(this.j);
  final Map<String, dynamic> j;
  int get convocatoriaId => j['convocatoria_id'] as int;
  String get estado => j['estado'] as String? ?? '';
  DateTime? get inicio => _fecha(j['inicio']);
  DateTime? get fin => _fecha(j['fin']);
  bool get convocado => j['convocado'] as bool? ?? true;
  bool? get asistio => j['asistio'] as bool?;
  ResultadoCap? get resultado => ResultadoCap.de(j['resultado']);
  String? get reapertura => (j['reapertura'] as Map<String, dynamic>?)?['estado'] as String?;
  CapCorta? get capacitacion => j['capacitacion'] == null ? null : CapCorta(j['capacitacion'] as Map<String, dynamic>);
  RecuperacionCap? get recuperacion => RecuperacionCap.de(j['recuperacion']);

  /// Ficha de RR. HH.
  PersonaCap? get persona => PersonaCap.de(j['persona']);
  List<String> get grupos => [for (final g in (j['grupos'] as List? ?? const [])) '$g'];
  int? get reaperturaPendienteId => j['reapertura_pendiente_id'] as int?;

  String get textoEstado => switch (estado) {
    'abierta' => 'Responder hasta el ${fechaCap(fin)}',
    'vencida' => reapertura == 'pendiente' ? 'Vencida · reapertura pedida' : 'Vencida el ${fechaCap(fin)}',
    'esperando' => 'Se habilita el ${fechaCap(inicio)}',
    'respondida' => resultado?.eficaz == true ? 'Eficaz · ${nota(resultado?.nota)}' : 'No eficaz · ${nota(resultado?.nota)}',
    'sin_examen' => 'Examen aún no publicado',
    _ => asistio == false ? 'No asistió' : 'Sin evaluación',
  };
}

class Portal {
  Portal(this.j);
  final Map<String, dynamic> j;
  List<SituacionCap> get pendientes => [for (final x in _lista(j['pendientes'])) SituacionCap(x)];
  List<SituacionCap> get mias => [for (final x in _lista(j['mias'])) SituacionCap(x)];
  List<SituacionCap> get resultados => [for (final x in _lista(j['resultados'])) SituacionCap(x)];
  List<CapCorta> get aCargo => [for (final x in _lista(j['a_cargo'])) CapCorta(x)];
  List<CapCorta> get tareas => [for (final x in _lista(j['tareas'])) CapCorta(x)];
  List<RecuperacionCap> get recuperaciones => [for (final x in _lista(j['recuperaciones'])) RecuperacionCap(x)];
  int get nPendientes => j['n_pendientes'] as int? ?? 0;
  int get avisosSinLeer => j['avisos_sin_leer'] as int? ?? 0;
}

class InicioCap {
  InicioCap(this.j);
  final Map<String, dynamic> j;
  PersonaCap get perfil => PersonaCap(j['perfil'] as Map<String, dynamic>);
  bool get esAdmin => j['es_admin'] as bool? ?? false;
  bool get veTodo => j['ve_todo'] as bool? ?? false;
  int get avisosSinLeer => j['avisos_sin_leer'] as int? ?? 0;
  int get reaperturasPendientes => j['reaperturas_pendientes'] as int? ?? 0;
}

class OpcionExamen {
  OpcionExamen(this.id, this.texto);
  final int id;
  final String texto;
}

class PreguntaExamen {
  PreguntaExamen(Map<String, dynamic> j)
    : id = j['id'] as int,
      orden = j['orden'] as int? ?? 0,
      tipo = j['tipo'] as String? ?? 'alternativas',
      texto = j['texto'] as String? ?? '',
      opciones = [for (final o in _lista(j['opciones'])) OpcionExamen(o['id'] as int, o['texto'] as String? ?? '')];
  final int id;
  final int orden;
  final String tipo;
  final String texto;
  final List<OpcionExamen> opciones;
}

/// Evaluación abierta para responder (sin la clave).
class Evaluacion {
  Evaluacion(this.j);
  final Map<String, dynamic> j;
  CapCorta get capacitacion => CapCorta(j['capacitacion'] as Map<String, dynamic>);
  SituacionCap get situacion => SituacionCap(j['situacion'] as Map<String, dynamic>);
  int get version => j['version'] as int;
  List<PreguntaExamen> get preguntas => [for (final x in _lista(j['preguntas'])) PreguntaExamen(x)];
  int get pesoReaccion => j['peso_reaccion'] as int? ?? 20;
  int get pesoConocimiento => j['peso_conocimiento'] as int? ?? 80;
  List<Eleccion> get criterios => [for (final x in _lista(j['criterios_reaccion'])) Eleccion('${x['clave']}', '${x['texto']}')];
  List<Eleccion> get escala => [for (final x in _lista(j['escala'])) Eleccion('${x['valor']}', '${x['texto']}')];
}

/// Una pregunta del editor (capacitador o RR. HH.) con su clave.
class PreguntaEditor {
  PreguntaEditor({
    this.tipo = 'alternativas',
    this.texto = '',
    this.respuestaCorta = '',
    List<String>? opciones,
    this.correcta = '',
  }) : opciones = opciones ?? ['', '', ''];
  String tipo;
  String texto;
  String respuestaCorta;
  List<String> opciones;

  /// Alternativas: índice de la correcta desde 1 («2»); V/F: «Verdadero» o «Falso».
  String correcta;

  factory PreguntaEditor.json(Map<String, dynamic> j) {
    final ops = [for (final o in (j['opciones'] as List? ?? const [])) '$o'];
    while (ops.length > 3 && ops.last.isEmpty) {
      ops.removeLast();
    }
    while (ops.length < 3) {
      ops.add('');
    }
    return PreguntaEditor(
      tipo: j['tipo'] as String? ?? 'alternativas',
      texto: j['texto'] as String? ?? '',
      respuestaCorta: j['respuesta_corta'] as String? ?? '',
      opciones: ops,
      correcta: j['correcta'] as String? ?? '',
    );
  }

  bool get completa => switch (tipo) {
    'vf' => texto.trim().isNotEmpty && correcta.isNotEmpty,
    'corta' => texto.trim().isNotEmpty && respuestaCorta.trim().isNotEmpty,
    _ => texto.trim().isNotEmpty && opciones.where((o) => o.trim().isNotEmpty).length >= 2 && correcta.isNotEmpty,
  };

  Map<String, dynamic> aJson() => {
    'tipo': tipo,
    'texto': texto,
    'respuesta_corta': respuestaCorta,
    'opciones': tipo == 'alternativas' ? opciones : const <String>[],
    'correcta': correcta,
  };
}

class EditorExamen {
  EditorExamen(this.j);
  final Map<String, dynamic> j;
  CapCorta get capacitacion => CapCorta(j['capacitacion'] as Map<String, dynamic>);
  List<PreguntaEditor> get preguntas => [for (final x in _lista(j['preguntas'])) PreguntaEditor.json(x)];
  List<Eleccion> get tipos => Eleccion.lista(j['tipos']);
  bool get publicado => j['publicado'] as bool? ?? (j['vigente'] != null);
  Map<String, dynamic>? get borrador => j['borrador'] as Map<String, dynamic>?;
  Map<String, dynamic>? get vigente => j['vigente'] as Map<String, dynamic>?;
  bool get respondido => j['respondido'] as bool? ?? false;
  bool get puedeEntregar => j['puede_entregar'] as bool? ?? false;
  bool get puedePublicar => j['puede_publicar'] as bool? ?? false;
  bool get armadoPorCapacitador => j['armado_por_capacitador'] as bool? ?? false;
  List<Evidencia> get archivos => [for (final x in _lista(j['archivos'] ?? j['archivos_capacitador'])) Evidencia(x)];
}

class Evidencia {
  Evidencia(this.j);
  final Map<String, dynamic> j;
  int get id => j['id'] as int;
  String get tipo => j['tipo'] as String? ?? '';
  String get tipoVisible => j['tipo_visible'] as String? ?? '';
  String get nombre => j['nombre'] as String? ?? '';
  bool get esImagen => j['es_imagen'] as bool? ?? false;

  /// Tipos a los que RR. HH. puede pasarla (registro firmado ↔ examen); vacío si el tipo no cambia.
  List<Eleccion> get tiposCorregir => Eleccion.lista(j['tipos_corregir']);
}

class FilaPlan extends CapCorta {
  FilaPlan(super.j);
  String get etapa => j['etapa'] as String? ?? '';
  String get clase => j['clase'] as String? ?? '';
  int get convocados => j['convocados'] as int? ?? 0;
  int get asistentes => j['asistentes'] as int? ?? 0;
  int get respondidos => j['respondidos'] as int? ?? 0;
  double? get promedio => _num(j['promedio']);
  bool get reprogramada => j['reprogramada'] as bool? ?? false;
}

class Plan {
  Plan(this.j);
  final Map<String, dynamic> j;
  int get anio => j['anio'] as int;
  int get mes => j['mes'] as int? ?? 0;
  List<FilaPlan> get filas => [for (final x in _lista(j['filas'])) FilaPlan(x)];
  int get reaperturasPendientes => j['reaperturas_pendientes'] as int? ?? 0;
  List<PersonaCap> get capacitadores => [for (final x in _lista(j['capacitadores'])) PersonaCap(x)];
}

class Opciones {
  Opciones(this.j);
  final Map<String, dynamic> j;
  List<PersonaCap> get personas => [for (final x in _lista(j['personas'])) PersonaCap(x)];
  List<PersonaCap> get delLims => [for (final x in _lista(j['del_lims'])) PersonaCap(x)];
  List<Eleccion> get tipos => Eleccion.lista(j['tipos']);
  List<Eleccion> get clasificaciones => Eleccion.lista(j['clasificaciones']);
  List<Eleccion> get categoriasReprogramacion => Eleccion.lista(j['categorias_reprogramacion']);
  List<String> get etapas => [for (final e in (j['etapas'] as List? ?? const [])) '$e'];
  List<Eleccion> get meses => Eleccion.lista(j['meses']);
}

class Ficha extends FilaPlan {
  Ficha(super.j);
  String get claseEtapa => j['clase_etapa'] as String? ?? '';
  int get elegibles => j['elegibles'] as int? ?? 0;
  bool get completo => j['completo'] as bool? ?? false;
  double? get umbral => _num(j['umbral']);
  int get pesoReaccion => j['peso_reaccion'] as int? ?? 20;
  int get diasVentana => j['dias_ventana'] as int? ?? 5;
  Map<String, dynamic>? get examen => j['examen'] as Map<String, dynamic>?;
  Map<String, dynamic>? get borrador => j['borrador'] as Map<String, dynamic>?;
  List<SituacionCap> get personas => [for (final x in _lista(j['personas'])) SituacionCap(x)];
  List<Map<String, dynamic>> get grupos => _lista(j['grupos']);
  List<Evidencia> get fotos => [for (final x in _lista(j['fotos'])) Evidencia(x)];
  List<Evidencia> get evidencias => [for (final x in _lista(j['evidencias'])) Evidencia(x)];
  List<Map<String, dynamic>> get reprogramaciones => _lista(j['reprogramaciones']);
  List<Map<String, dynamic>> get eventos => _lista(j['eventos']);
  int get anulados => j['anulados'] as int? ?? 0;
  Map<String, dynamic> get puede => j['puede'] as Map<String, dynamic>? ?? const {};
  bool puedeHacer(String accion) => puede[accion] as bool? ?? false;
  String get motivoNoEliminable => j['motivo_no_eliminable'] as String? ?? '';
  List<int> get convocadosIds => [
    for (final p in personas)
      if (p.convocado && p.persona != null) p.persona!.id,
  ];
}

class DetalleResultado {
  DetalleResultado(this.j);
  final Map<String, dynamic> j;
  ResultadoCap get resultado => ResultadoCap(j);
  PersonaCap get persona => PersonaCap(j['persona'] as Map<String, dynamic>);
  CapCorta get capacitacion => CapCorta(j['capacitacion'] as Map<String, dynamic>);
  List<Map<String, dynamic>> get reaccion => _lista(j['reaccion']);
  List<Map<String, dynamic>> get respuestas => _lista(j['respuestas']);
  String get implementacion => j['implementacion'] as String? ?? '';
  bool get puedeRetroalimentar => j['puede_retroalimentar'] as bool? ?? false;
  int get pesoReaccion => j['peso_reaccion'] as int? ?? 20;
}

class Aviso {
  Aviso(this.j);
  final Map<String, dynamic> j;
  int get id => j['id'] as int;
  String get titulo => j['titulo'] as String? ?? '';
  String get texto => j['texto'] as String? ?? '';
  DateTime? get creado => _fecha(j['creado']);
  bool get leido => j['leido'] as bool? ?? false;
  int? get capacitacionId => j['capacitacion_id'] as int?;
  String? get pantalla => (j['destino'] as Map<String, dynamic>?)?['pantalla'] as String?;
  int? get destinoId => (j['destino'] as Map<String, dynamic>?)?['id'] as int?;
}

class Evento {
  Evento(this.j);
  final Map<String, dynamic> j;
  String get accion => j['accion'] as String? ?? '';
  String get actor => j['actor'] as String? ?? '';
  DateTime? get momento => _fecha(j['momento']);
  String? get tema => (j['capacitacion'] as Map<String, dynamic>?)?['tema'] as String?;
  int? get capacitacionId => (j['capacitacion'] as Map<String, dynamic>?)?['id'] as int?;
  Map<String, dynamic> get cambios => j['cambios'] as Map<String, dynamic>? ?? const {};
  String get textoCambios => [
    for (final e in cambios.entries)
      if (e.value is List && (e.value as List).length == 2)
        '${e.key}: ${[for (final x in e.value as List)
          if ('$x'.isNotEmpty) '$x'].join(' → ')}',
  ].join(' · ');
}

class Indicadores {
  Indicadores(this.j);
  final Map<String, dynamic> j;
  int get anio => j['anio'] as int;
  int get mes => j['mes'] as int? ?? 0;
  String get tipo => j['tipo'] as String? ?? '';
  String get nombreMes => j['nombre_mes'] as String? ?? '';
  List<int> get anios => [for (final a in (j['anios'] as List? ?? const [])) a as int];
  List<Map<String, dynamic>> get anillos => _lista(j['anillos']);
  List<Map<String, dynamic>> get barras => _lista(j['barras']);
  Map<String, dynamic> get asistencia => j['asistencia'] as Map<String, dynamic>? ?? const {};
  List<Map<String, dynamic>> get porCapacitacion => _lista(j['por_capacitacion']);
  List<Map<String, dynamic>> get porParticipante => _lista(j['por_participante']);
  List<Map<String, dynamic>> get metricas => _lista(j['metricas']);
  String get metrica => j['metrica'] as String? ?? 'all';
  String get nombreMetrica => j['nombre_metrica'] as String? ?? '';
  List<Map<String, dynamic>> get casos => _lista(j['casos']);
  List<Map<String, dynamic>> get motivos => _lista(j['motivos']);
  int get nPosterg => j['n_posterg'] as int? ?? 0;
  int get nAfectadas => j['n_afectadas'] as int? ?? 0;
  List<Eleccion> get tipos => Eleccion.lista(j['tipos']);
}

class FilaInasistencia {
  FilaInasistencia(this.j);
  final Map<String, dynamic> j;
  PersonaCap get persona => PersonaCap(j['persona'] as Map<String, dynamic>);
  CapCorta get capacitacion => CapCorta(j['capacitacion'] as Map<String, dynamic>);
  String get estado => j['estado'] as String? ?? '';
  String get justificacion => j['justificacion'] as String? ?? '';
  String get detalle => j['detalle'] as String? ?? '';
  RecuperacionCap? get recuperacion => RecuperacionCap.de(j['recuperacion']);
}

class Configuracion {
  Configuracion(this.j);
  final Map<String, dynamic> j;
  int get pesoReaccion => j['peso_reaccion'] as int? ?? 20;
  double get umbral => _num(j['umbral']) ?? 4;
  int get mesesEspera => j['meses_espera'] as int? ?? 1;
  int get diasVentana => j['dias_ventana'] as int? ?? 5;
  int get diasRecordatorio => j['dias_recordatorio'] as int? ?? 0;
  List<Eleccion> get recordatorios => Eleccion.lista(j['recordatorios']);
}
