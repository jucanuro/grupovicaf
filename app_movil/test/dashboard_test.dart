import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/api/sesion.dart';
import 'package:vicaf/main.dart';
import 'package:vicaf/modelos/dashboard.dart';

import 'api_falsa.dart';
import 'datos.dart';

/// Pestaña Inicio (HU-APP-10 a 13) contra el servidor falso.
void main() {
  Future<ApiFalsa> abrir(WidgetTester t) async {
    t.view.physicalSize = const Size(1080, 2400);
    t.view.devicePixelRatio = 3;
    addTearDown(t.view.reset);
    final almacen = AlmacenMemoria()..datos.addAll({'access': 'A1', 'refresh': 'R1'});
    final falsa = ApiFalsa();
    final api = falsa.api(almacen: almacen);
    final sesion = Sesion(api);
    await sesion.iniciar();
    await t.pumpWidget(AppVicaf(sesion: sesion, correo: CorreoApi(api)));
    await t.pumpAndSettle();
    return falsa;
  }

  Finder lista() => find.descendant(of: find.byKey(const Key('lista-dashboard')), matching: find.byType(Scrollable)).first;

  test('el modelo lee la respuesta y deja la tasa en null si no hay decididas', () {
    final d = Dashboard.json(dashboard());
    expect(d.emitidas, 148);
    expect(d.porMes.last.total, 35);
    expect(d.tasaPorMes[1], isNull);
    expect(d.vencidas.first.codigo, 'SOL-2026-0412');
    expect(Dashboard.json(dashboard(conCotizaciones: false)).tasaAceptacion, isNull);
  });

  testWidgets('abre en Inicio con las cifras, las vencidas y el detalle de un mes', (t) async {
    final falsa = await abrir(t);
    expect(falsa.rutas, contains('GET lims/dashboard/'));
    expect(falsa.pedidos.lastWhere((r) => r.url.path.endsWith('lims/dashboard/')).url.queryParameters['periodo'], '6m');
    expect(find.text('Cotizaciones emitidas'), findsOneWidget);
    expect(find.text('148'), findsOneWidget);
    expect(find.text('71 %'), findsOneWidget);
    expect(find.text('▲ 23 más que el periodo anterior'), findsOneWidget);
    expect(find.text('2 solicitudes vencidas'), findsOneWidget);
    expect(find.text('5 días de atraso'), findsOneWidget);

    await t.scrollUntilVisible(find.text('Dic'), 200, scrollable: lista());
    await t.ensureVisible(find.text('Dic'));
    await t.pumpAndSettle();
    await t.tap(find.text('Dic'));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('detalle-mes')), findsOneWidget);
    expect(find.textContaining('Dic 2026: 35 emitidas · 9 aceptadas'), findsOneWidget);

    await t.scrollUntilVisible(find.text('Proyectos por estado'), 300, scrollable: lista());
    expect(find.text('Iniciados en el periodo · 58'), findsOneWidget);
  });

  testWidgets('cambiar a «Este mes» vuelve a pedir y muestra «—» y «Sin datos» si nada se decidió', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.widgetWithText(ChoiceChip, 'Este mes'));
    await t.pumpAndSettle();
    expect(falsa.pedidos.last.url.queryParameters['periodo'], 'mes');
    expect(find.text('—'), findsOneWidget);
    expect(find.text('Aún no hay cotizaciones decididas'), findsOneWidget);
    expect(find.text('Sin datos en este periodo'), findsWidgets);
  });

  testWidgets('sin conexión conserva las últimas cifras y ofrece reintentar', (t) async {
    final falsa = await abrir(t);
    falsa.dashboardFalla = true;
    await t.tap(find.byTooltip('Actualizar'));
    await t.pumpAndSettle();
    expect(find.text('148'), findsOneWidget);
    expect(find.text('Reintentar'), findsOneWidget);
    falsa.dashboardFalla = false;
    await t.tap(find.text('Reintentar'));
    await t.pumpAndSettle();
    expect(find.text('Reintentar'), findsNothing);
  });
}
