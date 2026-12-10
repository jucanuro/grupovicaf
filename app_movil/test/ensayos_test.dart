import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/api/sesion.dart';
import 'package:vicaf/main.dart';
import 'package:vicaf/modelos/ensayos.dart';

import 'api_falsa.dart';
import 'datos.dart';

/// Ensayos dentro del proyecto (HU-APP-23 a 26): solicitud de ensayo como en escritorio.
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
    await t.tap(find.text('Constructora Cumbe SAC'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.byKey(const Key('paso-ensayos')), 200, scrollable: find.byType(Scrollable).first);
    await t.tap(find.byKey(const Key('paso-ensayos')));
    await t.pumpAndSettle();
    return falsa;
  }

  test('el modelo lee la solicitud agrupada por ensayo', () {
    final s = Solicitud.json(solicitudDetalle());
    expect(s.fila.codigo, 'SOL-031-2026-001');
    expect(s.fila.etapa, 'iniciar');
    expect(s.grupos.single.lineas, hasLength(3));
    expect(s.incidencias.single.autorizada, isTrue);
    final e = EstadoAsignacion.json(asignacionProyecto());
    expect(e.pendientes.map((p) => p.nombre), ['Compresión de probetas', 'Granulometría']);
    expect(e.solicitudId, isNull);
  });

  test('una fila de asignar está completa con muestras, técnico y entrega', () {
    final f = FilaAsignar(clave: 11, nombre: 'C', norma: '', metodo: '');
    expect(f.vacia, isTrue);
    f.muestras.add(1);
    expect(f.parcial, isTrue);
    f
      ..tecnicoId = 5
      ..entrega = DateTime(2099, 1, 1);
    expect(f.completa, isTrue);
    expect(FilaAsignar(clave: null, servicioPk: 9, nombre: 'H', norma: '', metodo: '').servicio, 'x9');
  });

  testWidgets('lista las solicitudes del proyecto por etapa e inicia', (t) async {
    final falsa = await abrir(t);
    expect(find.text('SOL-031-2026-001'), findsOneWidget);
    expect(find.text('Por iniciar'), findsWidgets);
    expect(find.text('2 muestras sin ensayo asignado'), findsOneWidget);
    expect(falsa.rutas, contains('GET lims/panel/proyectos/31/solicitudes/'));
    await t.tap(find.byKey(const Key('iniciar-50')));
    await t.pumpAndSettle();
    expect(falsa.rutas, contains('POST lims/solicitudes/50/iniciar/'));
    expect(find.text('Por registrar'), findsWidgets);
    expect(find.byKey(const Key('iniciar-50')), findsNothing);
  });

  testWidgets('abre la solicitud con sus líneas, incidencias y PDF', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.text('SOL-031-2026-001'));
    await t.pumpAndSettle();
    expect(find.text('Compresión de probetas'), findsOneWidget);
    expect(find.text('V-M-2026-PC-0002'), findsOneWidget);
    await t.scrollUntilVisible(find.text('Probeta 2 con fisura'), 200, scrollable: find.byType(Scrollable).first);
    expect(find.text('Probeta 2 con fisura'), findsOneWidget);
    await t.scrollUntilVisible(find.byKey(const Key('pdf-solicitud')), -200, scrollable: find.byType(Scrollable).first);
    await t.tap(find.byKey(const Key('pdf-solicitud')));
    await t.pumpAndSettle();
    expect(falsa.rutas, contains('POST lims/solicitudes/50/pdf/'));
  });

  testWidgets('asigna ensayos como escritorio: muestras, técnico y entrega por ensayo', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.byKey(const Key('fab-asignar')));
    await t.pumpAndSettle();
    final lista = find.descendant(of: find.byKey(const Key('lista-asignar')), matching: find.byType(Scrollable)).first;
    expect(find.text('Compresión de probetas', skipOffstage: false), findsOneWidget);
    expect(find.text('Granulometría', skipOffstage: false), findsOneWidget);

    // Sin entrega programada no se guarda.
    await t.tap(find.byKey(const Key('guardar-solicitud')));
    await t.pumpAndSettle();
    expect(find.text('Indica la entrega programada (o el plazo en días).'), findsOneWidget);
    expect(falsa.asignaciones, isEmpty);

    // Plazo en días → entrega programada; los ensayos la toman como fecha.
    await t.enterText(find.byKey(const Key('campo-plazo')), '10');
    await t.pumpAndSettle();

    // Compresión: las dos probetas («Solo Probeta»), con «Para todos» el técnico.
    await t.scrollUntilVisible(find.byKey(const Key('muestras-fila-0')), 200, scrollable: lista);
    await t.drag(lista, const Offset(0, -200));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('muestras-fila-0')));
    await t.pumpAndSettle();
    await t.tap(find.text('Solo Probeta'));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('muestras-listo')));
    await t.pumpAndSettle();
    expect(find.text('2 muestras'), findsOneWidget);
    await t.scrollUntilVisible(find.byKey(const Key('tecnico-todos')), -200, scrollable: lista);
    await t.tap(find.byKey(const Key('tecnico-todos')));
    await t.pumpAndSettle();
    await t.tap(find.text('Luis Técnico').last);
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('aplicar-todos')));
    await t.pumpAndSettle();
    // Granulometría queda con técnico pero sin muestras: incompleta, no deja guardar.
    await t.tap(find.byKey(const Key('guardar-solicitud')));
    await t.pumpAndSettle();
    expect(find.textContaining('Completa o vacía: Granulometría'), findsOneWidget);
    await t.scrollUntilVisible(find.byKey(const Key('muestras-fila-1')), 200, scrollable: lista);
    await t.drag(lista, const Offset(0, -200));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('muestras-fila-1')));
    await t.pumpAndSettle();
    await t.tap(find.text('Solo Suelo'));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('muestras-listo')));
    await t.pumpAndSettle();
    expect(find.text('3 líneas de ensayo por guardar'), findsOneWidget);

    await t.tap(find.byKey(const Key('guardar-solicitud')));
    await t.pumpAndSettle();
    final cuerpo = falsa.asignaciones.single;
    final lineas = (cuerpo['lineas'] as List).cast<Map<String, dynamic>>();
    expect(lineas.map((l) => (l['muestra_id'], l['servicio'], l['tecnico_id'])), [(1, '11', 5), (2, '11', 5), (3, '12', 5)]);
    expect(cuerpo['fecha_entrega'], isNotNull);
    expect(lineas.first['entrega'], cuerpo['fecha_entrega']);
    // Al guardar se abre la solicitud.
    expect(find.byKey(const Key('detalle-solicitud')), findsOneWidget);
  });

  testWidgets('«Añadir ensayo» del catálogo deja constancia en las incidencias', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.byKey(const Key('fab-asignar')));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('campo-plazo')), '5');
    await t.pumpAndSettle();
    final lista = find.descendant(of: find.byKey(const Key('lista-asignar')), matching: find.byType(Scrollable)).first;
    await t.scrollUntilVisible(find.byKey(const Key('anadir-ensayo')), 200, scrollable: lista);
    await t.drag(lista, const Offset(0, -200));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('anadir-ensayo')));
    await t.pumpAndSettle();
    await t.tap(find.text('Contenido de humedad'));
    await t.pumpAndSettle();
    expect(find.text('Adicional', skipOffstage: false), findsOneWidget);
    await t.scrollUntilVisible(find.textContaining('Ensayo adicional agregado: Contenido de humedad'), 200, scrollable: lista);
    expect(find.textContaining('Ensayo adicional agregado: Contenido de humedad'), findsOneWidget);
    await t.tap(find.byKey(const Key('guardar-solicitud')));
    await t.pumpAndSettle();
    final cuerpo = falsa.asignaciones.single;
    expect((cuerpo['incidencias'] as List).single['detalle'], contains('Contenido de humedad'));
    expect(cuerpo['lineas'], isEmpty); // el adicional sin muestras ni técnico no se manda
  });
}
