import 'package:flutter_test/flutter_test.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/pantallas/bandeja_estado.dart';

import 'api_falsa.dart';

void main() {
  test('20 por página, «Cargar más» suma la siguiente y «Mostrando» acumula', () async {
    final falsa = ApiFalsa();
    final e = BandejaEstado(CorreoApi(falsa.api(almacen: AlmacenMemoria()..datos['access'] = 'A')));
    await e.iniciar();
    expect(e.cuenta!.slug, 'informes');
    expect(e.carpeta!.id, 11);
    expect(e.filas.length, 20);
    expect(e.mostrando, 'Mostrando 1–20 de 45');
    expect(falsa.pedidos.last.url.queryParameters, {'p': '1', 'por_pagina': '20'});

    await e.cargarMas();
    await e.cargarMas();
    expect(e.filas.length, 45);
    expect(e.hayMas, isFalse);
    expect(e.mostrando, 'Mostrando 1–45 de 45');
    await e.cargarMas(); // ya no pide nada
    expect(falsa.rutas.where((r) => r.contains('/hilos/')).length, 3);
  });

  test('no repite filas si entró correo nuevo entre páginas', () async {
    final falsa = ApiFalsa();
    final e = BandejaEstado(CorreoApi(falsa.api()));
    await e.iniciar();
    e.filas.removeLast(); // simula que la fila 20 ya bajó a la página 2
    e.filas.add(e.filas.first);
    await e.cargarMas();
    expect(e.filas.map((f) => f.id).toSet().length, e.filas.length - 1);
  });

  test('marcarLeida quita el punto sin recargar', () async {
    final e = BandejaEstado(CorreoApi(ApiFalsa().api()));
    await e.iniciar();
    expect(e.filas.first.noLeido, isTrue);
    e.marcarLeida(e.filas.first.id);
    expect(e.filas.first.noLeido, isFalse);
  });

  test('bandeja vacía', () async {
    final falsa = ApiFalsa()..totalBandeja = 0;
    final e = BandejaEstado(CorreoApi(falsa.api()));
    await e.iniciar();
    expect(e.filas, isEmpty);
    expect(e.mostrando, '');
    expect(e.hayMas, isFalse);
  });
}
