import 'dart:async';
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;

/// Error de la API con el mensaje listo para mostrar.
class ApiError implements Exception {
  ApiError(this.status, this.mensaje, {this.campos = const {}});

  final int status;
  final String mensaje;

  /// Errores por campo: {"para": ["«x» no es un correo válido."]}.
  final Map<String, List<String>> campos;

  bool get sinSesion => status == 401;
  bool get sinConexion => status == 0;

  String? campo(String nombre) => campos[nombre]?.join(' ');

  factory ApiError.desdeRespuesta(int status, String cuerpo) {
    Object? datos;
    try {
      datos = cuerpo.isEmpty ? null : jsonDecode(cuerpo);
    } catch (_) {
      datos = null;
    }
    final campos = <String, List<String>>{};
    String? mensaje;
    if (datos is Map) {
      for (final e in datos.entries) {
        final v = e.value;
        if (e.key == 'detail' && v is String) {
          mensaje = v;
        } else if (e.key == 'errores' && v is Map) {
          // Errores por campo de los formularios de capacitaciones: {"errores": {"tema": ["…"]}}.
          for (final f in v.entries) {
            if (f.value is List) campos['${f.key}'] = (f.value as List).map((x) => '$x').toList();
          }
        } else if (v is List) {
          campos['${e.key}'] = v.map((x) => '$x').toList();
        } else if (v is String) {
          campos['${e.key}'] = [v];
        }
      }
    }
    mensaje ??= campos.isNotEmpty ? campos.values.first.join(' ') : _porEstado(status);
    return ApiError(status, mensaje, campos: campos);
  }

  static String _porEstado(int status) => switch (status) {
    401 => 'Tu sesión venció. Vuelve a entrar.',
    403 => 'No tienes permiso para esto.',
    404 => 'No se encontró o ya no tienes acceso.',
    429 => 'Demasiados intentos seguidos. Espera un momento.',
    >= 500 => 'El servidor no respondió bien. Intenta de nuevo.',
    _ => 'No se pudo completar ($status).',
  };

  @override
  String toString() => mensaje;
}

/// Un archivo para [ApiCliente.multipart].
class ArchivoSubir {
  const ArchivoSubir(this.campo, this.nombre, this.bytes);
  final String campo;
  final String nombre;
  final List<int> bytes;
}

/// Dónde se guardan los tokens. En el celular, el almacenamiento cifrado de Android.
abstract class AlmacenTokens {
  Future<String?> leer(String clave);
  Future<void> guardar(String clave, String valor);
  Future<void> borrar(String clave);
}

class AlmacenSeguro implements AlmacenTokens {
  const AlmacenSeguro();
  static const _s = FlutterSecureStorage();

  @override
  Future<String?> leer(String clave) => _s.read(key: clave);
  @override
  Future<void> guardar(String clave, String valor) => _s.write(key: clave, value: valor);
  @override
  Future<void> borrar(String clave) => _s.delete(key: clave);
}

class AlmacenMemoria implements AlmacenTokens {
  final datos = <String, String>{};
  @override
  Future<String?> leer(String clave) async => datos[clave];
  @override
  Future<void> guardar(String clave, String valor) async => datos[clave] = valor;
  @override
  Future<void> borrar(String clave) async => datos.remove(clave);
}

/// Cliente HTTP de la API v1: pone el Bearer, renueva el access una vez al recibir 401
/// (el refresh rota: el anterior deja de servir) y avisa cuando la sesión ya no sirve.
class ApiCliente {
  ApiCliente({required this.base, http.Client? cliente, AlmacenTokens? almacen})
    : _http = cliente ?? http.Client(),
      almacen = almacen ?? const AlmacenSeguro();

  final String base;
  final http.Client _http;
  final AlmacenTokens almacen;

  static const _kAccess = 'access', _kRefresh = 'refresh';
  static const _espera = Duration(seconds: 30);

  String? _access;
  Future<bool>? _renovando;

  /// Se llama cuando el refresh ya no sirve (vencido, usado o cuenta inactiva).
  void Function()? alPerderSesion;

  Future<bool> haySesion() async => (await almacen.leer(_kRefresh)) != null;

  Future<void> guardarTokens(String access, String refresh) async {
    _access = access;
    await almacen.guardar(_kAccess, access);
    await almacen.guardar(_kRefresh, refresh);
  }

  Future<String?> refresh() => almacen.leer(_kRefresh);

  Future<void> olvidarTokens() async {
    _access = null;
    await almacen.borrar(_kAccess);
    await almacen.borrar(_kRefresh);
  }

  Uri uri(String ruta, [Map<String, String>? query]) {
    final u = Uri.parse('$base/${ruta.startsWith('/') ? ruta.substring(1) : ruta}');
    return query == null || query.isEmpty ? u : u.replace(queryParameters: query);
  }

  Future<dynamic> get(String ruta, {Map<String, String>? query}) => _enviar(() => http.Request('GET', uri(ruta, query)));

  Future<dynamic> post(String ruta, [Object? cuerpo]) => _enviar(() => _json('POST', ruta, cuerpo));

  Future<dynamic> patch(String ruta, Object cuerpo) => _enviar(() => _json('PATCH', ruta, cuerpo));

  Future<dynamic> put(String ruta, Object cuerpo) => _enviar(() => _json('PUT', ruta, cuerpo));

  Future<dynamic> delete(String ruta, [Object? cuerpo]) => _enviar(() => _json('DELETE', ruta, cuerpo));

  /// Sube un archivo (multipart, campo `archivo`).
  Future<dynamic> subir(String ruta, String nombre, List<int> bytes) => _enviar(() {
    final r = http.MultipartRequest('POST', uri(ruta));
    r.files.add(http.MultipartFile.fromBytes('archivo', bytes, filename: nombre));
    return r;
  });

  /// Formulario `application/x-www-form-urlencoded` con los mismos nombres de la pantalla de escritorio
  /// (el registro de la probeta lo atiende la misma función de la web). Un valor `List` repite el campo.
  Future<dynamic> postFormulario(String ruta, Map<String, Object?> campos) => _enviar(() {
    final r = http.Request('POST', uri(ruta));
    r.headers['Content-Type'] = 'application/x-www-form-urlencoded; charset=utf-8';
    final partes = <String>[];
    void poner(String k, Object v) => partes.add('${Uri.encodeQueryComponent(k)}=${Uri.encodeQueryComponent('$v')}');
    for (final e in campos.entries) {
      final v = e.value;
      if (v == null) continue;
      if (v is Iterable) {
        for (final x in v) {
          poner(e.key, x as Object);
        }
      } else {
        poner(e.key, v);
      }
    }
    r.body = partes.join('&');
    return r;
  });

  /// Sube una foto (multipart, campo `foto`, como la pantalla de escritorio).
  Future<dynamic> subirFoto(String ruta, List<int> bytes, {String nombre = 'foto.jpg'}) => _enviar(() {
    final r = http.MultipartRequest('POST', uri(ruta));
    r.files.add(http.MultipartFile.fromBytes('foto', bytes, filename: nombre));
    return r;
  });

  /// Formulario multipart con campos (un `List` repite el campo) y varios archivos (capacitaciones: fotos de la
  /// sesión, registro firmado). Mismos nombres de campo que el formulario de escritorio.
  Future<dynamic> multipart(String ruta, Map<String, Object?> campos, List<ArchivoSubir> archivos) => _enviar(() {
    final r = http.MultipartRequest('POST', uri(ruta));
    for (final e in campos.entries) {
      final v = e.value;
      if (v == null) continue;
      if (v is Iterable) {
        for (final x in v) {
          r.files.add(http.MultipartFile.fromString(e.key, '$x'));
        }
      } else {
        r.fields[e.key] = '$v';
      }
    }
    for (final a in archivos) {
      r.files.add(http.MultipartFile.fromBytes(a.campo, a.bytes, filename: a.nombre));
    }
    return r;
  });

  /// Bytes de una imagen protegida (fotos del ensayo).
  Future<List<int>> bytes(String ruta) async {
    _access ??= await almacen.leer(_kAccess);
    var respuesta = await _mandar(_conToken(http.Request('GET', uri(ruta))));
    if (respuesta.statusCode == 401 && await _renovar()) {
      respuesta = await _mandar(_conToken(http.Request('GET', uri(ruta))));
    }
    if (respuesta.statusCode != 200) throw ApiError(respuesta.statusCode, 'No se pudo abrir la foto.');
    return respuesta.bodyBytes;
  }

  /// Sin token (login y refresh).
  Future<dynamic> postPublico(String ruta, Object cuerpo) async {
    final r = _json('POST', ruta, cuerpo);
    final respuesta = await _mandar(r);
    return _decodificar(respuesta);
  }

  http.Request _json(String metodo, String ruta, Object? cuerpo) {
    final r = http.Request(metodo, uri(ruta));
    if (cuerpo != null) {
      r.headers['Content-Type'] = 'application/json';
      r.body = jsonEncode(cuerpo);
    }
    return r;
  }

  Future<dynamic> _enviar(http.BaseRequest Function() crear) async {
    _access ??= await almacen.leer(_kAccess);
    var respuesta = await _mandar(_conToken(crear()));
    if (respuesta.statusCode == 401 && await _renovar()) {
      respuesta = await _mandar(_conToken(crear()));
    }
    if (respuesta.statusCode == 401) {
      alPerderSesion?.call();
    }
    return _decodificar(respuesta);
  }

  http.BaseRequest _conToken(http.BaseRequest r) {
    r.headers['Accept'] = 'application/json';
    if (_access != null) r.headers['Authorization'] = 'Bearer $_access';
    return r;
  }

  Future<http.Response> _mandar(http.BaseRequest r) async {
    r.headers['Accept'] = 'application/json';
    try {
      final enviado = await _http.send(r).timeout(_espera);
      return await http.Response.fromStream(enviado);
    } on TimeoutException {
      throw ApiError(0, 'El servidor tardó demasiado. Revisa tu conexión.');
    } on http.ClientException {
      throw ApiError(0, 'Sin conexión. Revisa tu internet.');
    } on Exception catch (e) {
      if ('$e'.contains('SocketException') || '$e'.contains('HandshakeException')) {
        throw ApiError(0, 'Sin conexión. Revisa tu internet.');
      }
      rethrow;
    }
  }

  dynamic _decodificar(http.Response r) {
    final cuerpo = utf8.decode(r.bodyBytes);
    if (r.statusCode >= 200 && r.statusCode < 300) {
      return cuerpo.isEmpty ? null : jsonDecode(cuerpo);
    }
    throw ApiError.desdeRespuesta(r.statusCode, cuerpo);
  }

  /// Una sola renovación a la vez aunque fallen varias llamadas juntas.
  Future<bool> _renovar() {
    return _renovando ??= _renovarAhora().whenComplete(() => _renovando = null);
  }

  Future<bool> _renovarAhora() async {
    final refresh = await almacen.leer(_kRefresh);
    if (refresh == null) return false;
    try {
      final datos = await postPublico('auth/refresh/', {'refresh': refresh});
      await guardarTokens(datos['access'] as String, datos['refresh'] as String);
      return true;
    } on ApiError catch (e) {
      if (e.sinConexion) rethrow;
      await olvidarTokens();
      return false;
    }
  }
}
