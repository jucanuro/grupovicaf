import '../modelos/dashboard.dart';
import '../modelos/ensayos.dart';
import '../modelos/muestras.dart';
import '../modelos/panel.dart';
import '../modelos/programa.dart';
import '../modelos/registro.dart';
import 'cliente.dart';

/// Llamadas del LIMS (api/dashboard.py y, después, muestras). Sin reglas propias: todo sale del servidor.
class LimsApi {
  LimsApi(this.c);
  final ApiCliente c;

  /// [periodo]: mes, 6m, 12m o rango (con [desde] y [hasta]).
  Future<Dashboard> dashboard({String periodo = '6m', DateTime? desde, DateTime? hasta}) async {
    String fecha(DateTime d) => d.toIso8601String().substring(0, 10);
    final query = {
      'periodo': periodo,
      if (periodo == 'rango' && desde != null) 'desde': fecha(desde),
      if (periodo == 'rango' && hasta != null) 'hasta': fecha(hasta),
    };
    return Dashboard.json(await c.get('lims/dashboard/', query: query) as Map<String, dynamic>);
  }

  /// Panel de proyectos (como el de escritorio). [periodo]: hoy, todas o rango.
  Future<PaginaPanel> panel({String q = '', String tab = 'todos', String periodo = 'hoy', int pagina = 1}) async =>
      PaginaPanel.json(
        await c.get(
          'lims/panel/proyectos/',
          query: {'pagina': '$pagina', 'tab': tab, 'periodo': periodo, if (q.isNotEmpty) 'q': q},
        ) as Map<String, dynamic>,
      );

  Future<ProyectoPanel> proyectoPanel(int id) async =>
      ProyectoPanel.json(await c.get('lims/panel/proyectos/$id/') as Map<String, dynamic>);

  /// Corrige las muestras previstas del proyecto (la cotización cuenta ensayos, no muestras).
  Future<ProyectoPanel> muestrasPrevistas(int id, int n) async =>
      ProyectoPanel.json(await c.patch('lims/panel/proyectos/$id/', {'muestras_previstas': n}) as Map<String, dynamic>);

  Future<PaginaRecepciones> recepciones({String q = '', String? filtro, int? proyectoId, int pagina = 1}) async =>
      PaginaRecepciones.json(
        await c.get(
          'lims/recepciones/',
          query: {'pagina': '$pagina', if (q.isNotEmpty) 'q': q, 'filtro': ?filtro, 'proyecto_id': ?proyectoId?.toString()},
        ) as Map<String, dynamic>,
      );

  Future<Recepcion> recepcion(int id) async => Recepcion.json(await c.get('lims/recepciones/$id/') as Map<String, dynamic>);

  /// Nueva recepción con sus muestras. [clave] evita registrarla dos veces si se reintenta.
  Future<Recepcion> crearRecepcion({
    required int proyectoId,
    required String entrega,
    required String telefono,
    required String procedencia,
    required DateTime fecha,
    DateTime? fechaMuestreo,
    required List<NuevaMuestra> muestras,
    required String clave,
    String motivoExceso = '',
  }) async => Recepcion.json(
    await c.post('lims/recepciones/', {
      'proyecto_id': proyectoId,
      'responsable_cliente': entrega,
      'telefono': telefono,
      'procedencia': procedencia,
      'fecha_recepcion': fecha.toUtc().toIso8601String(),
      if (fechaMuestreo != null) 'fecha_muestreo': fechaMuestreo.toIso8601String().substring(0, 10),
      'clave': clave,
      if (motivoExceso.isNotEmpty) 'motivo_exceso': motivoExceso,
      'muestras': [for (final m in muestras) m.json()],
    }) as Map<String, dynamic>,
  );

  Future<Recepcion> agregarMuestras(
    int id,
    List<NuevaMuestra> muestras, {
    required String clave,
    String motivoExceso = '',
  }) async => Recepcion.json(
    await c.post('lims/recepciones/$id/muestras/', {
      'clave': clave,
      if (motivoExceso.isNotEmpty) 'motivo_exceso': motivoExceso,
      'muestras': [for (final m in muestras) m.json()],
    }) as Map<String, dynamic>,
  );

  /// «Nuevo tipo» de muestra (nombre y sigla de 1 a 5 letras), como en la web.
  Future<Opcion2> crearTipoMuestra(String nombre, String sigla) async =>
      Opcion2.tipo(await c.post('lims/catalogos/muestras/tipos/', {'nombre': nombre, 'sigla': sigla}) as Map<String, dynamic>);

  Future<List<ProyectoRecepcion>> proyectos({String q = ''}) async =>
      ((await c.get('lims/proyectos/', query: {if (q.isNotEmpty) 'q': q})) as List)
          .map((e) => ProyectoRecepcion.json(e as Map<String, dynamic>))
          .toList();

  Future<CatalogosMuestras> catalogos() async =>
      CatalogosMuestras.json(await c.get('lims/catalogos/muestras/') as Map<String, dynamic>);

  /// Enlace firmado (300 s) al PDF de la recepción.
  Future<String> enlacePdf(int id) async =>
      ((await c.post('lims/recepciones/$id/pdf/', {})) as Map<String, dynamic>)['url'] as String;

  Future<String> enlaceWhatsapp(int id) async =>
      ((await c.post('lims/recepciones/$id/whatsapp/', {})) as Map<String, dynamic>)['url'] as String;

  // ---------------------------------------------------------------- Ensayos (api/ensayos.py)

  Future<SolicitudesProyecto> solicitudesProyecto(int proyectoId) async =>
      SolicitudesProyecto.json(await c.get('lims/panel/proyectos/$proyectoId/solicitudes/') as Map<String, dynamic>);

  Future<EstadoAsignacion> asignacion(int proyectoId) async =>
      EstadoAsignacion.json(await c.get('lims/panel/proyectos/$proyectoId/asignacion/') as Map<String, dynamic>);

  /// Guarda la asignación con las mismas reglas de escritorio. [clave] evita guardarla dos veces si se reintenta.
  Future<Solicitud> asignar(
    int proyectoId, {
    required DateTime? fechaSolicitud,
    required DateTime fechaEntrega,
    required List<FilaAsignar> filas,
    required List<GrupoAsignado> grupos,
    required List<NuevaIncidencia> incidencias,
    required String clave,
  }) async {
    final ediciones = <Map<String, dynamic>>[];
    final quitar = <int>[];
    for (final g in grupos) {
      for (final l in g.lineas.where((l) => l.cambiada)) {
        if (l.quitar) {
          quitar.add(l.base.detalleId);
          continue;
        }
        if (l.tecnicoId == null || l.entrega == null) continue;
        ediciones.add({'detalle_id': l.base.detalleId, 'tecnico_id': l.tecnicoId, 'entrega': fechaIso(l.entrega!)});
      }
    }
    return Solicitud.json(
      await c.post('lims/panel/proyectos/$proyectoId/asignacion/', {
        'fecha_solicitud': fechaSolicitud == null ? null : fechaIso(fechaSolicitud),
        'fecha_entrega': fechaIso(fechaEntrega),
        'lineas': [
          // Una línea por fila: cada fila con su propio técnico y entrega.
          for (final f in filas.where((f) => f.completa))
            for (final l in f.listas)
              {
                'muestra_id': l.muestra,
                'servicio': f.servicio,
                'norma': f.norma,
                'metodo': f.metodo,
                'tecnico_id': l.tecnicoId,
                'entrega': fechaIso(l.entrega!),
              },
        ],
        'ediciones': ediciones,
        'quitar': quitar,
        'incidencias': [for (final i in incidencias) i.json()],
        'clave': clave,
      }) as Map<String, dynamic>,
    );
  }

  Future<Solicitud> solicitud(int id) async => Solicitud.json(await c.get('lims/solicitudes/$id/') as Map<String, dynamic>);

  Future<Solicitud> iniciarSolicitud(int id) async =>
      Solicitud.json(await c.post('lims/solicitudes/$id/iniciar/', {}) as Map<String, dynamic>);

  /// Enlace firmado (300 s) al PDF de la solicitud (FOR-089).
  Future<String> enlacePdfSolicitud(int id) async =>
      ((await c.post('lims/solicitudes/$id/pdf/', {})) as Map<String, dynamic>)['url'] as String;

  Future<List<ServicioCatalogo>> catalogoServicios({String q = ''}) async =>
      (((await c.get('lims/catalogos/servicios/', query: {if (q.isNotEmpty) 'q': q})) as Map<String, dynamic>)['resultados']
              as List)
          .map((e) => ServicioCatalogo.json(e as Map<String, dynamic>))
          .toList();

  // ---------------------------------------------------------------- Programa del día (api/programa.py)

  Future<ProgramaDia> programaDia({DateTime? fecha}) async => ProgramaDia.json(
    await c.get('lims/programa/', query: {if (fecha != null) 'fecha': fechaIso(fecha)}) as Map<String, dynamic>,
  );

  Future<HojaCliente> hojaCliente(DateTime fecha, int clienteId) async =>
      HojaCliente.json(await c.get('lims/programa/${fechaIso(fecha)}/clientes/$clienteId/') as Map<String, dynamic>);

  /// «Medir y pesar todas» de la hoja del día o de una solicitud: [ruta] = [rutaMedidasPrograma] o [rutaMedidasSolicitud].
  Future<Medidas> medidas(String ruta) async => Medidas.json(await c.get(ruta) as Map<String, dynamic>);

  /// [autoguardar]: guarda en silencio lo válido (al salir de cada campo); si no, «Guardar medidas» (todo o nada).
  Future<ResultadoMedidas> guardarMedidas(
    String ruta, {
    required bool autoguardar,
    required DateTime fechaEnsayo,
    required Map<int, Map<String, String>> valores,
  }) async => ResultadoMedidas.json(
    await c.post(ruta, {
      'autoguardar': autoguardar,
      'fecha_ensayo': fechaIso(fechaEnsayo),
      'valores': {for (final e in valores.entries) '${e.key}': e.value},
    }) as Map<String, dynamic>,
  );

  /// «Resultados de la solicitud» (pasos, líneas, sesión), como `/proyectos/resultados/solicitud/<id>/`.
  Future<ResultadosSolicitud> resultadosSolicitud(int id) async =>
      ResultadosSolicitud(await c.get('lims/solicitudes/$id/resultados/') as Map<String, dynamic>);

  Future<MisEnsayos> misEnsayos({String vista = 'pendientes'}) async =>
      MisEnsayos.json(await c.get('lims/mis-ensayos/', query: {'vista': vista}) as Map<String, dynamic>);

  // ---------------------------------------------------------------- Registro de la probeta (api/registro.py)

  Future<RegistroProbeta> registro(int detalleId) async =>
      RegistroProbeta(await c.get('lims/resultados/$detalleId/') as Map<String, dynamic>);

  /// [accion]: autoguardar, guardar o terminar. [campos] usa los mismos nombres del formulario de escritorio.
  Future<GuardadoRegistro> guardarRegistro(int detalleId, String accion, Map<String, Object?> campos) async =>
      GuardadoRegistro.json(
        await c.postFormulario('lims/resultados/$detalleId/', {...campos, 'accion': accion}) as Map<String, dynamic>,
      );

  Future<GuardadoRegistro> subirFotoEnsayo(int detalleId, String tipo, List<int> bytes) async =>
      GuardadoRegistro.json(await c.subirFoto('lims/resultados/$detalleId/fotos/$tipo/', bytes) as Map<String, dynamic>);

  Future<List<int>> fotoEnsayo(int fotoId) => c.bytes('lims/fotos/$fotoId/');

  Future<FormularioSesion> sesionEnsayo({int? tecnico}) async => FormularioSesion.json(
    await c.get('lims/sesion/', query: {if (tecnico != null) 'tecnico': '$tecnico'}) as Map<String, dynamic>,
  );

  Future<void> abrirSesion(Map<String, Object?> campos, {int? tecnico}) =>
      c.postFormulario('lims/sesion/abrir/${tecnico == null ? '' : '?tecnico=$tecnico'}', campos);

  Future<String> cerrarSesion(Map<String, Object?> campos) async =>
      ((await c.postFormulario('lims/sesion/cerrar/', campos)) as Map<String, dynamic>)['mensaje'] as String? ?? '';
}

String rutaMedidasPrograma(DateTime fecha, int clienteId) => 'lims/programa/${fechaIso(fecha)}/clientes/$clienteId/medidas/';
String rutaMedidasSolicitud(int solicitudId) => 'lims/solicitudes/$solicitudId/medidas/';
