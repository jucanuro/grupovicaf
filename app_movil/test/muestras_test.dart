import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/api/sesion.dart';
import 'package:vicaf/main.dart';
import 'package:vicaf/modelos/muestras.dart';

import 'api_falsa.dart';
import 'datos.dart';

/// Pestaña Laboratorio (HU-APP-15 a 19) contra el servidor falso.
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
    // Las muestras viven dentro del proyecto: Laboratorio → proyecto → Muestras.
    await t.tap(find.text('Constructora Cumbe SAC'));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('paso-muestras')));
    await t.pumpAndSettle();
    return falsa;
  }

  test('el modelo lee la recepción y su estado', () {
    final r = Recepcion.json(recepcion(2, estado: 'proceso'));
    expect(r.fila.numero, '00002');
    expect(r.muestras.length, 2);
    expect(r.muestras.first.codigo, startsWith('V-M-2026-PC'));
    expect(r.fila.estado, 'proceso');
    expect(NuevaMuestra(tipo: const Opcion2(1, 'x'), cantidad: 2, masa: '1,5').json()['masa'], '1.5');
  });

  testWidgets('lista las recepciones de 20 en 20 y carga más', (t) async {
    final falsa = await abrir(t);
    expect(falsa.rutas, contains('GET lims/recepciones/'));
    expect(find.text('Muestras · P-VCF-OTE-2026-031'), findsOneWidget);
    expect(find.text('Constructora Cumbe SAC'), findsWidgets);
    final lista = find.descendant(of: find.byKey(const Key('lista-recepciones')), matching: find.byType(Scrollable)).first;
    await t.scrollUntilVisible(find.text('Cargar más'), 400, scrollable: lista);
    expect(find.text('Mostrando 20 de 25'), findsOneWidget);
    await t.drag(lista, const Offset(0, -200));
    await t.tap(find.text('Cargar más'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.text('Mostrando 25 de 25'), 400, scrollable: lista);
  });

  testWidgets('abre una recepción y pide el enlace del PDF', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.text('#1'));
    await t.pumpAndSettle();
    expect(find.textContaining('V-M-2026-PC'), findsWidgets);
    expect(find.text('PDF'), findsOneWidget);
    expect(find.text('WhatsApp'), findsOneWidget);
    expect(find.widgetWithText(FilledButton, 'Muestras'), findsOneWidget);
    await t.tap(find.text('PDF'));
    await t.pumpAndSettle();
    expect(falsa.rutas.any((r) => r.startsWith('POST lims/recepciones/') && r.endsWith('/pdf/')), isTrue);
  });

  testWidgets('registra una recepción nueva con una muestra', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.text('Nueva recepción'));
    await t.pumpAndSettle();
    expect(find.textContaining('P-VCF-OTE-2026-031'), findsOneWidget); // el proyecto ya viene elegido
    await t.enterText(find.byKey(const Key('campo-entrega')), 'Luis Chávez');
    await t.tap(find.byKey(const Key('agregar-muestra')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tipo-muestra')));
    await t.pumpAndSettle();
    await t.tap(find.textContaining('Probeta de concreto').last);
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('campo-descripcion')), 'fc 210');
    await t.tap(find.byKey(const Key('confirmar-muestra')));
    await t.pumpAndSettle();
    await t.tap(find.textContaining('Guardar recepción'));
    await t.pumpAndSettle();
    expect(falsa.recepcionesCreadas, hasLength(1));
    expect(falsa.rutas, contains('POST lims/recepciones/'));
  });
}
