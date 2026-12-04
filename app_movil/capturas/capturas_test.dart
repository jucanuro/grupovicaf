// Capturas de la app real (no es una prueba): flutter test capturas/ --update-goldens
import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/api/sesion.dart';
import 'package:vicaf/main.dart';

const fuentes = '/opt/flutter/bin/cache/artifacts/material_fonts';

Future<void> cargarFuentes() async {
  final roboto = FontLoader('Roboto');
  for (final f in ['Roboto-Regular', 'Roboto-Medium', 'Roboto-Bold', 'Roboto-Italic']) {
    roboto.addFont(Future.value(ByteData.sublistView(File('$fuentes/$f.ttf').readAsBytesSync())));
  }
  await roboto.load();
  final iconos = FontLoader('MaterialIcons')
    ..addFont(Future.value(ByteData.sublistView(File('$fuentes/MaterialIcons-Regular.otf').readAsBytesSync())));
  await iconos.load();
}

final ahora = DateTime.now();
String hace(Duration d) => ahora.subtract(d).toUtc().toIso8601String();

Map<String, dynamic> p(String n, String c) => {'nombre': n, 'correo': c};
final informes = p('Informes VICAF', 'informes@grupovicaf.com');

Map<String, dynamic> fila(int id, String nombre, String correo, String asunto, String extracto, Duration hacia,
        {bool noLeido = false, int mensajes = 1, bool adj = false, Map<String, dynamic>? asig, String estado = 'recibido', bool enviado = false}) =>
    {
      'id': id, 'asunto': asunto, 'de': enviado ? informes : p(nombre, correo),
      'para': [enviado ? p(nombre, correo) : informes], 'extracto': extracto, 'fecha': hace(hacia),
      'mensajes': mensajes, 'no_leido': noLeido, 'adjuntos': adj, 'tipos_adjunto': adj ? ['PDF'] : [],
      'enviado': enviado, 'estado_envio': estado, 'asignacion': asig,
    };

Map<String, dynamic> asig(String n, {bool ok = false}) => {'asignado_a': {'id': 3, 'nombre': n}, 'estado': ok ? 'atendido' : 'pendiente'};

final filas = [
  fila(1, 'Constructora Andina SAC', 'obras@andina.example', 'Cotización ensayo de compresión – 24 probetas',
      'Buenos días, solicitamos cotización para el ensayo de 24 probetas de concreto f\'c 210…', const Duration(minutes: 12),
      noLeido: true, mensajes: 3, adj: true, asig: asig('Raquel Cueva')),
  fila(2, 'Ing. Mario Chávez', 'mchavez@consorciosur.example', 'Resultados de proctor modificado – Obra Baños del Inca',
      '¿Podrían confirmar la fecha de entrega del informe? Necesitamos los resultados para…', const Duration(minutes: 48),
      noLeido: true, adj: false),
  fila(3, 'Municipalidad Provincial de Cajamarca', 'logistica@munícaj.example', 'Orden de servicio N.° 1452-2026',
      'Adjuntamos la orden de servicio firmada para los ensayos de granulometría…', const Duration(hours: 3),
      noLeido: true, adj: true, asig: asig('Frank Vigo')),
  fila(4, 'Minera Los Andes', 'calidad@losandes.example', 'RE: Informe VCF-INF-0389',
      'Recibido, muchas gracias. Lo revisaremos con el área de geotecnia.', const Duration(hours: 5),
      mensajes: 4, asig: asig('Carmen Díaz', ok: true)),
  fila(5, 'Ana Rodríguez', 'ana.rodriguez@gmail.example', 'Consulta: estudio de suelos para vivienda',
      'Hola, quisiera saber cuánto cuesta un estudio de mecánica de suelos para una casa de dos pisos…', const Duration(hours: 20)),
  fila(6, 'Pavimentos del Norte EIRL', 'admin@pavnorte.example', 'Voucher de pago – COT-2026-0611',
      'Les envío el voucher del depósito para dar inicio a los ensayos.', const Duration(days: 1, hours: 2), adj: true),
  fila(7, 'Ing. Lucía Paredes', 'lparedes@ingeo.example', 'Ensayo de corte directo', 'Programamos la entrega de muestras para el lunes a las 9 a. m.',
      const Duration(days: 2), estado: 'fallido', enviado: true),
];

Map<String, dynamic> mensaje(int id, Map<String, dynamic> de, String html, Duration hacia,
        {bool nuevo = false, bool sinVerificar = false, bool bloq = false, List adjuntos = const [], bool enviado = false}) =>
    {
      'id': id, 'de': de, 'para': [enviado ? p('Constructora Andina SAC', 'obras@andina.example') : informes],
      'cc': enviado ? [] : [p('Ing. Pérez', 'jperez@andina.example')], 'asunto': 'Cotización ensayo de compresión – 24 probetas',
      'fecha': hace(hacia), 'nuevo': nuevo, 'enviado': enviado, 'estado_envio': enviado ? 'enviado' : 'recibido',
      'sin_verificar': sinVerificar, 'cuerpo_html': html,
      'cuerpo_texto': html.replaceAll(RegExp('<[^>]+>'), ' '), 'imagenes_remotas_bloqueadas': bloq, 'adjuntos': adjuntos,
    };

final hilo = {
  'id': 1, 'asunto': 'Cotización ensayo de compresión – 24 probetas',
  'cuenta': {'slug': 'informes', 'direccion': 'informes@grupovicaf.com', 'nombre': 'Informes VICAF'},
  'puede_gestionar': true, 'asignacion': asig('Raquel Cueva'),
  'asignables': [{'id': 3, 'nombre': 'Raquel Cueva'}, {'id': 4, 'nombre': 'Frank Vigo'}, {'id': 5, 'nombre': 'Carmen Díaz'}],
  'mensajes': [
    mensaje(10, p('Constructora Andina SAC', 'obras@andina.example'), '<p>Buenos días, solicitamos cotización…</p>', const Duration(days: 1)),
    mensaje(11, informes, '<p>Estimados, con gusto les enviamos la cotización…</p>', const Duration(hours: 20), enviado: true),
    mensaje(12, p('Constructora Andina SAC', 'obras@andina.example'),
        '<p>Buenos días,</p><p>Aceptamos la cotización <b>COT-2026-0642</b>. Les enviamos las <b>24 probetas</b> de concreto '
        'f\'c 210 kg/cm² el jueves por la mañana, con sus fichas de identificación.</p>'
        '<p>¿Podrían confirmar el plazo de entrega del informe?</p><p>Saludos cordiales,<br>Ing. Jorge Pérez<br>Constructora Andina SAC</p>',
        const Duration(minutes: 12), nuevo: true, sinVerificar: true, bloq: true,
        adjuntos: [{'id': 5, 'nombre': 'orden_compra_0642.pdf', 'tipo_mime': 'application/pdf', 'tamano': 245760},
                   {'id': 6, 'nombre': 'fichas_probetas.xlsx', 'tipo_mime': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'tamano': 51200}]),
  ],
};

final cuentas = [
  {'slug': 'informes', 'direccion': 'informes@grupovicaf.com', 'nombre': 'Informes VICAF', 'personal': false, 'rol': 'gestiona',
   'puede_gestionar': true, 'no_leidos': 3, 'carpetas': [
     {'id': 11, 'tipo': 'entrada', 'nombre': 'Bandeja de entrada', 'no_leidos': 3, 'total': 143, 'contador': 3},
     {'id': 12, 'tipo': 'salida', 'nombre': 'Bandeja de salida', 'no_leidos': 0, 'total': 0, 'contador': 0},
     {'id': 13, 'tipo': 'enviados', 'nombre': 'Enviados', 'no_leidos': 0, 'total': 88, 'contador': 0},
     {'id': 14, 'tipo': 'borradores', 'nombre': 'Borradores', 'no_leidos': 0, 'total': 2, 'contador': 2},
     {'id': 15, 'tipo': 'archivados', 'nombre': 'Archivados', 'no_leidos': 0, 'total': 410, 'contador': 0},
     {'id': 16, 'tipo': 'papelera', 'nombre': 'Papelera', 'no_leidos': 0, 'total': 5, 'contador': 0},
   ]},
  {'slug': 'raquel', 'direccion': 'raquel@grupovicaf.com', 'nombre': 'Raquel Cueva', 'personal': true, 'rol': 'administra',
   'puede_gestionar': true, 'no_leidos': 1, 'carpetas': [
     {'id': 21, 'tipo': 'entrada', 'nombre': 'Bandeja de entrada', 'no_leidos': 1, 'total': 30, 'contador': 1},
     {'id': 23, 'tipo': 'enviados', 'nombre': 'Enviados', 'no_leidos': 0, 'total': 12, 'contador': 0},
   ]},
  {'slug': 'laboratorio', 'direccion': 'laboratorio@grupovicaf.com', 'nombre': 'Laboratorio', 'personal': false, 'rol': 'lectura',
   'puede_gestionar': false, 'no_leidos': 0, 'carpetas': [
     {'id': 31, 'tipo': 'entrada', 'nombre': 'Bandeja de entrada', 'no_leidos': 0, 'total': 54, 'contador': 0},
   ]},
];

final usuario = {'id': 3, 'username': 'raquel', 'email': 'raquel@grupovicaf.com', 'nombre_completo': 'Raquel Cueva',
  'titulo_profesional': '', 'foto': null, 'es_superusuario': false, 'debe_cambiar_clave': false, 'trabajador_id': 3, 'rol': null,
  'permisos': ['correo.ver']};

final borrador = {'id': 90, 'cuenta': 'informes', 'de': 'informes@grupovicaf.com', 'para': [], 'cc': [], 'cco': [], 'asunto': '',
  'cuerpo_texto': '', 'firma_html': '<p>Grupo VICAF</p>', 'adjuntos': [], 'total_adjuntos': 0, 'max_adjuntos': 26214400,
  'actualizado': hace(Duration.zero)};

http.Response j(Object c, [int s = 200]) => http.Response(jsonEncode(c), s, headers: {'content-type': 'application/json; charset=utf-8'});

final cliente = MockClient((r) async {
  final ruta = r.url.path.replaceFirst('/api/v1/', '');
  if (ruta == 'auth/me/') return j(usuario);
  if (ruta == 'correo/cuentas/') return j(cuentas);
  if (ruta.endsWith('/hilos/') && ruta.startsWith('correo/cuentas/')) {
    return j({'pagina': 1, 'paginas': 8, 'por_pagina': 20, 'total': 143, 'desde': 1, 'hasta': 20, 'hay_mas': true,
      'resultados': filas});
  }
  if (ruta == 'correo/hilos/1/') return j(hilo);
  if (ruta == 'correo/borradores/') return j(borrador, 201);
  if (ruta == 'correo/contactos/') return j([]);
  return j({'detail': 'x'}, 404);
});

Future<void> abrir(WidgetTester t, Brightness brillo, {bool dentro = true}) async {
  t.view.physicalSize = const Size(1080, 2340);
  t.view.devicePixelRatio = 3;
  t.platformDispatcher.platformBrightnessTestValue = brillo;
  addTearDown(t.view.reset);
  addTearDown(t.platformDispatcher.clearPlatformBrightnessTestValue);
  final almacen = AlmacenMemoria();
  if (dentro) almacen.datos.addAll({'access': 'A', 'refresh': 'R'});
  final api = ApiCliente(base: 'https://lab/api/v1', cliente: cliente, almacen: almacen);
  final sesion = Sesion(api);
  await t.runAsync(sesion.iniciar);
  await t.pumpWidget(AppVicaf(sesion: sesion, correo: CorreoApi(api)));
  await t.runAsync(() => Future.delayed(const Duration(milliseconds: 50)));
  await t.pumpAndSettle();
}

Future<void> foto(WidgetTester t, String nombre) async {
  await t.runAsync(() => Future.delayed(const Duration(milliseconds: 50)));
  await t.pumpAndSettle();
  await expectLater(find.byType(MaterialApp), matchesGoldenFile('salida/$nombre.png'));
}

Future<void> settle(WidgetTester t) async {
  for (var i = 0; i < 3; i++) {
    await t.runAsync(() => Future.delayed(const Duration(milliseconds: 30)));
    await t.pumpAndSettle();
  }
}

void main() {
  setUpAll(cargarFuentes);
  setUp(() => debugDisableShadows = false);
  tearDown(() => debugDisableShadows = true);
  for (final (b, sufijo) in [(Brightness.light, 'claro'), (Brightness.dark, 'oscuro')]) {
    testWidgets('login $sufijo', (t) async {
      await abrir(t, b, dentro: false);
      await foto(t, '1_login_$sufijo');
    });
    testWidgets('bandeja $sufijo', (t) async {
      await abrir(t, b);
      await foto(t, '2_bandeja_$sufijo');
      await t.scrollUntilVisible(find.text('Cargar más'), 300);
      await foto(t, '3_bandeja_pie_$sufijo');
    });
    testWidgets('menu $sufijo', (t) async {
      await abrir(t, b);
      await t.tap(find.byTooltip('Open navigation menu'));
      await foto(t, '4_cuentas_$sufijo');
    });
    testWidgets('hilo $sufijo', (t) async {
      await abrir(t, b);
      await t.tap(find.text('Cotización ensayo de compresión – 24 probetas'));
      await settle(t);
      await foto(t, '5_hilo_$sufijo');
      await t.tap(find.descendant(of: find.byType(AppBar), matching: find.byType(PopupMenuButton<String>)));
      await settle(t);
      await t.tap(find.text('Asignar…'));
      await settle(t);
      await foto(t, '7_asignar_$sufijo');
    });
    testWidgets('responder $sufijo', (t) async {
      await abrir(t, b);
      await t.tap(find.text('Cotización ensayo de compresión – 24 probetas'));
      await settle(t);
      await t.tap(find.text('Responder'));
      await settle(t);
      await t.enterText(find.byType(TextField).last,
          'Estimado Ing. Pérez:\n\nConfirmamos la recepción el jueves. El informe se entrega 24 horas después del ensayo, a los 7 días de vaciado.\n\nSaludos,');
      await t.testTextInput.receiveAction(TextInputAction.done);
      await settle(t);
      await foto(t, '6_responder_$sufijo');
    });
    testWidgets('redactar $sufijo', (t) async {
      await abrir(t, b);
      await t.tap(find.text('Redactar'));
      await settle(t);
      await foto(t, '8_redactar_$sufijo');
    });
  }
}
