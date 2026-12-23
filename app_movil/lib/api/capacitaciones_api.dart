import '../modelos/capacitaciones.dart';
import 'cliente.dart';

/// Capacitaciones del personal (api/capacitaciones.py). La app no tiene reglas propias: notas, plazos, etapas y
/// permisos los decide el servidor con las mismas funciones de capacitaciones de escritorio.
class CapacitacionesApi {
  CapacitacionesApi(this.c);
  final ApiCliente c;

  static const _b = 'capacitaciones';

  Future<InicioCap> inicio() async => InicioCap(await c.get('$_b/inicio/') as Map<String, dynamic>);
  Future<Portal> portal() async => Portal(await c.get('$_b/portal/') as Map<String, dynamic>);

  // Trabajador
  Future<Evaluacion> evaluacion(int convocatoriaId) async =>
      Evaluacion(await c.get('$_b/mis/$convocatoriaId/examen/') as Map<String, dynamic>);

  /// [reaccion]: 5 valores de 1 a 5; [respuestas]: {id de pregunta: id de opción o texto}.
  Future<ResultadoCap> responder(
    int convocatoriaId, {
    required int version,
    required List<int> reaccion,
    required Map<String, String> respuestas,
    required String implementacion,
  }) async {
    final r = await c.post('$_b/mis/$convocatoriaId/examen/', {
      'version': version,
      'reaccion': reaccion,
      'respuestas': respuestas,
      'implementacion': implementacion,
    });
    return ResultadoCap((r as Map<String, dynamic>)['resultado'] as Map<String, dynamic>);
  }

  Future<String> pedirReapertura(int convocatoriaId) async => _detalle(await c.post('$_b/mis/$convocatoriaId/reapertura/'));

  // Capacitador
  Future<Map<String, dynamic>> datosEjecucion(int capId) async =>
      await c.get('$_b/dictar/$capId/ejecucion/') as Map<String, dynamic>;

  Future<String> registrarEjecucion(
    int capId, {
    required DateTime fechaReal,
    required List<int> asistentes,
    required List<ArchivoSubir> fotos,
    required ArchivoSubir registro,
  }) async => _detalle(
    await c.multipart(
      '$_b/dictar/$capId/ejecucion/',
      {'fecha_real': fechaIso(fechaReal), 'asistentes': asistentes},
      [
        for (final f in fotos) ArchivoSubir('fotos', f.nombre, f.bytes),
        ArchivoSubir('registro', registro.nombre, registro.bytes),
      ],
    ),
  );

  Future<String> agregarFotos(int capId, List<ArchivoSubir> fotos) async => _detalle(
    await c.multipart('$_b/plan/$capId/fotos/', const {}, [for (final f in fotos) ArchivoSubir('fotos', f.nombre, f.bytes)]),
  );

  Future<EditorExamen> examenCapacitador(int capId) async =>
      EditorExamen(await c.get('$_b/dictar/$capId/examen/') as Map<String, dynamic>);

  /// [accion]: borrador o entregar.
  Future<String> guardarExamenCapacitador(int capId, String accion, List<PreguntaEditor> preguntas) async => _detalle(
    await c.post('$_b/dictar/$capId/examen/', {
      'accion': accion,
      'preguntas': [for (final p in preguntas) p.aJson()],
    }),
  );

  Future<String> entregarArchivoExamen(int capId, ArchivoSubir archivo) async => _detalle(
    await c.multipart(
      '$_b/dictar/$capId/examen/',
      {'accion': 'archivo'},
      [ArchivoSubir('examen', archivo.nombre, archivo.bytes)],
    ),
  );

  // Recuperaciones, evidencias y avisos
  Future<RecuperacionCap> recuperacion(int id) async =>
      RecuperacionCap(await c.get('$_b/recuperaciones/$id/') as Map<String, dynamic>);

  Future<String> guardarRecuperacion(int id, Map<String, Object?> campos, {ArchivoSubir? archivo}) async => _detalle(
    await c.multipart('$_b/recuperaciones/$id/', campos, [
      if (archivo != null) ArchivoSubir('archivo', archivo.nombre, archivo.bytes),
    ]),
  );

  Future<List<int>> evidencia(int id) => c.bytes('$_b/evidencias/$id/');
  Future<void> quitarFoto(int id) async => c.delete('$_b/evidencias/$id/');

  /// Solo RR. HH.: reemplaza el archivo y/o cambia el tipo (registro firmado ↔ examen) con motivo; nada se borra.
  Future<String> corregirEvidencia(int id, {required String motivo, String? tipo, ArchivoSubir? archivo}) async => _detalle(
    await c.multipart(
      '$_b/evidencias/$id/',
      {'motivo': motivo, 'tipo': ?tipo},
      [if (archivo != null) ArchivoSubir('archivo', archivo.nombre, archivo.bytes)],
    ),
  );

  Future<(List<Aviso>, int, int)> avisos({bool soloSinLeer = false, int desde = 0}) async {
    final r = await c.get('$_b/avisos/', query: {if (soloSinLeer) 'solo': 'sin_leer', 'desde': '$desde'}) as Map<String, dynamic>;
    return (
      [for (final a in r['avisos'] as List) Aviso(a as Map<String, dynamic>)],
      r['total'] as int? ?? 0,
      r['sin_leer'] as int? ?? 0,
    );
  }

  Future<void> marcarAviso(int id, bool leido) async => c.post('$_b/avisos/$id/leido/', {'leido': leido});
  Future<void> marcarTodosLeidos() async => c.post('$_b/avisos/todos-leidos/');

  // RR. HH.
  Future<Opciones> opciones() async => Opciones(await c.get('$_b/opciones/') as Map<String, dynamic>);

  Future<Plan> plan({int? anio, int mes = 0, String q = '', String tipo = '', String clase = '', String estado = ''}) async =>
      Plan(
        await c.get(
          '$_b/plan/',
          query: {
            'anio': ?anio?.toString(),
            if (mes > 0) 'mes': '$mes',
            if (q.isNotEmpty) 'q': q,
            if (tipo.isNotEmpty) 'tipo': tipo,
            if (clase.isNotEmpty) 'clase': clase,
            if (estado.isNotEmpty) 'estado': estado,
          },
        ) as Map<String, dynamic>,
      );

  /// Programa (sin [id]) o edita. [datos]: tema, clasificacion, tipo, duracion_horas, fecha_programada, capacitador,
  /// capacitador_externo, convocados, del_lims, todos, por_correo (mismos nombres que la web).
  Future<(int, String)> guardarCapacitacion(Map<String, Object?> datos, {int? id}) async {
    final r = (id == null ? await c.post('$_b/plan/', datos) : await c.put('$_b/plan/$id/', datos)) as Map<String, dynamic>;
    return (r['id'] as int, r['detail'] as String? ?? 'Guardado.');
  }

  Future<Ficha> ficha(int id) async => Ficha(await c.get('$_b/plan/$id/') as Map<String, dynamic>);

  Future<String> reprogramar(
    int id, {
    required DateTime fecha,
    String? hora,
    required String categoria,
    required String motivo,
    String detalle = '',
  }) async => _detalle(
    await c.post('$_b/plan/$id/reprogramar/', {
      'fecha_nueva': fechaIso(fecha),
      'hora_nueva': ?hora,
      'categoria': categoria,
      'motivo': motivo,
      'detalle': detalle,
    }),
  );

  Future<String> definirHora(int id, String hora) async => _detalle(await c.post('$_b/plan/$id/hora/', {'hora_inicio': hora}));
  Future<String> cancelar(int id, String motivo) async => _detalle(await c.post('$_b/plan/$id/cancelar/', {'motivo': motivo}));
  Future<String> eliminar(int id, String motivo) async => _detalle(await c.post('$_b/plan/$id/eliminar/', {'motivo': motivo}));
  Future<String> reabrirVencidas(int id) async => _detalle(await c.post('$_b/plan/$id/reabrir/'));

  Future<EditorExamen> examenAdmin(int id) async => EditorExamen(await c.get('$_b/plan/$id/examen/') as Map<String, dynamic>);

  /// [accion]: guardar o publicar. Puede lanzar 409 con `codigo` necesita_confirmacion / plazo_vencido.
  Future<String> guardarExamenAdmin(int id, String accion, List<PreguntaEditor> preguntas, {bool confirmar = false}) async =>
      _detalle(
        await c.post('$_b/plan/$id/examen/', {
          'accion': accion,
          'preguntas': [for (final p in preguntas) p.aJson()],
          'confirmar': confirmar,
        }),
      );

  Future<DetalleResultado> resultado(int id) async =>
      DetalleResultado(await c.get('$_b/resultados/$id/') as Map<String, dynamic>);
  Future<String> retroalimentar(int id, String texto) async =>
      _detalle(await c.post('$_b/resultados/$id/retroalimentacion/', {'retroalimentacion': texto}));
  Future<String> resolverReapertura(int id, bool aprobar) async =>
      _detalle(await c.post('$_b/reaperturas/$id/', {'accion': aprobar ? 'aprobar' : 'rechazar'}));
  Future<String> ampliarPlazo(int convocatoriaId, DateTime desde) async =>
      _detalle(await c.post('$_b/convocatorias/$convocatoriaId/ampliar/', {'desde': fechaIso(desde)}));

  Future<(List<PersonaCap>, List<PersonaCap>)> personal({String estado = 'activos', String q = ''}) async {
    final r = await c.get('$_b/personal/', query: {'estado': estado, if (q.isNotEmpty) 'q': q}) as Map<String, dynamic>;
    return (
      [for (final p in r['personas'] as List) PersonaCap(p as Map<String, dynamic>)],
      [for (final p in r['del_lims'] as List) PersonaCap(p as Map<String, dynamic>)],
    );
  }

  Future<String> altaPersona(Map<String, Object?> datos) async => _detalle(await c.post('$_b/personal/', datos));
  Future<String> editarPersona(int id, Map<String, Object?> datos) async => _detalle(await c.put('$_b/personal/$id/', datos));
  Future<String> estadoPersona(int id, bool activo) async => _detalle(await c.post('$_b/personal/$id/', {'activo': activo}));

  Future<(List<Evento>, int)> historial({String q = '', int desde = 0}) async {
    final r = await c.get('$_b/historial/', query: {if (q.isNotEmpty) 'q': q, 'desde': '$desde'}) as Map<String, dynamic>;
    return ([for (final e in r['eventos'] as List) Evento(e as Map<String, dynamic>)], r['total'] as int? ?? 0);
  }

  Future<Indicadores> indicadores({int? anio, int mes = 0, String tipo = '', String metrica = 'all'}) async => Indicadores(
    await c.get(
      '$_b/indicadores/',
      query: {'anio': ?anio?.toString(), if (mes > 0) 'mes': '$mes', if (tipo.isNotEmpty) 'tipo': tipo, 'metrica': metrica},
    ) as Map<String, dynamic>,
  );

  Future<(List<FilaInasistencia>, Map<String, dynamic>)> inasistencias({String q = '', String estado = ''}) async {
    final r = await c.get(
      '$_b/inasistencias/',
      query: {if (q.isNotEmpty) 'q': q, if (estado.isNotEmpty) 'estado': estado},
    ) as Map<String, dynamic>;
    return ([for (final f in r['filas'] as List) FilaInasistencia(f as Map<String, dynamic>)], r);
  }

  Future<Configuracion> configuracion() async => Configuracion(await c.get('$_b/configuracion/') as Map<String, dynamic>);
  Future<String> guardarConfiguracion(Map<String, Object?> datos) async => _detalle(await c.put('$_b/configuracion/', datos));

  Future<String> expedientesLote({required int anio, int mes = 0}) async =>
      _detalle(await c.post('$_b/expedientes/', {'anio': anio, if (mes > 0) 'mes': mes}));

  /// Enlace firmado de un solo uso (60 s) para abrir una descarga de la web en el navegador.
  Future<String> enlace(String destino) async =>
      ((await c.post('$_b/enlace/', {'destino': destino})) as Map<String, dynamic>)['url'] as String;

  static String _detalle(Object? r) => r is Map && r['detail'] is String ? r['detail'] as String : 'Listo.';
}
