import 'package:flutter/foundation.dart';

import '../modelos/correo.dart';
import 'cliente.dart';

enum EstadoSesion { cargando, fuera, debeCambiarClave, dentro }

/// Estado de la sesión: login, ficha del usuario, cambio de clave y salida.
class Sesion extends ChangeNotifier {
  Sesion(this.api) {
    api.alPerderSesion = _perdida;
  }

  final ApiCliente api;
  EstadoSesion estado = EstadoSesion.cargando;
  Usuario? usuario;

  /// Mensaje que se muestra en el login (p. ej. «Tu sesión venció»).
  String? aviso;

  /// Se llama antes de cerrar la sesión (p. ej. para olvidar el token push).
  Future<void> Function()? antesDeSalir;

  Future<void> iniciar() async {
    if (!await api.haySesion()) {
      _poner(EstadoSesion.fuera);
      return;
    }
    try {
      usuario = Usuario.json(await api.get('auth/me/') as Map<String, dynamic>);
      _poner(usuario!.debeCambiarClave ? EstadoSesion.debeCambiarClave : EstadoSesion.dentro);
    } on ApiError catch (e) {
      if (e.sinConexion) {
        // Sin internet al abrir: se entra igual y cada pantalla avisa al cargar.
        _poner(EstadoSesion.dentro);
      } else {
        await api.olvidarTokens();
        _poner(EstadoSesion.fuera);
      }
    }
  }

  Future<void> entrar(String usuarioOCorreo, String clave) async {
    final d = await api.postPublico('auth/login/', {'username': usuarioOCorreo.trim(), 'password': clave})
        as Map<String, dynamic>;
    await _aceptar(d);
  }

  Future<void> cambiarClave(String actual, String nueva) async {
    final d = await api.post('auth/cambiar-clave/', {'clave_actual': actual, 'clave_nueva': nueva})
        as Map<String, dynamic>;
    await _aceptar(d);
  }

  Future<void> salir() async {
    try {
      await antesDeSalir?.call();
    } catch (_) {}
    final refresh = await api.refresh();
    if (refresh != null) {
      try {
        await api.post('auth/logout/', {'refresh': refresh});
      } catch (_) {
        // Si no hay red, igual se borra del celular; el refresh vence solo.
      }
    }
    await api.olvidarTokens();
    usuario = null;
    aviso = null;
    _poner(EstadoSesion.fuera);
  }

  Future<void> _aceptar(Map<String, dynamic> d) async {
    await api.guardarTokens(d['access'] as String, d['refresh'] as String);
    usuario = Usuario.json(d['usuario'] as Map<String, dynamic>);
    aviso = null;
    _poner(usuario!.debeCambiarClave ? EstadoSesion.debeCambiarClave : EstadoSesion.dentro);
  }

  void _perdida() {
    if (estado == EstadoSesion.fuera) return;
    usuario = null;
    aviso = 'Tu sesión venció. Vuelve a entrar.';
    _poner(EstadoSesion.fuera);
  }

  void _poner(EstadoSesion e) {
    estado = e;
    notifyListeners();
  }
}
