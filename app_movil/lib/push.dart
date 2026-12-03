import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';

import 'api/correo_api.dart';
import 'config.dart';

/// Avisos push de correo nuevo (HU-APP-09). Solo traen remitente y asunto; el contenido se
/// pide a la API al abrir. Sin la configuración de Firebase al compilar, todo esto se omite.
class Avisos {
  Avisos(this.api);
  final CorreoApi api;

  bool _iniciado = false;
  String? _token;
  StreamSubscription<String>? _renovado;

  /// Llega cuando el usuario toca un aviso (o entra uno con la app abierta).
  void Function(int hiloId, {String? titulo})? alAbrir;
  void Function(int hiloId, String titulo)? alLlegarAbierta;

  static Future<bool> iniciarFirebase() async {
    if (!Config.pushConfigurado) return false;
    try {
      await Firebase.initializeApp(
        options: const FirebaseOptions(
          apiKey: Config.fcmApiKey,
          appId: Config.fcmAppId,
          messagingSenderId: Config.fcmSenderId,
          projectId: Config.fcmProyecto,
        ),
      );
      return true;
    } catch (_) {
      return false;
    }
  }

  static int? hiloDe(Map<String, dynamic> datos) =>
      datos['tipo'] == 'correo' ? int.tryParse('${datos['hilo_id']}') : null;

  /// Tras entrar: pide permiso (Android 13+), registra el token y escucha los avisos.
  Future<void> activar() async {
    if (!Config.pushConfigurado || Firebase.apps.isEmpty) return;
    final fm = FirebaseMessaging.instance;
    final permiso = await fm.requestPermission();
    if (permiso.authorizationStatus == AuthorizationStatus.denied) return;
    // Token de registro de FCM: el que usa api/push.py (HTTP v1, campo «token»).
    // ignore: deprecated_member_use
    _token = await fm.getToken();
    if (_token != null) await api.registrarDispositivo(_token!);
    // ignore: deprecated_member_use
    _renovado ??= fm.onTokenRefresh.listen((t) {
      _token = t;
      api.registrarDispositivo(t).catchError((_) => false);
    });
    if (_iniciado) return;
    _iniciado = true;
    final inicial = await fm.getInitialMessage();
    if (inicial != null) _abrir(inicial);
    FirebaseMessaging.onMessageOpenedApp.listen(_abrir);
    FirebaseMessaging.onMessage.listen((m) {
      final id = hiloDe(m.data);
      if (id != null) alLlegarAbierta?.call(id, m.notification?.title ?? 'Correo nuevo');
    });
  }

  void _abrir(RemoteMessage m) {
    final id = hiloDe(m.data);
    if (id != null) alAbrir?.call(id);
  }

  /// Al cerrar sesión: este celular deja de recibir avisos de esta persona.
  Future<void> desactivar() async {
    final t = _token;
    _token = null;
    if (t != null) await api.olvidarDispositivo(t);
    // ignore: deprecated_member_use
    if (Firebase.apps.isNotEmpty) await FirebaseMessaging.instance.deleteToken();
  }
}
