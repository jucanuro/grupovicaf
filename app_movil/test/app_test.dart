import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/api/sesion.dart';
import 'package:vicaf/main.dart';

import 'api_falsa.dart';

void main() {
  Future<(ApiFalsa, Sesion)> abrir(WidgetTester t, {bool temporal = false}) async {
    t.view.physicalSize = const Size(1080, 2400);
    t.view.devicePixelRatio = 3;
    addTearDown(t.view.reset);
    final falsa = ApiFalsa()..temporal = temporal;
    final api = falsa.api();
    final sesion = Sesion(api);
    await sesion.iniciar();
    await t.pumpWidget(AppVicaf(sesion: sesion, correo: CorreoApi(api)));
    await t.pumpAndSettle();
    return (falsa, sesion);
  }

  testWidgets('login incorrecto muestra el error del servidor', (t) async {
    await abrir(t);
    await t.enterText(find.byType(TextField).at(0), 'raquel');
    await t.enterText(find.byType(TextField).at(1), 'mala');
    await t.tap(find.text('Entrar'));
    await t.pumpAndSettle();
    expect(find.text('Usuario o contraseña incorrectos.'), findsOneWidget);
  });

  testWidgets('entrar, ver la bandeja, cargar más, abrir y responder', (t) async {
    final (falsa, sesion) = await abrir(t);
    await t.enterText(find.byType(TextField).at(0), 'raquel');
    await t.enterText(find.byType(TextField).at(1), 'buena');
    await t.tap(find.text('Entrar'));
    await t.pumpAndSettle();
    expect(sesion.estado, EstadoSesion.dentro);
    expect(find.text('Bandeja de entrada'), findsOneWidget);
    expect(find.text('Cotización 1'), findsOneWidget);

    // Pie de la lista
    await t.scrollUntilVisible(find.text('Cargar más'), 400);
    expect(find.text('Mostrando 1–20 de 45'), findsOneWidget);
    await t.tap(find.text('Cargar más'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.text('Mostrando 1–40 de 45'), 400);

    // Abrir el hilo 1
    await t.scrollUntilVisible(find.text('Cotización 1'), -600);
    await t.tap(find.text('Cotización 1'));
    await t.pumpAndSettle();
    expect(find.textContaining('Posible suplantación'), findsOneWidget);
    expect(find.textContaining('imágenes externas'), findsOneWidget);
    expect(find.textContaining('planos.pdf'), findsOneWidget);

    // Responder: sin tocar destinatarios, el servidor decide
    await t.tap(find.text('Responder'));
    await t.pumpAndSettle();
    expect(find.text('obra@cliente.example'), findsOneWidget);
    await t.enterText(find.byType(TextField).last, 'Gracias, lo revisamos hoy.');
    await t.tap(find.byTooltip('Enviar'));
    await t.pumpAndSettle();
    final envio = falsa.pedidos.lastWhere((r) => r.url.path.endsWith('/responder/'));
    final cuerpo = jsonDecode(envio.body) as Map<String, dynamic>;
    expect(cuerpo['modo'], 'responder');
    expect(cuerpo['texto'], 'Gracias, lo revisamos hoy.');
    expect(cuerpo['mensaje_id'], 100);
    expect(cuerpo['clave'], isNotEmpty);
    expect(cuerpo.containsKey('para'), isFalse);
    expect(find.textContaining('Enviando'), findsOneWidget);
  });

  testWidgets('clave temporal obliga a cambiarla', (t) async {
    final (_, sesion) = await abrir(t, temporal: true);
    await t.enterText(find.byType(TextField).at(0), 'raquel');
    await t.enterText(find.byType(TextField).at(1), 'buena');
    await t.tap(find.text('Entrar'));
    await t.pumpAndSettle();
    expect(sesion.estado, EstadoSesion.debeCambiarClave);
    expect(find.text('Cambiar contraseña'), findsOneWidget);
  });

  testWidgets('cerrar sesión vuelve al login y borra los tokens', (t) async {
    final almacen = AlmacenMemoria()..datos.addAll({'access': 'A1', 'refresh': 'R1'});
    final falsa = ApiFalsa();
    final api = falsa.api(almacen: almacen);
    final sesion = Sesion(api);
    await sesion.iniciar();
    await t.pumpWidget(AppVicaf(sesion: sesion, correo: CorreoApi(api)));
    await t.pumpAndSettle();
    expect(find.text('Bandeja de entrada'), findsOneWidget);
    await t.tap(find.byTooltip('Open navigation menu'));
    await t.pumpAndSettle();
    await t.tap(find.text('Cerrar sesión'));
    await t.pumpAndSettle();
    expect(find.text('Entrar'), findsOneWidget);
    expect(almacen.datos, isEmpty);
    expect(falsa.rutas, contains('POST auth/logout/'));
  });
}
