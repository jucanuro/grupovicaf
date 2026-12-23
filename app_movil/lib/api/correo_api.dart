import '../config.dart';
import '../modelos/correo.dart';
import 'cliente.dart';

/// Llamadas del correo (api/correo.py). Sin lógica propia: el servidor decide permisos,
/// destinatarios sugeridos, firma y cita, igual que en la web.
class CorreoApi {
  CorreoApi(this.c);
  final ApiCliente c;

  Future<List<Cuenta>> cuentas() async =>
      ((await c.get('correo/cuentas/')) as List).map((e) => Cuenta.json(e as Map<String, dynamic>)).toList();

  /// `filtros`: los de la web (asignado=yo|ninguno|id, estado, prioridad, etiqueta, vencidos=1).
  Future<PaginaHilos> hilos(String cuenta, int carpeta, {int pagina = 1, Map<String, String> filtros = const {}}) async =>
      PaginaHilos.json(
        await c.get(
          'correo/cuentas/$cuenta/carpetas/$carpeta/hilos/',
          query: {'p': '$pagina', 'por_pagina': '${Config.porPagina}', ...filtros},
        ),
      );

  /// Abrir el hilo lo marca leído en el servidor.
  Future<Hilo> hilo(int id, {int? carpeta}) async =>
      Hilo.json(await c.get('correo/hilos/$id/', query: carpeta == null ? null : {'carpeta': '$carpeta'}));

  Future<void> marcarLeido(int hilo, bool leido) => c.post('correo/hilos/$hilo/leido/', {'leido': leido});

  Future<Asignacion?> asignar(int hilo, int? usuarioId) async =>
      Asignacion.json((await c.post('correo/hilos/$hilo/asignar/', {'usuario_id': usuarioId}))['asignacion']);

  Future<Asignacion?> atendido(int hilo, bool atendido) async =>
      Asignacion.json((await c.post('correo/hilos/$hilo/atendido/', {'atendido': atendido}))['asignacion']);

  /// Enlace firmado (300 s) para abrir un adjunto en el navegador del celular.
  /// `ver`: el visor a pantalla completa (vista previa + Descargar) en lugar de la descarga.
  Future<String> enlaceAdjunto(int id, {bool ver = false}) async {
    final d = await c.get('correo/adjuntos/$id/enlace/') as Map<String, dynamic>;
    return ((ver ? d['url_ver'] : null) ?? d['url']) as String;
  }

  /// modo: responder, responder_todos o reenviar. `clave` evita el doble envío si se reintenta.
  Future<Map<String, dynamic>> responder(
    int hilo, {
    required String modo,
    required String texto,
    required String clave,
    int? mensajeId,
    List<String>? para,
    List<String>? cc,
  }) async => (await c.post('correo/hilos/$hilo/responder/', {
    'modo': modo,
    'texto': texto,
    'clave': clave,
    'mensaje_id': ?mensajeId,
    'para': ?para,
    'cc': ?cc,
  })) as Map<String, dynamic>;

  // ---------------------------------------------------------------- v1.1

  Future<Borrador> crearBorrador(String cuenta) async => Borrador.json(await c.post('correo/borradores/', {'cuenta': cuenta}));

  /// Respuesta o reenvío como borrador (como «Responder» en la web): el servidor pone destinatarios,
  /// asunto, firma y (al reenviar) adjuntos; la cita del original se agrega al enviar.
  Future<Borrador> borradorRespuesta(int mensajeId, String modo, {int? plantilla}) async =>
      Borrador.json(await c.post('correo/borradores/', {'responder_a': mensajeId, 'modo': modo, 'plantilla': ?plantilla}));

  Future<Borrador> borrador(int id) async => Borrador.json(await c.get('correo/borradores/$id/'));

  /// `firma`: null = no cambiarla; 0 = quitarla; otro = poner esa firma.
  Future<Borrador> guardarBorrador(
    int id, {
    List<String>? para,
    List<String>? cc,
    List<String>? cco,
    String? asunto,
    String? texto,
    int? firma,
  }) async {
    final cuerpo = <String, dynamic>{'para': ?para, 'cc': ?cc, 'cco': ?cco, 'asunto': ?asunto, 'texto': ?texto};
    if (firma != null) cuerpo['firma_id'] = firma == 0 ? null : firma;
    return Borrador.json(await c.patch('correo/borradores/$id/', cuerpo));
  }

  Future<void> descartarBorrador(int id) => c.delete('correo/borradores/$id/');

  Future<Borrador> subirAdjunto(int borrador, String nombre, List<int> bytes) async =>
      Borrador.json(await c.subir('correo/borradores/$borrador/adjuntos/', nombre, bytes));

  Future<Borrador> quitarAdjunto(int borrador, int adjunto) async =>
      Borrador.json(await c.delete('correo/borradores/$borrador/adjuntos/$adjunto/'));

  /// Pone el borrador en la Bandeja de salida. Devuelve los segundos en que se puede deshacer (0 = no se puede).
  Future<int> enviarBorrador(int id) async {
    final d = await c.post('correo/borradores/$id/enviar/');
    return d is Map<String, dynamic> ? (d['deshacer_segundos'] as int? ?? 0) : 0;
  }

  /// «Deshacer» del envío (HU-LIMS-62): el mensaje vuelve a Borradores con lo escrito y los adjuntos.
  /// Si ya salió, el servidor responde 409 (ApiError con el motivo).
  Future<Borrador> deshacerEnvio(int id) async => Borrador.json(await c.post('correo/mensajes/$id/deshacer/'));

  Future<List<Contacto>> contactos(String q) async =>
      ((await c.get('correo/contactos/', query: {'q': q})) as List).map((e) => Contacto.json(e as Map<String, dynamic>)).toList();

  Future<({int total, bool hayMas, List<ResultadoBusqueda> resultados})> buscar(String q, {int pagina = 1}) async {
    final d = await c.get('correo/buscar/', query: {'q': q, 'p': '$pagina'}) as Map<String, dynamic>;
    return (
      total: d['total'] as int,
      hayMas: d['hay_mas'] as bool,
      resultados: (d['resultados'] as List).map((e) => ResultadoBusqueda.json(e as Map<String, dynamic>)).toList(),
    );
  }

  Future<({int total, bool hayMas, List<ResultadoBusqueda> resultados})> buscarCon(
    Map<String, String> filtros, {
    int pagina = 1,
  }) async {
    final d = await c.get('correo/buscar/', query: {...filtros, 'p': '$pagina'}) as Map<String, dynamic>;
    return (
      total: d['total'] as int,
      hayMas: d['hay_mas'] as bool,
      resultados: (d['resultados'] as List).map((e) => ResultadoBusqueda.json(e as Map<String, dynamic>)).toList(),
    );
  }

  // ---------------------------------------------------------------- paridad con el correo web

  /// leido, no_leido, archivar, eliminar, spam, no_spam, mover, fijar, desfijar. Devuelve el texto a mostrar.
  Future<String> accion(
    String accion, {
    List<int> hilos = const [],
    List<int> mensajes = const [],
    int? origen,
    int? destino,
  }) async =>
      (await c.post('correo/acciones/', {
            'accion': accion,
            'hilos': hilos,
            'mensajes': mensajes,
            'origen': ?origen,
            'destino': ?destino,
          }))['detail']
          as String;

  Future<CarpetaCorta> crearCarpeta(String cuenta, String nombre) async =>
      CarpetaCorta.json(await c.post('correo/cuentas/$cuenta/carpetas/', {'nombre': nombre}));

  Future<void> eliminarCarpeta(String cuenta, int id) => c.delete('correo/cuentas/$cuenta/carpetas/$id/');

  /// Solo se envía lo que cambia. `usuario`: -1 = quitar responsable. `vence`: usar `quitarPlazo` para borrarlo.
  Future<Asignacion?> seguimiento(
    int hilo, {
    int? usuario,
    String? estado,
    String? prioridad,
    DateTime? vence,
    bool quitarPlazo = false,
    bool plazoCuenta = false,
  }) async {
    final cuerpo = <String, dynamic>{'estado': ?estado, 'prioridad': ?prioridad};
    if (usuario != null) cuerpo['usuario_id'] = usuario == -1 ? null : usuario;
    if (vence != null) cuerpo['vence_en'] = vence.toUtc().toIso8601String();
    if (quitarPlazo) cuerpo['vence_en'] = null;
    if (plazoCuenta) cuerpo['plazo'] = 'cuenta';
    return Asignacion.json((await c.post('correo/hilos/$hilo/seguimiento/', cuerpo))['asignacion']);
  }

  Future<List<Etiqueta>> etiquetas() async =>
      ((await c.get('correo/etiquetas/')) as List).map((e) => Etiqueta.json(e as Map<String, dynamic>)).toList();

  Future<List<Etiqueta>> ponerEtiquetas(int hilo, List<int> ids, {String nueva = ''}) async =>
      ((await c.put('correo/hilos/$hilo/etiquetas/', {'ids': ids, 'nueva': nueva})) as List)
          .map((e) => Etiqueta.json(e as Map<String, dynamic>))
          .toList();

  Future<Nota> crearNota(int hilo, String texto) async => Nota.json(await c.post('correo/hilos/$hilo/notas/', {'texto': texto}));

  Future<void> borrarNota(int hilo, int nota) => c.delete('correo/hilos/$hilo/notas/$nota/');

  Future<Tarea> crearTarea(
    int hilo, {
    String titulo = '',
    int? responsable,
    DateTime? vence,
    String prioridad = 'normal',
    int avisoHoras = 24,
  }) async => Tarea.json(
    await c.post('correo/hilos/$hilo/tareas/', {
      'titulo': titulo,
      'responsable_id': ?responsable,
      'vence_en': ?vence?.toUtc().toIso8601String(),
      'prioridad': prioridad,
      'aviso_horas': avisoHoras,
    }),
  );

  Future<Tarea> marcarTarea(int hilo, int tarea, bool hecha) async =>
      Tarea.json(await c.post('correo/hilos/$hilo/tareas/$tarea/', {'hecha': hecha}));

  Future<Vinculo> vincular(int hilo, String tipo, String codigo) async =>
      Vinculo.json(await c.post('correo/hilos/$hilo/vinculos/', {'tipo': tipo, 'codigo': codigo}));

  Future<void> quitarVinculo(int hilo, int vinculo) => c.delete('correo/hilos/$hilo/vinculos/$vinculo/');

  Future<List<Plantilla>> plantillas({int? hilo}) async =>
      ((await c.get('correo/plantillas/', query: hilo == null ? null : {'hilo': '$hilo'})) as List)
          .map((e) => Plantilla.json(e as Map<String, dynamic>))
          .toList();

  Future<List<Firma>> firmas() async =>
      ((await c.get('correo/firmas/')) as List).map((e) => Firma.json(e as Map<String, dynamic>)).toList();

  Future<void> reintentar(int mensaje) => c.post('correo/mensajes/$mensaje/reintentar/');

  Future<List<Vencimiento>> vencimientos({bool mios = false}) async =>
      ((await c.get('correo/vencimientos/', query: mios ? {'mios': '1'} : null)) as List)
          .map((e) => Vencimiento.json(e as Map<String, dynamic>))
          .toList();

  Future<PropuestaCotizacion> propuestaCotizacion(int hilo) async =>
      PropuestaCotizacion.json(await c.get('correo/hilos/$hilo/cotizacion/') as Map<String, dynamic>);

  /// Devuelve el enlace a «Nueva cotización» del LIMS con los datos puestos.
  Future<String> continuarCotizacion(int hilo, PropuestaCotizacion p) async =>
      (await c.post('correo/hilos/$hilo/cotizacion/', {
            'cliente_id': p.cliente?.id,
            ...p.campos,
            'items': [
              for (final i in p.items.where((i) => i.incluir)) {'servicio_id': i.servicioId, 'cantidad': i.cantidad},
            ],
            'encontrados': [
              for (final k in p.campos.keys)
                if (!p.porRevisar.contains(k) && p.campos[k]!.isNotEmpty) k,
            ],
          }))['url']
          as String;

  Future<List<ClienteCorto>> clientes(String q) async => ((await c.get('correo/clientes/', query: {'q': q})) as List)
      .map((e) => ClienteCorto.json(e as Map<String, dynamic>))
      .toList();

  Future<List<CotizacionCorta>> cotizaciones(String q) async => ((await c.get('correo/cotizaciones/', query: {'q': q})) as List)
      .map((e) => CotizacionCorta.json(e as Map<String, dynamic>))
      .toList();

  Future<void> adjuntarCotizacion(int borrador, int cotizacion) =>
      c.post('correo/borradores/$borrador/cotizacion/', {'cotizacion_id': cotizacion});

  Future<FichaContacto> contacto(String correo, {bool empresa = false}) async => FichaContacto.json(
    await c.get('correo/contacto/', query: {'correo': correo, if (empresa) 'empresa': '1'}) as Map<String, dynamic>,
  );

  /// Avisos push: registra el token FCM del celular.
  Future<bool> registrarDispositivo(String token) async =>
      ((await c.post('dispositivos/', {'token': token, 'plataforma': 'android'}))['avisos_activos'] as bool?) ?? false;

  Future<void> olvidarDispositivo(String token) => c.delete('dispositivos/', {'token': token});
}
