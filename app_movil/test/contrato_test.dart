/// Contrato contra un LIMS real (local). Se salta si no se da API_URL:
///
///   API_URL=http://127.0.0.1:8100/api/v1 API_USUARIO=appdemo API_CLAVE=… flutter test test/contrato_test.dart
///
/// Con `python manage.py seed_correo_demo --usuario <usuario>` hay correos de ejemplo.
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:vicaf/api/cliente.dart';
import 'package:vicaf/api/correo_api.dart';
import 'package:vicaf/api/lims_api.dart';
import 'package:vicaf/api/sesion.dart';

void main() {
  final url = Platform.environment['API_URL'];
  final saltar = url == null ? 'Sin API_URL: contrato contra el servidor real omitido.' : null;

  test('login, bandeja, hilo, responder, borrador, buscar y contactos', () async {
    final api = ApiCliente(base: url!, almacen: AlmacenMemoria());
    final sesion = Sesion(api);
    await sesion.entrar(Platform.environment['API_USUARIO']!, Platform.environment['API_CLAVE']!);
    expect(sesion.estado, EstadoSesion.dentro);
    final correo = CorreoApi(api);

    final cuentas = await correo.cuentas();
    expect(cuentas, isNotEmpty);
    final cuenta = cuentas.firstWhere((c) => c.puedeGestionar);
    final p = await correo.hilos(cuenta.slug, cuenta.entrada!.id);
    expect(p.resultados.length, lessThanOrEqualTo(20));
    expect(p.desde, p.total == 0 ? 0 : 1);
    if (p.hayMas) {
      final p2 = await correo.hilos(cuenta.slug, cuenta.entrada!.id, pagina: 2);
      expect(p2.pagina, 2);
    }
    expect(p.resultados, isNotEmpty, reason: 'Corre seed_correo_demo para tener correos.');

    final h = await correo.hilo(p.resultados.first.id, carpeta: cuenta.entrada!.id);
    expect(h.mensajes, isNotEmpty);
    expect(h.mensajes.every((m) => !m.cuerpoHtml.contains('<script')), isTrue);
    for (final m in h.mensajes) {
      for (final a in m.adjuntos) {
        expect(await correo.enlaceAdjunto(a.id), startsWith('http'));
      }
    }
    await correo.marcarLeido(h.id, false);
    await correo.marcarLeido(h.id, true);
    final r = await correo.responder(
      h.id,
      modo: 'responder',
      texto: 'Prueba de contrato de la app.',
      clave: 'contrato-${DateTime.now().microsecondsSinceEpoch}',
    );
    expect(r['estado_envio'], 'en_cola');

    final b = await correo.crearBorrador(cuenta.slug);
    final b2 = await correo.guardarBorrador(b.id, para: ['obra@cliente.example'], asunto: 'Prueba', texto: 'Hola');
    expect(b2.para.single.correo, 'obra@cliente.example');
    final b3 = await correo.subirAdjunto(b.id, 'nota.txt', 'hola'.codeUnits);
    expect(b3.adjuntos.single.nombre, 'nota.txt');
    final b4 = await correo.quitarAdjunto(b.id, b3.adjuntos.single.id);
    expect(b4.adjuntos, isEmpty);
    await correo.descartarBorrador(b.id);

    final busqueda = await correo.buscar(h.asunto.split(' ').first);
    expect(busqueda.total, greaterThanOrEqualTo(0));
    await correo.contactos('ob');
    await correo.registrarDispositivo('token-de-prueba-contrato');
    await correo.olvidarDispositivo('token-de-prueba-contrato');

    await sesion.salir();
    expect(sesion.estado, EstadoSesion.fuera);
  }, skip: saltar);

  test('dashboard del LIMS: periodos y forma de la respuesta', () async {
    final api = ApiCliente(base: url!, almacen: AlmacenMemoria());
    final sesion = Sesion(api);
    await sesion.entrar(Platform.environment['API_USUARIO']!, Platform.environment['API_CLAVE']!);
    final lims = LimsApi(api);
    final d = await lims.dashboard();
    expect(d.periodo, '6m');
    expect(d.porMes.length, 6);
    expect(d.ensayosSemana.length, 12);
    expect(d.opciones.map((o) => o.clave), containsAll(['mes', '6m', '12m', 'rango']));
    final r = await lims.dashboard(periodo: 'rango', desde: DateTime(2026, 10, 31), hasta: DateTime(2026, 10, 1));
    expect((r.desde, r.hasta), (DateTime(2026, 10, 1), DateTime(2026, 10, 31)));
    await sesion.salir();
  }, skip: saltar);

  test('muestras: lista, detalle, catálogos, proyectos y enlaces', () async {
    final api = ApiCliente(base: url!, almacen: AlmacenMemoria());
    final sesion = Sesion(api);
    await sesion.entrar(Platform.environment['API_USUARIO']!, Platform.environment['API_CLAVE']!);
    final lims = LimsApi(api);
    final p = await lims.recepciones();
    expect(p.total, greaterThan(0));
    expect(p.filas.length, lessThanOrEqualTo(20));
    final r = await lims.recepcion(p.filas.first.id);
    expect(r.muestras, isNotEmpty);
    expect(r.muestras.first.codigo, startsWith('V-M-'));
    final cat = await lims.catalogos();
    expect(cat.tipos, isNotEmpty);
    expect(cat.unidades, isNotEmpty);
    expect(await lims.proyectos(), isA<List>());
    expect(await lims.enlacePdf(r.fila.id), contains('/proyectos/recepcion/pdf/'));
    await sesion.salir();
  }, skip: saltar);

  test('panel de proyectos: lista, detalle con su cotización y recepciones del proyecto', () async {
    final api = ApiCliente(base: url!, almacen: AlmacenMemoria());
    final sesion = Sesion(api);
    await sesion.entrar(Platform.environment['API_USUARIO']!, Platform.environment['API_CLAVE']!);
    final lims = LimsApi(api);
    final p = await lims.panel(periodo: 'todas');
    expect(p.total, greaterThan(0));
    expect(p.pestanas.map((t) => t.clave), containsAll(['todos', 'muestras', 'ensayo', 'informes', 'completos']));
    final con = p.filas.firstWhere((f) => !f.avance.sinCotizacion);
    expect(con.cotizacion, isNotNull);
    final d = await lims.proyectoPanel(con.id);
    expect(d.cotizacion!.numero, con.cotizacion!.numero);
    expect(d.avance.etapas.map((e) => e.clave), ['por_ingresar', 'recibida', 'en_ensayo', 'informe']);
    final r = await lims.recepciones(proyectoId: con.id);
    for (final f in r.filas) {
      expect(f.cotizacion, con.cotizacion!.numero);
    }
    await sesion.salir();
  }, skip: saltar);
}
