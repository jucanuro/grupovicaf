import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/api/sesion.dart';
import 'package:vicaf/main.dart';
import 'package:vicaf/modelos/programa.dart';

import 'api_falsa.dart';
import 'datos.dart';

/// Entrega A (HU-APP-30 a 32): programa del día, hoja del cliente, «Medir y pesar todas» y Mis ensayos.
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

  test('los modelos leen programa, hoja, medidas y Mis ensayos', () {
    final p = ProgramaDia.json(programaDia());
    expect(p.grupos.single.edades, [7, 28]);
    expect(p.sinFecha.single.muestra, 'V-M-2026-PC-0009');
    final h = HojaCliente.json(hojaCliente());
    expect(h.lineas.first.atrasada, isTrue);
    expect(h.lineas.first.fcDiseno, '210');
    final m = Medidas.json(medidasHoja());
    expect(m.filas.last.valores['masa_g'], '3914.00');
    expect(m.filas.first.valores['d1'], '');
    final e = MisEnsayos.json(misEnsayos());
    expect(e.nEnCurso, 1);
    expect(e.filas.last.estadoTexto, 'En curso · Continuar');
  });

  testWidgets('programa del día por cliente, con atrasadas y sin fecha, como escritorio', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.byKey(const Key('abrir-programa')));
    await t.pumpAndSettle();
    expect(falsa.rutas, contains('GET lims/programa/'));
    expect(find.text('Constructora Cumbe SAC'), findsOneWidget);
    expect(find.text('7 días'), findsOneWidget);
    expect(find.text('28 días'), findsOneWidget);
    expect(find.text('1 atrasada'), findsOneWidget);
    expect(find.text('2 medidas · 1 rota'), findsOneWidget);
    expect(find.textContaining('· hoy'), findsOneWidget);
    expect(find.textContaining('sin fecha de ensayo'), findsOneWidget);
    // Otro día: navega por fecha y sin probetas muestra el aviso de escritorio.
    await t.tap(find.byKey(const Key('dia-siguiente')));
    await t.pumpAndSettle();
    expect(falsa.pedidos.last.url.queryParameters['fecha'], '2026-12-11');
    expect(find.text('No hay probetas programadas para este día.'), findsOneWidget);
    expect(find.byKey(const Key('ir-hoy')), findsOneWidget);
  });

  testWidgets('la hoja del cliente lista las probetas con sus datos y abre «Medir y pesar todas»', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.byKey(const Key('abrir-programa')));
    await t.pumpAndSettle();
    await t.tap(find.text('Constructora Cumbe SAC'));
    await t.pumpAndSettle();
    expect(falsa.rutas, contains('GET lims/programa/2026-12-10/clientes/7/'));
    expect(find.text('V-M-2026-PC-0001'), findsOneWidget);
    expect(find.textContaining('Atrasada · 09/12'), findsOneWidget);
    expect(find.text('Por medir'), findsOneWidget);
    expect(find.textContaining('210 kg/cm²', findRichText: true), findsWidgets);
    expect(find.textContaining('(1 de 3 rotas)'), findsOneWidget);

    await t.tap(find.byKey(const Key('medir-todas')));
    await t.pumpAndSettle();
    expect(find.text('Programa del 10/12/2026'), findsOneWidget);
    // La probeta ya medida trae sus valores; la otra, vacía.
    expect(find.text('3914.00'), findsOneWidget);
    // Al salir de un campo se guarda solo.
    await t.enterText(find.byKey(const Key('masa_g-81')), '3901');
    await t.tap(find.byKey(const Key('d1-81')));
    await t.pumpAndSettle();
    final auto = falsa.medidasEnviadas.last;
    expect(auto['autoguardar'], isTrue);
    expect(((auto['valores'] as Map)['81'] as Map)['masa_g'], '3901');
    expect(find.text('Guardado a las 10:32'), findsOneWidget);

    // «Guardar medidas» con un valor fuera de rango muestra el error y no sale.
    await t.enterText(find.byKey(const Key('masa_g-81')), '10');
    await t.tap(find.byKey(const Key('guardar-medidas')));
    await t.pumpAndSettle();
    expect(find.textContaining('debe estar entre 100 y 50000'), findsOneWidget);
    await t.enterText(find.byKey(const Key('masa_g-81')), '3901');
    await t.tap(find.byKey(const Key('guardar-medidas')));
    await t.pumpAndSettle();
    expect(falsa.medidasEnviadas.last['autoguardar'], isFalse);
    expect(find.byKey(const Key('hoja-cliente')), findsOneWidget); // volvió a la hoja
  });

  testWidgets('Mis ensayos: pendientes por fecha de entrega y terminados', (t) async {
    final falsa = await abrir(t);
    await t.tap(find.byKey(const Key('abrir-mis-ensayos')));
    await t.pumpAndSettle();
    expect(falsa.rutas, contains('GET lims/mis-ensayos/'));
    expect(find.text('1 en curso · faltan 2'), findsOneWidget);
    expect(find.textContaining('Atrasado · mié 09/12/2026'), findsOneWidget);
    expect(find.textContaining('Hoy · jue 10/12/2026'), findsOneWidget);
    expect(find.text('En curso · Continuar'), findsOneWidget);
    expect(find.text('2/6 fotos'), findsOneWidget);
    expect(find.text('Sin sesión abierta'), findsOneWidget);
    await t.tap(find.byKey(const Key('vista-terminados')));
    await t.pumpAndSettle();
    expect(falsa.pedidos.last.url.queryParameters['vista'], 'terminados');
    expect(find.text('V-M-2026-PC-0003'), findsOneWidget);
    expect(find.text('Terminado'), findsOneWidget);
  });

  testWidgets('la app está en español: el selector de fecha dice «Cancelar» y los meses en español', (t) async {
    await abrir(t);
    await t.tap(find.byKey(const Key('abrir-programa')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const Key('elegir-fecha')));
    await t.pumpAndSettle();
    expect(find.text('Cancelar'), findsOneWidget);
    expect(find.textContaining('diciembre'), findsWidgets);
    expect(find.text('Cancel'), findsNothing);
  });
}
