import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/api/sesion.dart';
import 'package:vicaf/main.dart';
import 'package:vicaf/modelos/panel.dart';

import 'api_falsa.dart';
import 'datos.dart';

/// Laboratorio = panel de proyectos (HU-APP-20 a 22): el proyecto nace de una cotización y de él cuelgan las muestras.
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
    await t.tap(find.descendant(of: find.byType(NavigationBar), matching: find.text('Laboratorio')));
    await t.pumpAndSettle();
    return falsa;
  }

  test('el modelo lee el avance, la acción y la cotización', () {
    final p = ProyectoPanel.json(proyectoPanel(31));
    expect(p.cotizacion!.numero, 'VCF-OTE-2026-031');
    expect(p.avance.etapa('por_ingresar')!.cantidad, 3);
    expect(p.avance.accion!.enApp, isTrue);
    final sin = ProyectoPanel.json(proyectoPanel(33, conCotizacion: false));
    expect(sin.cotizacion, isNull);
    expect(sin.avance.sinCotizacion, isTrue);
  });

  testWidgets('abre en el panel de proyectos, «Hoy» por defecto, con avance y acción', (t) async {
    final falsa = await abrir(t);
    expect(falsa.rutas, contains('GET lims/panel/proyectos/'));
    expect(falsa.pedidos.firstWhere((r) => r.url.path.endsWith('panel/proyectos/')).url.queryParameters['periodo'], 'hoy');
    expect(find.text('Proyectos'), findsOneWidget); // sin sección Muestras aparte: todo vive dentro del proyecto
    expect(find.byKey(const Key('secciones-laboratorio')), findsNothing);
    expect(find.text('Constructora Cumbe SAC'), findsOneWidget);
    expect(find.text('17%'), findsWidgets);
    expect(find.text('Registrar 3 muestras'), findsOneWidget);
    expect(find.textContaining('Sin cotización'), findsOneWidget); // el proyecto huérfano avisa
    expect(find.text('Hoy · Todos'), findsOneWidget);
    await t.tap(find.byKey(const Key('abrir-filtros')));
    await t.pumpAndSettle();
    expect(find.textContaining('Todos · 3'), findsOneWidget); // conteos dentro de la hoja
  });

  testWidgets('«Todas las fechas» vuelve a pedir', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.byKey(const Key('abrir-filtros')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('filtro-todas')));
    await t.tap(find.byKey(const Key('filtros-aplicar')));
    await t.pumpAndSettle();
    expect(find.text('Todas las fechas · Todos'), findsOneWidget);
    expect(falsa.pedidos.last.url.queryParameters['periodo'], 'todas');
  });

  testWidgets('corrige las muestras previstas del proyecto', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.text('Constructora Cumbe SAC'));
    await t.pumpAndSettle();
    await t.ensureVisible(find.byKey(const Key('editar-previstas')));
    await t.tap(find.byKey(const Key('editar-previstas')));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('campo-previstas')), '7');
    await t.tap(find.byKey(const Key('guardar-previstas')));
    await t.pumpAndSettle();
    expect(falsa.rutas, contains('PATCH lims/panel/proyectos/31/'));
    expect(find.text('Corregir muestras previstas (7)'), findsOneWidget);
  });

  testWidgets('el detalle muestra la cadena cotización → proyecto → muestras y registra desde ahí', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.text('Constructora Cumbe SAC'));
    await t.pumpAndSettle();
    expect(find.text('Cotización'), findsOneWidget);
    expect(find.text('VCF-OTE-2026-031'), findsOneWidget);
    expect(find.text('Aceptada'), findsOneWidget);
    expect(find.text('Muestras'), findsOneWidget);
    expect(find.text('1 de 4 registradas'), findsOneWidget);
    expect(find.text('Siguiente etapa'), findsOneWidget); // registrar muestras es lo que sigue
    // «Muestras» abre las recepciones de ESTE proyecto.
    await t.tap(find.byKey(const Key('paso-muestras')));
    await t.pumpAndSettle();
    expect(falsa.pedidos.last.url.queryParameters['proyecto_id'], '31');
    await t.tap(find.byType(BackButton));
    await t.pumpAndSettle();
    // La acción urgente abre «Nueva recepción» con el proyecto ya elegido.
    await t.scrollUntilVisible(find.byKey(const Key('accion-registrar')), 200, scrollable: find.byType(Scrollable).first);
    await t.tap(find.byKey(const Key('accion-registrar')));
    await t.pumpAndSettle();
    expect(find.text('Recepción'), findsOneWidget);
    expect(find.textContaining('P-VCF-OTE-2026-031'), findsWidgets);
    expect(find.byKey(const Key('razon-social')), findsOneWidget);
  });

  testWidgets('una acción que aún se hace en escritorio se explica, sin botón', (t) async {
    await abrir(t);
    await t.tap(find.text('Inmobiliaria Cajamarca SA'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.text('Revisar y emitir informe'), 200, scrollable: find.byType(Scrollable).first);
    expect(find.byKey(const Key('accion-registrar')), findsNothing);
    expect(find.text('Revisar y emitir informe'), findsOneWidget);
    expect(find.text('Siguiente etapa'), findsOneWidget); // aquí lo que sigue es el informe
    expect(find.textContaining('escritorio'), findsWidgets);
  });
}
