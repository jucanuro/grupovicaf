import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/api/sesion.dart';
import 'package:vicaf/main.dart';
import 'package:vicaf/modelos/registro.dart';

import 'api_falsa.dart';
import 'datos.dart';

/// Entrega B (HU-APP-33 a 38): registro de la probeta, como `/proyectos/resultados/<id>/` en escritorio.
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
    await t.tap(find.byKey(const Key('abrir-programa')));
    await t.pumpAndSettle();
    await t.tap(find.text('Constructora Cumbe SAC'));
    await t.pumpAndSettle();
    final hoja = find.descendant(of: find.byKey(const Key('hoja-cliente')), matching: find.byType(Scrollable)).first;
    await t.scrollUntilVisible(find.text('V-M-2026-PC-0001'), 300, scrollable: hoja);
    await t.pumpAndSettle();
    await t.tap(find.text('V-M-2026-PC-0001'));
    await t.pumpAndSettle();
    return falsa;
  }

  Finder lista() => find.descendant(of: find.byKey(const Key('lista-registro-probeta')), matching: find.byType(Scrollable)).first;

  test('el modelo lee el registro: fotos en el orden de toma, faltantes y verificación del diámetro', () {
    final r = RegistroProbeta(registroProbeta());
    expect(r.fotos.map((f) => f.tipo), ['antes', 'antes_pizarra', 'durante', 'carga', 'despues', 'despues_pizarra']);
    expect(r.faltan, contains('el tipo de fractura'));
    expect(r.verificacionDiametro!['cumple'], isTrue);
    expect(r.devuelta, isFalse);
    expect(RegistroProbeta(registroProbeta(marcas: {'masa_g': 'No coincide'})).devuelta, isTrue);
  });

  testWidgets('abre el registro en el orden del laboratorio y guarda solo al salir de un campo', (t) async {
    final falsa = await abrir(t);
    expect(falsa.rutas, contains('GET lims/resultados/81/'));
    expect(find.text('1 · Cliente'), findsOneWidget);
    expect(find.text('Sin sesión abierta'), findsOneWidget);
    expect(find.text('CLI-0099'), findsOneWidget);
    expect(find.text('3914.00'), findsOneWidget);
    // Escribe L1 y pasa al siguiente: se manda el formulario completo con los nombres de escritorio.
    await t.scrollUntilVisible(find.byKey(const Key('campo-l1')), 300, scrollable: lista());
    await t.ensureVisible(find.byKey(const Key('campo-l1')));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const Key('campo-l1')), '205.32');
    await t.tap(find.byKey(const Key('campo-l2')));
    await t.pump(const Duration(milliseconds: 500));
    await t.pumpAndSettle();
    final f = falsa.formulariosRegistro.last;
    expect(f['accion'], 'autoguardar');
    expect(f['l1'], '205.32');
    expect(f['masa_g'], '3914.00');
    expect(f['muestra-fc_diseno'], '210.00');
    expect(f['fecha_ensayo'], '2026-12-09');
    expect(f['carga_unidad'], 'kN');
    expect(find.text('Guardado a las 09:15'), findsOneWidget);
  });

  testWidgets('fractura, verificaciones y defectos van como en escritorio; terminar sin sesión no se puede', (t) async {
    final falsa = await abrir(t);
    await t.scrollUntilVisible(find.byKey(const Key('fractura-3')), 300, scrollable: lista());
    await t.ensureVisible(find.byKey(const Key('fractura-3')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('fractura-3')));
    await t.pump(const Duration(milliseconds: 500));
    await t.pumpAndSettle();
    expect(falsa.formulariosRegistro.last['tipo_fractura'], '3');
    await t.scrollUntilVisible(find.byKey(const Key('defecto-e')), -300, scrollable: lista());
    await t.ensureVisible(find.byKey(const Key('defecto-e')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('defecto-e')));
    await t.pump(const Duration(milliseconds: 500));
    await t.pumpAndSettle();
    expect(falsa.formulariosRegistro.last['_cuerpo'], contains('tipos_defecto=e'));

    await t.tap(find.byKey(const Key('terminar-registro')));
    await t.pumpAndSettle();
    await t.tap(find.text('Terminar').last);
    await t.pumpAndSettle();
    expect(falsa.formulariosRegistro.last['accion'], 'terminar');
    expect(find.textContaining('Abre primero tu sesión'), findsOneWidget);
  });

  testWidgets('abre la sesión de ensayo con equipos y comprobación y luego termina', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.byKey(const Key('abrir-sesion')));
    await t.pumpAndSettle();
    expect(find.text('Abrir sesión de ensayo'), findsOneWidget);
    await t.enterText(find.byKey(const Key('sesion-t')), '22,5');
    await t.enterText(find.byKey(const Key('sesion-hr')), '51');
    await t.enterText(find.byKey(const Key('sesion-usos')), '59-60');
    await t.tap(find.descendant(of: find.byKey(const Key('sesion-comp_prensa_fugas')), matching: find.text('No')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('confirmar-abrir-sesion')));
    await t.pumpAndSettle();
    final s = falsa.formulariosSesion.single;
    expect(s['temperatura_inicial'], '22.5');
    expect(s['prensa'], '1');
    expect(s['comp_prensa_fugas'], '0');
    expect(s['fecha'], '2026-12-10');
    expect(find.text('Sesión abierta'), findsOneWidget);

    await t.tap(find.byKey(const Key('terminar-registro')));
    await t.pumpAndSettle();
    await t.tap(find.text('Terminar').last);
    await t.pumpAndSettle();
    expect(find.byKey(const Key('hoja-cliente')), findsOneWidget); // terminó y volvió a la hoja
  });
}
