import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:vicaf/api/cliente.dart';

void main() {
  late AlmacenMemoria almacen;

  setUp(() => almacen = AlmacenMemoria()..datos.addAll({'access': 'viejo', 'refresh': 'R1'}));

  http.Response json(Object cuerpo, [int status = 200]) =>
      http.Response(jsonEncode(cuerpo), status, headers: {'content-type': 'application/json; charset=utf-8'});

  test('pone el Bearer y decodifica UTF-8', () async {
    final c = ApiCliente(
      base: 'https://x/api/v1',
      almacen: almacen,
      cliente: MockClient((r) async {
        expect(r.headers['Authorization'], 'Bearer viejo');
        expect(r.url.toString(), 'https://x/api/v1/correo/cuentas/');
        return json([
          {'nombre': 'Señal ñandú'},
        ]);
      }),
    );
    final d = await c.get('correo/cuentas/');
    expect(d[0]['nombre'], 'Señal ñandú');
  });

  test('con 401 renueva el access una vez (el refresh rota) y repite la llamada', () async {
    final llamadas = <String>[];
    final c = ApiCliente(
      base: 'https://x/api/v1',
      almacen: almacen,
      cliente: MockClient((r) async {
        llamadas.add('${r.url.path} ${r.headers['Authorization'] ?? ''}');
        if (r.url.path.endsWith('auth/refresh/')) {
          expect(jsonDecode(r.body), {'refresh': 'R1'});
          return json({'access': 'nuevo', 'refresh': 'R2', 'access_expira_en': 900});
        }
        if (r.headers['Authorization'] == 'Bearer viejo') return json({'detail': 'vencido'}, 401);
        return json({'ok': true});
      }),
    );
    expect(await c.get('auth/me/'), {'ok': true});
    expect(llamadas, ['/api/v1/auth/me/ Bearer viejo', '/api/v1/auth/refresh/ ', '/api/v1/auth/me/ Bearer nuevo']);
    expect(almacen.datos['refresh'], 'R2');
  });

  test('si el refresh ya no sirve borra los tokens y avisa', () async {
    var perdida = 0;
    final c = ApiCliente(
      base: 'https://x/api/v1',
      almacen: almacen,
      cliente: MockClient((r) async => json({'detail': 'Token inválido'}, 401)),
    )..alPerderSesion = () => perdida++;
    await expectLater(c.get('correo/cuentas/'), throwsA(isA<ApiError>().having((e) => e.sinSesion, 'sinSesion', true)));
    expect(perdida, 1);
    expect(almacen.datos, isEmpty);
  });

  test('errores por campo y mensajes por estado', () {
    final e = ApiError.desdeRespuesta(
      400,
      jsonEncode({
        'para': ['«x» no es un correo válido.'],
      }),
    );
    expect(e.campo('para'), '«x» no es un correo válido.');
    expect(e.mensaje, '«x» no es un correo válido.');
    expect(ApiError.desdeRespuesta(403, '').mensaje, 'No tienes permiso para esto.');
    expect(ApiError.desdeRespuesta(429, '{"detail":"Espera 30 s."}').mensaje, 'Espera 30 s.');
    expect(ApiError.desdeRespuesta(502, '<html>').mensaje, contains('servidor'));
  });

  test('sin red da un error claro (no una excepción cruda)', () async {
    final c = ApiCliente(
      base: 'https://x/api/v1',
      almacen: almacen,
      cliente: MockClient((r) async => throw http.ClientException('Failed host lookup')),
    );
    await expectLater(c.get('correo/cuentas/'), throwsA(isA<ApiError>().having((e) => e.sinConexion, 'sinConexion', true)));
  });
}
