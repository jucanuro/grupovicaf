import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/api/sesion.dart';
import 'package:vicaf/main.dart';
import 'package:vicaf/pantallas/redactar.dart';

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

  // La app abre en Inicio (dashboard del LIMS, [Decisión Gerente 2026-12-09]); el correo es la segunda pestaña.
  Future<void> alCorreo(WidgetTester t) async {
    await t.tap(find.descendant(of: find.byType(NavigationBar), matching: find.text('Correo')));
    await t.pumpAndSettle();
  }

  Finder lista() => find.descendant(of: find.byKey(const Key('lista-correos')), matching: find.byType(Scrollable)).first;

  Future<ApiFalsa> dentro(WidgetTester t) async {
    final (falsa, _) = await abrir(t);
    await t.enterText(find.byType(TextField).at(0), 'raquel');
    await t.enterText(find.byType(TextField).at(1), 'buena');
    await t.tap(find.text('Entrar'));
    await t.pumpAndSettle();
    await alCorreo(t);
    return falsa;
  }

  testWidgets('entrar, ver la bandeja, cargar más, abrir y responder', (t) async {
    final (falsa, sesion) = await abrir(t);
    await t.enterText(find.byType(TextField).at(0), 'raquel');
    await t.enterText(find.byType(TextField).at(1), 'buena');
    await t.tap(find.text('Entrar'));
    await t.pumpAndSettle();
    expect(sesion.estado, EstadoSesion.dentro);
    expect(find.text('Cotizaciones emitidas'), findsOneWidget); // abre en Inicio
    await alCorreo(t);
    expect(find.text('Bandeja de entrada'), findsOneWidget);
    expect(find.text('Cotización 1'), findsOneWidget);
    expect(find.text('Correo'), findsOneWidget); // barra inferior
    expect(find.text('Laboratorio'), findsOneWidget);

    // Pie de la lista
    await t.scrollUntilVisible(find.text('Cargar más'), 400, scrollable: lista());
    expect(find.text('Mostrando 1–20 de 45'), findsOneWidget);
    await t.drag(lista(), const Offset(0, -200)); // que «Redactar» no tape el botón
    await t.pumpAndSettle();
    await t.tap(find.text('Cargar más'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.text('Mostrando 1–40 de 45'), 400, scrollable: lista());

    // Abrir el hilo 1
    await t.scrollUntilVisible(find.text('Cotización 1'), -600, scrollable: lista());
    await t.tap(find.text('Cotización 1'));
    await t.pumpAndSettle();
    expect(find.textContaining('Posible suplantación'), findsOneWidget);
    expect(find.textContaining('imágenes externas'), findsOneWidget);
    expect(find.textContaining('planos.pdf'), findsOneWidget);
    expect(find.byTooltip('Ver'), findsOneWidget);
    expect(find.byTooltip('Descargar'), findsOneWidget);

    // Responder: el servidor arma el borrador con los destinatarios, como la web
    await t.tap(find.text('Responder'));
    await t.pumpAndSettle();
    final crear = falsa.pedidos.lastWhere((r) => r.method == 'POST' && r.url.path.endsWith('/borradores/'));
    expect(jsonDecode(crear.body), {'responder_a': 100, 'modo': 'responder'});
    expect(find.text('obra@cliente.example'), findsOneWidget);
    expect(find.text('RE: Cotización 1'), findsOneWidget);
    expect(find.textContaining('se cita al enviar'), findsOneWidget);
    expect(find.byKey(const Key('vista-firma'), skipOffstage: false), findsOneWidget); // la firma del correo web
    await t.enterText(find.byType(TextField).last, 'Gracias, lo revisamos hoy.');
    await t.tap(find.text('Enviar'));
    await t.pumpAndSettle();
    final guardado = falsa.pedidos.lastWhere((r) => r.method == 'PATCH');
    final cuerpo = jsonDecode(guardado.body) as Map<String, dynamic>;
    expect(cuerpo['texto'], 'Gracias, lo revisamos hoy.');
    expect(cuerpo['para'], ['obra@cliente.example']);
    expect(falsa.rutas, contains('POST correo/borradores/90/enviar/'));
    // HU-LIMS-62: el aviso trae «Deshacer»; al pulsarlo vuelve a Borradores y se reabre el redactor.
    expect(find.text('Mensaje enviado.'), findsOneWidget);
    await t.tap(find.text('Deshacer'));
    await t.pumpAndSettle();
    expect(falsa.rutas, contains('POST correo/mensajes/90/deshacer/'));
    expect(find.textContaining('Envío deshecho'), findsOneWidget);
    expect(falsa.rutas, contains('GET correo/borradores/90/')); // se reabre el borrador
    expect(find.byType(PantallaRedactar), findsOneWidget);
  });

  testWidgets('seleccionar con pulsación larga y archivar', (t) async {
    final falsa = await dentro(t);
    await t.longPress(find.text('Cotización 2'));
    await t.pumpAndSettle();
    expect(find.byTooltip('Archivar'), findsOneWidget);
    await t.tap(find.text('Cotización 3'));
    await t.pumpAndSettle();
    expect(find.text('2'), findsWidgets);
    await t.tap(find.byTooltip('Archivar'));
    await t.pumpAndSettle();
    final pedido = falsa.pedidos.lastWhere((r) => r.url.path.endsWith('/acciones/'));
    expect(jsonDecode(pedido.body), {
      'accion': 'archivar',
      'hilos': [2, 3],
      'mensajes': [],
      'origen': 11,
    });
    expect(find.text('Cotización 2'), findsNothing);
    expect(find.textContaining('archivada'), findsOneWidget);
  });

  testWidgets('Filtros abre una hoja con todo a la vista y aplica', (t) async {
    final falsa = await dentro(t);
    t.view.physicalSize = const Size(900, 1800);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    await t.pumpAndSettle();
    await t.tap(find.byTooltip('Filtros'));
    await t.pumpAndSettle();
    expect(find.text('Vencidos'), findsOneWidget);
    expect(find.text('Prioridad alta'), findsOneWidget);
    expect(find.text('Rotura de probetas'), findsOneWidget);
    await t.tap(find.text('Míos'));
    await t.tap(find.text('Rotura de probetas'));
    await t.pumpAndSettle();
    await t.tap(find.text('Ver resultados'));
    await t.pumpAndSettle();
    final q = falsa.pedidos.lastWhere((r) => r.url.path.endsWith('/hilos/')).url.queryParameters;
    expect(q['asignado'], 'yo');
    expect(q['etiqueta'], '1');
    expect(find.byType(InputChip), findsNWidgets(2)); // filtros activos, con X para quitarlos
  });

  testWidgets('Agenda: muestra lo de hoy, crea y completa una actividad', (t) async {
    final falsa = await dentro(t);
    await t.tap(find.text('Agenda'));
    await t.pumpAndSettle();
    expect(find.text('Visita a obra Baños del Inca'), findsOneWidget);
    expect(find.textContaining('Baños del Inca'), findsWidgets);

    // detalle y completar
    await t.tap(find.text('Visita a obra Baños del Inca'));
    await t.pumpAndSettle();
    expect(find.text('Frank Vigo'), findsWidgets);
    await t.tap(find.text('Completar'));
    await t.pumpAndSettle();
    final cambio = falsa.pedidos.lastWhere((r) => r.method == 'PATCH' && r.url.path.endsWith('/agenda/actividades/40/'));
    expect(jsonDecode(cambio.body), {'estado': 'COMPLETADA'});

    // nueva actividad
    await t.tap(find.text('Nueva actividad'));
    await t.pumpAndSettle();
    await t.enterText(find.byType(TextField).first, 'Reunión con Frank');
    await t.tap(find.text('Guardar'));
    await t.pumpAndSettle();
    final nueva = jsonDecode(
      falsa.pedidos.lastWhere((r) => r.method == 'POST' && r.url.path.endsWith('/agenda/actividades/')).body,
    );
    expect(nueva['titulo'], 'Reunión con Frank');
    expect(nueva['calendario_id'], 1);
    expect(nueva['recordatorios'], [30]);
    expect(find.text('Reunión con Frank'), findsOneWidget);
  });

  testWidgets('el menú lateral lista las cuentas y sus carpetas y cambia de carpeta', (t) async {
    await dentro(t);
    await t.tap(find.byTooltip('Menú'));
    await t.pumpAndSettle();
    expect(find.text('VICAF'), findsOneWidget);
    expect(find.text('Nueva carpeta'), findsWidgets);
    await t.tap(find.text('Enviados').first);
    await t.pumpAndSettle();
    expect(find.byTooltip('Menú'), findsOneWidget); // cerró el menú
  });

  testWidgets('seguimiento: estado y nota interna', (t) async {
    final falsa = await dentro(t);
    await t.tap(find.text('Cotización 1'));
    await t.pumpAndSettle();
    await t.tap(find.text('Seguimiento'));
    await t.pumpAndSettle();
    expect(find.text('Sin responsable'), findsOneWidget);

    await t.tap(find.text('Estado'));
    await t.pumpAndSettle();
    await t.tap(find.text('En proceso'));
    await t.pumpAndSettle();
    final seg = falsa.pedidos.lastWhere((r) => r.url.path.endsWith('/seguimiento/'));
    expect(jsonDecode(seg.body), {'estado': 'en_proceso'});
    expect(find.text('En proceso'), findsWidgets);

    await t.scrollUntilVisible(
      find.text('Nota'),
      200,
      scrollable: find.descendant(of: find.byKey(const Key('seguimiento')), matching: find.byType(Scrollable)).first,
    );
    await t.pumpAndSettle();
    await t.tap(find.text('Nota'));
    await t.pumpAndSettle();
    await t.enterText(find.byType(TextField).last, 'Llamar al ingeniero');
    await t.tap(find.text('Guardar'));
    await t.pumpAndSettle();
    expect(find.text('Llamar al ingeniero'), findsOneWidget);
  });

  testWidgets('pendientes muestra tareas vencidas (desde Más y desde el menú del correo)', (t) async {
    await dentro(t);
    await t.tap(find.text('Más'));
    await t.pumpAndSettle();
    await t.tap(find.text('Pendientes'));
    await t.pumpAndSettle();
    expect(find.text('Enviar oferta corregida'), findsOneWidget);
    expect(find.textContaining('1 vencido'), findsOneWidget);
    await t.tap(find.byType(BackButton));
    await t.pumpAndSettle();
    await alCorreo(t);
    await t.tap(find.byTooltip('Menú'));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('cajon-pendientes')));
    await t.pumpAndSettle();
    expect(find.text('Enviar oferta corregida'), findsOneWidget);
    expect(find.textContaining('1 vencido'), findsOneWidget);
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
    expect(find.text('Cotizaciones emitidas'), findsOneWidget);
    await t.tap(find.text('Más'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.text('Cerrar sesión'), 200, scrollable: find.byType(Scrollable).last);
    await t.pumpAndSettle();
    await t.tap(find.text('Cerrar sesión'));
    await t.pumpAndSettle();
    await t.tap(find.widgetWithText(FilledButton, 'Cerrar sesión'));
    await t.pumpAndSettle();
    expect(find.text('Entrar'), findsOneWidget);
    expect(almacen.datos, isEmpty);
    expect(falsa.rutas, contains('POST auth/logout/'));
  });
}
