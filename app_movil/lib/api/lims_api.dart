import '../modelos/dashboard.dart';
import '../modelos/muestras.dart';
import '../modelos/panel.dart';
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
}
