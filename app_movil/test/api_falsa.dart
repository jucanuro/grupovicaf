import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:vicaf/api/cliente.dart';

import 'datos.dart';

/// Servidor falso con las rutas que usa la app; guarda lo que se le pidió.
class ApiFalsa {
  final pedidos = <http.Request>[];
  int totalBandeja = 45;
  bool temporal = false;

  http.Response _json(Object? cuerpo, [int status = 200]) => http.Response(
        cuerpo == null ? '' : jsonEncode(cuerpo),
        status,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );

  late final cliente = MockClient((r) async {
    pedidos.add(r);
    final ruta = r.url.path.replaceFirst('/api/v1/', '');
    switch ((r.method, ruta)) {
      case ('POST', 'auth/login/'):
        final d = jsonDecode(r.body);
        return d['password'] == 'buena' ? _json(login(temporal: temporal)) : _json({'detail': 'Usuario o contraseña incorrectos.'}, 401);
      case ('GET', 'auth/me/'):
        return _json(usuario());
      case ('POST', 'auth/logout/'):
        return _json(null, 204);
      case ('GET', 'correo/cuentas/'):
        return _json(cuentas());
      case ('GET', 'correo/cuentas/informes/carpetas/11/hilos/'):
        return _json(pagina(int.parse(r.url.queryParameters['p'] ?? '1'), total: totalBandeja));
      case ('GET', 'correo/hilos/1/'):
        return _json(hilo());
      case ('POST', 'correo/hilos/1/responder/'):
        return _json({'id': 200, 'hilo_id': 1, 'estado_envio': 'en_cola', 'asunto': 'RE: Cotización 1', 'para': [], 'cc': []}, 202);
    }
    return _json({'detail': 'No encontrado.'}, 404);
  });

  ApiCliente api({AlmacenMemoria? almacen}) =>
      ApiCliente(base: 'https://lab.test/api/v1', cliente: cliente, almacen: almacen ?? AlmacenMemoria());

  List<String> get rutas => pedidos.map((r) => '${r.method} ${r.url.path.replaceFirst('/api/v1/', '')}').toList();
}
