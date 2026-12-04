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

  Future<PaginaHilos> hilos(String cuenta, int carpeta, {int pagina = 1}) async => PaginaHilos.json(
        await c.get('correo/cuentas/$cuenta/carpetas/$carpeta/hilos/',
            query: {'p': '$pagina', 'por_pagina': '${Config.porPagina}'}),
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
  Future<String> enlaceAdjunto(int id) async => (await c.get('correo/adjuntos/$id/enlace/'))['url'] as String;

  /// modo: responder, responder_todos o reenviar. `clave` evita el doble envío si se reintenta.
  Future<Map<String, dynamic>> responder(
    int hilo, {
    required String modo,
    required String texto,
    required String clave,
    int? mensajeId,
    List<String>? para,
    List<String>? cc,
  }) async =>
      (await c.post('correo/hilos/$hilo/responder/', {
        'modo': modo,
        'texto': texto,
        'clave': clave,
        'mensaje_id': ?mensajeId,
        'para': ?para,
        'cc': ?cc,
      })) as Map<String, dynamic>;

  // ---------------------------------------------------------------- v1.1

  Future<Borrador> crearBorrador(String cuenta) async =>
      Borrador.json(await c.post('correo/borradores/', {'cuenta': cuenta}));

  Future<Borrador> guardarBorrador(int id,
          {List<String>? para, List<String>? cc, List<String>? cco, String? asunto, String? texto}) async =>
      Borrador.json(await c.patch('correo/borradores/$id/', {
        'para': ?para,
        'cc': ?cc,
        'cco': ?cco,
        'asunto': ?asunto,
        'texto': ?texto,
      }));

  Future<void> descartarBorrador(int id) => c.delete('correo/borradores/$id/');

  Future<Borrador> subirAdjunto(int borrador, String nombre, List<int> bytes) async =>
      Borrador.json(await c.subir('correo/borradores/$borrador/adjuntos/', nombre, bytes));

  Future<Borrador> quitarAdjunto(int borrador, int adjunto) async =>
      Borrador.json(await c.delete('correo/borradores/$borrador/adjuntos/$adjunto/'));

  Future<void> enviarBorrador(int id) => c.post('correo/borradores/$id/enviar/');

  Future<List<Contacto>> contactos(String q) async => ((await c.get('correo/contactos/', query: {'q': q})) as List)
      .map((e) => Contacto.json(e as Map<String, dynamic>))
      .toList();

  Future<({int total, bool hayMas, List<ResultadoBusqueda> resultados})> buscar(String q, {int pagina = 1}) async {
    final d = await c.get('correo/buscar/', query: {'q': q, 'p': '$pagina'}) as Map<String, dynamic>;
    return (
      total: d['total'] as int,
      hayMas: d['hay_mas'] as bool,
      resultados: (d['resultados'] as List).map((e) => ResultadoBusqueda.json(e as Map<String, dynamic>)).toList(),
    );
  }

  /// Avisos push: registra el token FCM del celular.
  Future<bool> registrarDispositivo(String token) async =>
      ((await c.post('dispositivos/', {'token': token, 'plataforma': 'android'}))['avisos_activos'] as bool?) ?? false;

  Future<void> olvidarDispositivo(String token) => c.delete('dispositivos/', {'token': token});
}
