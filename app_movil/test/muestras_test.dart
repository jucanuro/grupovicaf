import 'dart:convert';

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
    // «Mostrando…» va debajo de «Cargar más»: se baja hasta él (cuántas cabeceras de fecha hay depende del día de hoy).
    await t.scrollUntilVisible(find.text('Mostrando 20 de 25'), 400, scrollable: lista);
    expect(find.text('Cargar más'), findsOneWidget);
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

  testWidgets('registra una recepción como en escritorio: Control → Muestras con ID de laboratorio', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.text('Nueva recepción'));
    await t.pumpAndSettle();
    expect(find.textContaining('P-VCF-OTE-2026-031'), findsWidgets); // el proyecto ya viene elegido
    expect(find.byKey(const Key('razon-social')), findsOneWidget);
    // Procedencia y responsable de entrega son obligatorios: sin ellos no pasa a Muestras.
    await t.tap(find.byKey(const Key('continuar-muestras')));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('agregar-muestra')), findsNothing);
    await t.enterText(find.byKey(const Key('campo-procedencia')), 'Cantera La Gloria');
    await t.enterText(find.byKey(const Key('campo-entrega')), 'Luis Chávez');
    await t.tap(find.byKey(const Key('continuar-muestras')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('agregar-muestra')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tipo-muestra')));
    await t.pumpAndSettle();
    await t.tap(find.textContaining('Probeta de concreto').last);
    await t.pumpAndSettle();
    expect(find.text('ID de laboratorio: V-M-2026-PC-0085'), findsOneWidget);
    await t.enterText(find.byKey(const Key('campo-descripcion')), 'fc 210');
    await t.tap(find.byKey(const Key('confirmar-muestra'))); // «Agregar a la lista» y sigue en la misma pantalla
    await t.pumpAndSettle();
    expect(find.text('ID de laboratorio: V-M-2026-PC-0086'), findsOneWidget); // la siguiente
    await t.tap(find.byKey(const Key('muestras-listo')));
    await t.pumpAndSettle();
    expect(find.text('V-M-2026-PC-0085'), findsOneWidget);
    await t.tap(find.byTooltip('Duplicar'));
    await t.pumpAndSettle();
    expect(find.text('V-M-2026-PC-0086'), findsOneWidget); // las copias reciben el número que sigue
    await t.tap(find.byKey(const Key('finalizar-recepcion')));
    await t.pumpAndSettle();
    expect(falsa.recepcionesCreadas, hasLength(1));
    expect(falsa.rutas, contains('POST lims/recepciones/'));
    final cuerpo = jsonDecode(
      falsa.pedidos.lastWhere((r) => r.method == 'POST' && r.url.path.endsWith('lims/recepciones/')).body,
    ) as Map<String, dynamic>;
    expect(cuerpo['procedencia'], 'Cantera La Gloria');
    expect((cuerpo['muestras'] as List), hasLength(2));
  });

  testWidgets('crea un tipo de muestra nuevo desde el registro', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.text('Nueva recepción'));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('campo-procedencia')), 'Obra');
    await t.enterText(find.byKey(const Key('campo-entrega')), 'Luis');
    await t.tap(find.byKey(const Key('continuar-muestras')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('agregar-muestra')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tipo-muestra')));
    await t.pumpAndSettle();
    await t.tap(find.text('+ Nuevo tipo'));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('tipo-nombre')), 'Roca');
    await t.enterText(find.byKey(const Key('tipo-sigla')), 'ro');
    await t.tap(find.byKey(const Key('tipo-guardar')));
    await t.pumpAndSettle();
    expect(falsa.rutas, contains('POST lims/catalogos/muestras/tipos/'));
    expect(find.text('ID de laboratorio: V-M-2026-RO-0001'), findsOneWidget);
  });

  Future<void> llenarYFinalizar(WidgetTester t) async {
    await t.tap(find.text('Nueva recepción'));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('campo-procedencia')), 'Cantera');
    await t.enterText(find.byKey(const Key('campo-entrega')), 'Luis');
    await t.tap(find.byKey(const Key('continuar-muestras')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('agregar-muestra')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tipo-muestra')));
    await t.pumpAndSettle();
    await t.tap(find.textContaining('Probeta de concreto').last);
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('confirmar-muestra')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('muestras-listo')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('finalizar-recepcion')));
    await t.pumpAndSettle();
  }

  testWidgets('si pasa de las muestras previstas y no puede autorizar, lo bloquea', (t) async {
    final falsa = await abrir(t);
    falsa.excede = 'excede_bloqueado';
    await llenarYFinalizar(t);
    expect(find.byKey(const Key('excede-bloqueado')), findsOneWidget);
    expect(find.textContaining('La cotización prevé 2 muestras'), findsOneWidget);
    expect(falsa.recepcionesCreadas, isEmpty);
  });

  testWidgets('si pasa de lo previsto y puede autorizar, pide el motivo y guarda', (t) async {
    final falsa = await abrir(t);
    falsa.excede = 'excede_autorizable';
    await llenarYFinalizar(t);
    expect(find.byKey(const Key('excede-autorizable')), findsOneWidget);
    expect(find.byKey(const Key('autorizar-exceso')), findsOneWidget);
    await t.enterText(find.byKey(const Key('motivo-exceso')), 'Una calicata más');
    await t.pump();
    await t.tap(find.byKey(const Key('autorizar-exceso')));
    await t.pumpAndSettle();
    expect(falsa.recepcionesCreadas, hasLength(1));
    final ultimo = jsonDecode(
      falsa.pedidos.lastWhere((r) => r.method == 'POST' && r.url.path.endsWith('lims/recepciones/')).body,
    ) as Map<String, dynamic>;
    expect(ultimo['motivo_exceso'], 'Una calicata más');
  });
}
