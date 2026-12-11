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

  test('un ensayo abre una fila por unidad cotizada; sin muestra no se guarda', () {
    final f = FilaAsignar(clave: 11, nombre: 'C', norma: '', metodo: '', cantidad: 3)
      ..llenarEnOrden(3, [1, 2], DateTime(2099, 1, 1));
    expect(f.lineas.map((l) => l.muestra), [1, 2, null]);
    expect(f.vacia, isFalse);
    expect(f.parcial, isFalse); // con muestra y sin técnico: pendiente, no se guarda ni bloquea
    expect(f.pendientes, 2);
    expect(f.completa, isFalse);
    for (final l in f.lineas) {
      l.tecnicoId = 5;
    }
    expect(f.completa, isTrue);
    expect(f.listas.length, 2); // la tercera, sin muestra, no se guarda
    expect(f.uniforme, isTrue);
    f.lineas[1].tecnicoId = 6;
    expect(f.uniforme, isFalse);
    expect(FilaAsignar(clave: null, servicioPk: 9, nombre: 'H', norma: '', metodo: '').servicio, 'x9');
  });

  test('prellena primero las muestras del tipo del ensayo; sin ninguna de su tipo, todas', () {
    const ms = [
      MuestraAsignable(id: 1, codigo: 'A', tipo: 'Probeta', sigla: 'PC'),
      MuestraAsignable(id: 2, codigo: 'B', tipo: 'Suelo', sigla: 'SU'),
      MuestraAsignable(id: 3, codigo: 'C', tipo: 'Probeta', sigla: 'PC'),
    ];
    final f = FilaAsignar(clave: 1, nombre: 'X', norma: '', metodo: '', cantidad: 3, tiposMuestra: const ['PC']);
    expect(f.candidatas(ms), [1, 3]);
    f.llenarEnOrden(3, f.candidatas(ms), null);
    expect(f.lineas.map((l) => l.muestra), [1, 3, null]); // la de suelo no se prellena; esa fila queda vacía
    final g = FilaAsignar(clave: 2, nombre: 'Y', norma: '', metodo: '', tiposMuestra: const ['R']);
    expect(g.candidatas(ms), [1, 2, 3]); // ninguna roca: orden de la recepción
  });

  test('con unidades ya guardadas: solo las que faltan, sin repetir muestras y numeradas sobre lo cotizado', () {
    const ms = [
      MuestraAsignable(id: 1, codigo: 'A', tipo: 'Probeta', sigla: 'PC'),
      MuestraAsignable(id: 2, codigo: 'B', tipo: 'Probeta', sigla: 'PC'),
      MuestraAsignable(id: 3, codigo: 'C', tipo: 'Probeta', sigla: 'PC'),
    ];
    final f = FilaAsignar(clave: 1, nombre: 'X', norma: '', metodo: '', cantidad: 2, cotizadas: 3, excluir: const [1]);
    f.llenarEnOrden(2, f.candidatas(ms), null);
    expect(f.lineas.map((l) => l.muestra), [2, 3]);
    expect(f.desde, 1); // «2 de 3» y «3 de 3»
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

  testWidgets('la solicitud iniciada registra resultados como escritorio: pasos, sesión, medir y cada ensayo', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.byKey(const Key('iniciar-50')));
    await t.pumpAndSettle();
    await t.tap(find.text('SOL-031-2026-001'));
    await t.pumpAndSettle();
    expect(falsa.rutas, contains('GET lims/solicitudes/50/resultados/'));
    expect(find.text('Registrar resultados'), findsOneWidget);
    expect(find.textContaining('sigue en escritorio'), findsNothing);
    final lista = find.descendant(of: find.byKey(const Key('detalle-solicitud')), matching: find.byType(Scrollable)).first;
    await t.scrollUntilVisible(find.byKey(const Key('registrar-81')), 300, scrollable: lista);
    expect(find.text('Fotos 3 de 6'), findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('registrar-81')), matching: find.text('Continuar')), findsOneWidget);
    // Cada ensayo abre su registro (el mismo de Programa del día).
    await t.ensureVisible(find.byKey(const Key('registrar-81')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('registrar-81')));
    await t.pumpAndSettle();
    expect(falsa.rutas, contains('GET lims/resultados/81/'));
    await t.tap(find.byWidgetPredicate((w) => w is BackButton || w is CloseButton).first);
    await t.pumpAndSettle();
    // «Medir y pesar todas primero» de la solicitud.
    await t.scrollUntilVisible(find.byKey(const Key('medir-todas-solicitud')), -300, scrollable: lista);
    await t.ensureVisible(find.byKey(const Key('medir-todas-solicitud')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('medir-todas-solicitud')));
    await t.pumpAndSettle();
    expect(falsa.rutas, contains('GET lims/solicitudes/50/medidas/'));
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
    expect(find.text('Compresión de probetas', skipOffstage: false), findsNWidgets(2)); // una por fila: 2 en la cotización
    await t.scrollUntilVisible(find.text('Granulometría'), 300, scrollable: lista);
    expect(find.text('Granulometría'), findsOneWidget);
    await t.scrollUntilVisible(find.byKey(const Key('campo-plazo')), -300, scrollable: lista);

    // Sin entrega programada no se guarda.
    await t.tap(find.byKey(const Key('guardar-solicitud')));
    await t.pumpAndSettle();
    expect(find.text('Indica la entrega programada (o el plazo en días).'), findsOneWidget);
    expect(falsa.asignaciones, isEmpty);

    // Plazo en días → entrega programada; los ensayos la toman como fecha.
    // Escribir «1» y luego «10»: las filas pasan a la entrega de 10 días (no se quedan con la del primer dígito).
    await t.enterText(find.byKey(const Key('campo-plazo')), '1');
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('campo-plazo')), '10');
    await t.pumpAndSettle();

    // Cada ensayo trae una fila por unidad cotizada, llena en orden: Compresión 2 filas, Granulometría 1.
    // Sin cabecera por ensayo: exactamente 2 filas, cada una con su servicio, norma y «k de 2».
    expect(find.textContaining('en la cotización', skipOffstage: false), findsNothing);
    expect(find.byKey(const Key('servicio-linea-0-0'), skipOffstage: false), findsOneWidget);
    expect(find.byKey(const Key('servicio-linea-0-1'), skipOffstage: false), findsOneWidget);
    expect(find.byKey(const Key('servicio-linea-0-2'), skipOffstage: false), findsNothing);
    expect(find.textContaining('· 2 de 2', skipOffstage: false), findsOneWidget);
    expect(find.byKey(const Key('tecnico-fila-0'), skipOffstage: false), findsNothing);
    // Bajo la muestra de cada fila se ve su tipo y descripción, como en la recepción.
    expect(t.widget<Text>(find.byKey(const Key('detalle-muestra-0-0'), skipOffstage: false)).data, 'Probeta — P1');
    expect(find.byKey(const Key('mas-fila-0')), findsNothing);
    // «Técnico para todos» se aplica al instante y se ve en cada fila (sin pulsar «Aplicar a todos»).
    await t.tap(find.byKey(const Key('tecnico-todos')));
    await t.pumpAndSettle();
    await t.tap(find.text('Luis Técnico').last);
    await t.pumpAndSettle();
    for (final k in ['tecnico-0-0', 'tecnico-0-1']) {
      expect(find.descendant(of: find.byKey(Key(k), skipOffstage: false), matching: find.text('Luis Técnico')), findsOneWidget);
    }
    // La probeta 2 con otro técnico: se cambia solo esa fila.
    expect(find.byKey(const Key('quitar-linea-0-0')), findsNothing);
    await t.ensureVisible(find.byKey(const Key('tecnico-0-1')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('tecnico-0-1')));
    await t.pumpAndSettle();
    await t.tap(find.text('Rosa Jefe').last);
    await t.pumpAndSettle();
    expect(find.descendant(of: find.byKey(const Key('tecnico-0-1')), matching: find.text('Rosa Jefe')), findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('tecnico-0-0')), matching: find.text('Luis Técnico')), findsOneWidget);
    // Granulometría: su fila llega con la muestra de su tipo (suelo), no con la primera de la recepción.
    await t.scrollUntilVisible(find.byKey(const Key('muestra-1-0')), 200, scrollable: lista);
    await t.ensureVisible(find.byKey(const Key('muestra-1-0')));
    await t.pumpAndSettle();
    expect(find.descendant(of: find.byKey(const Key('muestra-1-0')), matching: find.text('V-M-2026-SU-0001')), findsOneWidget);
    // La fila única de granulometría también tomó el técnico de «para todos».
    expect(find.textContaining('1 de 1'), findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('tecnico-1-0')), matching: find.text('Luis Técnico')), findsOneWidget);
    await t.tap(find.byKey(const Key('muestra-1-0')));
    await t.pumpAndSettle();
    await t.tap(find.textContaining('V-M-2026-SU-0001').last);
    await t.pumpAndSettle();
    expect(find.text('3 líneas de ensayo por guardar'), findsOneWidget);

    await t.tap(find.byKey(const Key('guardar-solicitud')));
    await t.pumpAndSettle();
    final cuerpo = falsa.asignaciones.single;
    final lineas = (cuerpo['lineas'] as List).cast<Map<String, dynamic>>();
    expect(lineas.map((l) => (l['muestra_id'], l['servicio'], l['tecnico_id'])), [(1, '11', 5), (2, '11', 6), (3, '12', 5)]);
    expect(cuerpo['fecha_entrega'], isNotNull);
    expect(lineas.first['entrega'], cuerpo['fecha_entrega']);
    // Al guardar se ve el resumen de lo asignado (como escritorio) y «Ver» abre la solicitud.
    expect(find.byKey(const Key('resumen-solicitud')), findsOneWidget);
    expect(find.text('SOL-2026-0007'), findsOneWidget);
    expect(find.text('V-M-2026-PC-0002'), findsOneWidget);
    expect(find.text('Probeta — P2'), findsOneWidget);
    expect(find.byKey(const Key('resumen-por-asignar')), findsOneWidget);
    await t.tap(find.byKey(const Key('resumen-ver')));
    await t.pumpAndSettle();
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
    await t.ensureVisible(find.byKey(const Key('anadir-ensayo')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('anadir-ensayo')));
    await t.pumpAndSettle();
    await t.tap(find.text('Contenido de humedad'));
    await t.pumpAndSettle();
    await t.scrollUntilVisible(find.text('Adicional'), 300, scrollable: lista);
    expect(find.text('Adicional'), findsOneWidget);
    // Una sola tarjeta lista: ensayo, muestra, técnico y entrega a la vez (sin bloque aparte).
    expect(find.byKey(const Key('tecnico-2-0')), findsOneWidget);
    expect(find.byKey(const Key('entrega-2-0')), findsOneWidget);
    await t.scrollUntilVisible(find.textContaining('Ensayo adicional agregado: Contenido de humedad'), 200, scrollable: lista);
    expect(find.textContaining('Ensayo adicional agregado: Contenido de humedad'), findsOneWidget);
    await t.tap(find.byKey(const Key('guardar-solicitud')));
    await t.pumpAndSettle();
    final cuerpo = falsa.asignaciones.single;
    expect((cuerpo['incidencias'] as List).single['detalle'], contains('Contenido de humedad'));
    expect(cuerpo['lineas'], isEmpty); // el adicional sin muestras ni técnico no se manda
  });
}
