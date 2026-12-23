import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/api/sesion.dart';
import 'package:vicaf/main.dart';
import 'package:vicaf/modelos/capacitaciones.dart';

import 'api_falsa.dart';
import 'datos.dart';

/// Capacitaciones en la app (HU-APP-40 a 45): portal, evaluación y examen en línea del capacitador.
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
    await t.tap(find.text('Más'));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('mas-capacitaciones')));
    await t.pumpAndSettle();
    return falsa;
  }

  /// Desplaza la lista (que arma sus filas al vuelo) hasta que aparezca [f].
  Future<void> ver(WidgetTester t, Finder f, [String lista = 'cap-evaluacion', double paso = 200]) async {
    await t.scrollUntilVisible(
      f,
      200,
      scrollable: find.descendant(of: find.byKey(Key(lista)), matching: find.byType(Scrollable)).first,
    );
    await t.pumpAndSettle();
  }

  test('los modelos leen portal, evaluación y editor', () {
    final p = Portal(capPortal());
    expect(p.nPendientes, 1);
    expect(p.pendientes.single.textoEstado, 'Responder hasta el 26 dic 2026');
    expect(p.aCargo.single.programada, isTrue);
    final e = Evaluacion(capEvaluacion());
    expect(e.preguntas, hasLength(10));
    expect(e.preguntas.first.opciones.first.id, 611);
    expect(e.escala.last.valor, '5');
    final ed = EditorExamen(capEditorExamen());
    expect(ed.preguntas.every((x) => x.completa), isTrue);
    expect(ed.preguntas.first.aJson()['correcta'], '1');
  });

  testWidgets('el trabajador responde la evaluación y ve su nota calculada por el servidor', (t) async {
    final falsa = await abrir(t);
    expect(falsa.rutas, containsAll(['GET capacitaciones/inicio/', 'GET capacitaciones/portal/']));
    expect(find.text('Manejo de la prensa de compresión'), findsOneWidget);
    await t.tap(find.byKey(const Key('cap-eval-301')));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('cap-evaluacion')), findsOneWidget);

    for (var i = 0; i < 5; i++) {
      await ver(t, find.byKey(Key('cap-reaccion-$i-4')));
      await t.tap(find.byKey(Key('cap-reaccion-$i-4')));
    }
    for (var i = 1; i <= 9; i++) {
      final k = find.byKey(Key('cap-opcion-${600 + i * 10 + 1}'));
      await ver(t, k);
      await t.tap(k);
      await t.pump();
    }
    await ver(t, find.byKey(const Key('cap-corta-510')));
    await t.enterText(find.byKey(const Key('cap-corta-510')), 'ASTM C39');
    // Sin decir cómo lo aplicará no envía.
    await ver(t, find.byKey(const Key('cap-enviar-evaluacion')));
    await t.tap(find.byKey(const Key('cap-enviar-evaluacion')));
    await t.pumpAndSettle();
    expect(find.text('Cuéntanos cómo lo aplicarás en tu trabajo.'), findsOneWidget);
    expect(falsa.evaluacionesEnviadas, isEmpty);
    ScaffoldMessenger.of(t.element(find.byKey(const Key('cap-evaluacion')))).removeCurrentSnackBar();
    await t.pumpAndSettle();
    await ver(t, find.byKey(const Key('cap-implementacion')));
    await t.enterText(find.byKey(const Key('cap-implementacion')), 'Revisaré la prensa antes de cada rotura.');
    await ver(t, find.byKey(const Key('cap-enviar-evaluacion')));
    await t.tap(find.byKey(const Key('cap-enviar-evaluacion')));
    await t.pumpAndSettle();
    await t.tap(find.text('Enviar').last);
    await t.pumpAndSettle();

    final enviado = falsa.evaluacionesEnviadas.single;
    expect(enviado['version'], 1);
    expect(enviado['reaccion'], [4, 4, 4, 4, 4]);
    expect((enviado['respuestas'] as Map)['501'], '611');
    expect((enviado['respuestas'] as Map)['510'], 'ASTM C39');
    expect(find.text('Eficaz · nota 4,40 de 5 · 9 de 10 aciertos'), findsOneWidget);
  });

  testWidgets('el capacitador entrega el examen en línea a RR. HH.', (t) async {
    final falsa = await abrir(t);
    await t.dragUntilVisible(find.byKey(const Key('cap-vista-a_cargo')), find.byType(ListView).first, const Offset(-150, 0));
    await t.pumpAndSettle();
    await t.ensureVisible(find.byKey(const Key('cap-vista-a_cargo')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('cap-vista-a_cargo')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('cap-cargo-12')));
    await t.pumpAndSettle();
    await t.tap(find.text('Examen en línea'));
    await t.pumpAndSettle();
    expect(find.text('10 de 10 completas'), findsOneWidget);
    await ver(t, find.byKey(const Key('cap-entregar-examen')), 'cap-editor-examen');
    await t.tap(find.byKey(const Key('cap-entregar-examen')));
    await t.pumpAndSettle();
    final g = falsa.examenesGuardados.single;
    expect(g['accion'], 'entregar');
    expect(g['preguntas'], hasLength(10));
    expect(find.byKey(const Key('cap-editor-examen')), findsNothing);
  });
}
