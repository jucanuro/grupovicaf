import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:vicaf/api/cliente.dart';

import 'datos.dart';

/// Servidor falso con las rutas que usa la app; guarda lo que se le pidió.
class ApiFalsa {
  final pedidos = <http.Request>[];
  int totalBandeja = 45;
  late final actividadesHoy = <Map<String, dynamic>>[
    actividad(40, 'Visita a obra Baños del Inca', DateTime.now().copyWith(hour: 9, minute: 30)),
  ];

  static Map<String, dynamic> actividad(int id, String titulo, DateTime inicio) => {
    'id': id,
    'titulo': titulo,
    'descripcion': 'Revisar el avance del vaciado.',
    'clase': 'VISITA',
    'clase_visible': 'Visita',
    'estado': 'PROGRAMADA',
    'estado_visible': 'Programada',
    'prioridad': 'ALTA',
    'prioridad_visible': 'Alta',
    'calendario': {'id': 1, 'nombre': 'Laboratorio', 'color': '#2563eb', 'tipo': 'EQUIPO'},
    'inicio': inicio.toUtc().toIso8601String(),
    'fin': inicio.add(const Duration(hours: 1)).toUtc().toIso8601String(),
    'todo_el_dia': false,
    'ubicacion': 'Baños del Inca',
    'enlace': '',
    'automatica': false,
    'participantes': [
      {'trabajador_id': 7, 'nombre': 'Frank Vigo', 'rol': 'RESPONSABLE', 'confirmado': false},
    ],
    'recordatorios': [30],
    'puede_editar': true,
  };
  bool temporal = false;
  bool dashboardFalla = false;
  int totalRecepciones = 25;
  final recepcionesCreadas = <Map<String, dynamic>>[];

  List<Map<String, dynamic>> _filasRecepcion(int pagina) {
    final hoy = DateTime.now();
    final todas = [
      for (final r in recepcionesCreadas) {...r, 'muestras': (r['muestras'] as List).length},
      for (var i = 1; i <= totalRecepciones; i++)
        filaRecepcion(
          i,
          fecha: hoy.subtract(Duration(days: i - 1)),
          estado: i == 2 ? 'proceso' : 'sin_solicitud',
        ),
    ];
    return todas.skip((pagina - 1) * 20).take(20).toList();
  }

  http.Response _json(Object? cuerpo, [int status = 200]) => http.Response(
    cuerpo == null ? '' : jsonEncode(cuerpo),
    status,
    headers: {'content-type': 'application/json; charset=utf-8'},
  );

  int previstas = 4;

  /// Cuerpos enviados a «Asignar ensayos».
  final asignaciones = <Map<String, dynamic>>[];
  final medidasEnviadas = <Map<String, dynamic>>[];
  final formulariosRegistro = <Map<String, String>>[];
  final formulariosSesion = <Map<String, String>>[];
  final fotosSubidas = <String>[];
  bool sesionAbierta = false;
  bool solicitudIniciada = false;

  /// Si no es null, crear una recepción responde 409 (se pasa de lo previsto) hasta que llegue `motivo_exceso`.
  String? excede;

  late final cliente = MockClient((r) async {
    pedidos.add(r);
    final ruta = r.url.path.replaceFirst('/api/v1/', '');
    final pr = RegExp(r'^lims/panel/proyectos/(\d+)/$').firstMatch(ruta);
    if (pr != null) {
      final id = int.parse(pr[1]!);
      if (r.method == 'PATCH') previstas = (jsonDecode(r.body) as Map<String, dynamic>)['muestras_previstas'] as int;
      return _json({
        'muestras_previstas': previstas,
        ...(id == 32
            ? proyectoPanel(
                32,
                cliente: 'Inmobiliaria Cajamarca SA',
                pestana: 'informes',
                accion: 'informe',
                textoAccion: 'Revisar y emitir informe',
              )
            : proyectoPanel(id)),
        'descripcion': 'Proyecto generado automáticamente desde cotización.',
        'puede_registrar_muestras': true,
        'puede_ver_muestras': true,
        'puede_autorizar_muestras': true,
        'puede_ver_ensayos': true,
        'puede_asignar_ensayos': true,
      });
    }
    final ens = RegExp(r'^lims/panel/proyectos/(\d+)/(solicitudes|asignacion)/$').firstMatch(ruta);
    if (ens != null) {
      switch ((r.method, ens[2])) {
        case ('GET', 'solicitudes'):
          return _json(solicitudesProyecto(iniciada: solicitudIniciada));
        case ('GET', 'asignacion'):
          return _json(asignacionProyecto());
        case ('POST', 'asignacion'):
          asignaciones.add(jsonDecode(r.body) as Map<String, dynamic>);
          return _json({...solicitudDetalle(), 'resumen': resumenGuardado()});
      }
    }
    final prog = RegExp(r'^lims/programa/(\d{4}-\d{2}-\d{2})/clientes/(\d+)/(medidas/)?$').firstMatch(ruta);
    if (prog != null) {
      if (prog[3] == null) return _json(hojaCliente());
      if (r.method == 'GET') return _json(medidasHoja());
      final d = jsonDecode(r.body) as Map<String, dynamic>;
      medidasEnviadas.add(d);
      if (d['autoguardar'] == true) {
        return _json({'ok': true, 'hora': '10:32', 'guardadas': 0, 'omitidos': <String>[], 'errores': <String>[]});
      }
      final masa = ((d['valores'] as Map)['81'] as Map?)?['masa_g'] as String? ?? '';
      if (masa == '10') {
        return _json({
          'ok': false,
          'hora': '10:33',
          'guardadas': 0,
          'omitidos': <String>[],
          'errores': ['V-M-2026-PC-0001: Masa (g) debe estar entre 100 y 50000.'],
          'detail': 'V-M-2026-PC-0001: Masa (g) debe estar entre 100 y 50000.',
        }, 400);
      }
      return _json({'ok': true, 'hora': '10:33', 'guardadas': 2, 'omitidos': <String>[], 'errores': <String>[]});
    }
    final reg = RegExp(r'^lims/resultados/(\d+)/(fotos/([a-z_]+)/)?$').firstMatch(ruta);
    if (reg != null) {
      if (r.method == 'GET') return _json(registroProbeta(sesion: sesionAbierta));
      if (reg[2] != null) {
        fotosSubidas.add(reg[3]!);
        return _json({'ok': true, 'faltan': <String>[], 'registro': registroProbeta(sesion: sesionAbierta)});
      }
      final campos = Uri.splitQueryString(r.body);
      formulariosRegistro.add({'_cuerpo': r.body, ...campos});
      final accion = campos['accion'];
      if (accion == 'autoguardar') {
        return _json({'ok': true, 'hora': '09:15', 'omitidos': <String>[], 'registro': registroProbeta(sesion: sesionAbierta)});
      }
      if (accion == 'terminar' && !sesionAbierta) {
        return _json({
          'detail': 'Abre primero tu sesión de ensayo (condiciones ambientales y equipos).',
          'errores': ['Abre primero tu sesión de ensayo (condiciones ambientales y equipos).'],
        }, 400);
      }
      return _json({
        'ok': true,
        'mensaje': accion == 'terminar' ? 'V-M-2026-PC-0001 terminada (1 de 3 de la solicitud).' : '',
        'terminado': accion == 'terminar',
        'registro': registroProbeta(sesion: sesionAbierta, terminado: accion == 'terminar'),
      });
    }
    switch ((r.method, ruta)) {
      case ('GET', 'lims/sesion/'):
        return _json(formularioSesion());
      case ('POST', 'lims/sesion/abrir/'):
        formulariosSesion.add(Uri.splitQueryString(r.body));
        sesionAbierta = true;
        return _json({'ok': true, 'resumen': 'Sesión abierta', 'datos': {}});
    }
    final solRes = RegExp(r'^lims/solicitudes/(\d+)/(resultados/|medidas/)$').firstMatch(ruta);
    if (solRes != null) {
      if (solRes[2] == 'resultados/') return _json(resultadosSolicitud());
      if (r.method == 'GET') return _json(medidasHoja());
      medidasEnviadas.add(jsonDecode(r.body) as Map<String, dynamic>);
      return _json({'ok': true, 'hora': '10:32', 'guardadas': 0, 'omitidos': <String>[], 'errores': <String>[]});
    }
    final sol = RegExp(r'^lims/solicitudes/(\d+)/(iniciar/|pdf/)?$').firstMatch(ruta);
    if (sol != null) {
      switch ((r.method, sol[2])) {
        case ('GET', null):
          return _json(solicitudDetalle(iniciada: solicitudIniciada));
        case ('POST', 'iniciar/'):
          solicitudIniciada = true;
          return _json(solicitudDetalle(iniciada: true));
        case ('POST', 'pdf/'):
          return _json({'url': 'https://laboratorio.example/proyectos/ensayo/pdf/T/', 'expira_en': 300});
      }
    }
    final rec = RegExp(r'^lims/recepciones/(\d+)/(muestras/|pdf/|whatsapp/)?$').firstMatch(ruta);
    if (rec != null) {
      final id = int.parse(rec[1]!);
      switch ((r.method, rec[2])) {
        case ('GET', null):
          return _json(recepcion(id, estado: id == 2 ? 'proceso' : 'sin_solicitud'));
        case ('POST', 'muestras/'):
          final d = jsonDecode(r.body) as Map<String, dynamic>;
          return _json(recepcion(id, muestras: 2 + (d['muestras'] as List).length), 201);
        case ('POST', 'pdf/'):
          return _json({'url': 'https://laboratorio.example/proyectos/recepcion/pdf/T/', 'expira_en': 300});
        case ('POST', 'whatsapp/'):
          return _json({'url': 'https://wa.me/51976123456?text=Hola'});
      }
    }
    switch ((r.method, ruta)) {
      case ('POST', 'auth/login/'):
        final d = jsonDecode(r.body);
        return d['password'] == 'buena'
            ? _json(login(temporal: temporal))
            : _json({'detail': 'Usuario o contraseña incorrectos.'}, 401);
      case ('GET', 'auth/me/'):
        return _json(usuario());
      case ('POST', 'auth/logout/'):
        return _json(null, 204);
      case ('GET', 'correo/cuentas/'):
        return _json(cuentas());
      case ('GET', 'correo/cuentas/informes/carpetas/11/hilos/'):
        return _json(pagina(int.parse(r.url.queryParameters['p'] ?? '1'), total: totalBandeja));
      case ('GET', 'correo/hilos/1/'):
        return _json(hilo());
      case ('POST', 'correo/hilos/1/responder/'):
        return _json({
          'id': 200,
          'hilo_id': 1,
          'estado_envio': 'en_cola',
          'asunto': 'RE: Cotización 1',
          'para': [],
          'cc': [],
        }, 202);
      case ('POST', 'correo/borradores/'):
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        return _json(borrador(respuesta: d['responder_a'] != null), 201);
      case ('GET', 'correo/borradores/90/'):
        return _json(borrador());
      case ('PATCH', 'correo/borradores/90/'):
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        return _json({...borrador(respuesta: true), 'cuerpo_texto': d['texto'] ?? ''});
      case ('POST', 'correo/borradores/90/enviar/'):
        return _json({'id': 90, 'estado_envio': 'en_cola', 'deshacer_segundos': 10}, 202);
      case ('POST', 'correo/mensajes/90/deshacer/'):
        return _json(borrador(respuesta: true));
      case ('POST', 'correo/acciones/'):
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        return _json({'detail': '${(d['hilos'] as List).length} conversación archivada.'});
      case ('POST', 'correo/hilos/1/notas/'):
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        return _json({
          'id': 3,
          'autor': 'Raquel Cueva',
          'texto': d['texto'],
          'creada_en': '2026-12-05T10:00:00Z',
          'puede_borrar': true,
        }, 201);
      case ('POST', 'correo/hilos/1/seguimiento/'):
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        return _json({
          'asignacion': {
            'asignado_a': null,
            'estado': d['estado'] ?? 'pendiente',
            'estado_nombre': '',
            'prioridad': d['prioridad'] ?? 'normal',
            'vence_en': null,
            'recordatorio_en': null,
            'vencido': false,
            'abierta': true,
          },
        });
      case ('GET', 'correo/vencimientos/'):
        return _json(vencimientos());
      case ('GET', 'correo/etiquetas/'):
        return _json([
          {'id': 1, 'nombre': 'Rotura de probetas', 'color': '#0E7490'},
        ]);
      case ('GET', 'correo/firmas/'):
        return _json([]);
      case ('GET', 'lims/dashboard/'):
        if (dashboardFalla) return _json({'detail': 'Sin conexión con el servidor.'}, 503);
        final periodo = r.url.queryParameters['periodo'] ?? '6m';
        return _json(dashboard(periodo: periodo, conCotizaciones: periodo != 'mes'));
      case ('GET', 'lims/panel/proyectos/'):
        final q = r.url.queryParameters;
        final todos = [
          proyectoPanel(31),
          proyectoPanel(
            32,
            cliente: 'Inmobiliaria Cajamarca SA',
            pestana: 'informes',
            accion: 'informe',
            textoAccion: 'Revisar y emitir informe',
          ),
          proyectoPanel(33, cliente: 'Huérfano SAC', conCotizacion: false),
        ].where((p) => (q['q'] ?? '').isEmpty || (p['cliente'] as String).toLowerCase().contains(q['q']!.toLowerCase())).toList();
        final tab = q['tab'] ?? 'todos';
        final vistos = tab == 'todos' ? todos : todos.where((p) => p['pestana'] == tab).toList();
        return _json({
          'pagina': 1,
          'paginas': 1,
          'por_pagina': 20,
          'total': vistos.length,
          'hay_mas': false,
          'periodo': {'clave': q['periodo'] ?? 'hoy', 'desde': null, 'hasta': null, 'opciones': []},
          'pestanas': [
            {'clave': 'todos', 'etiqueta': 'Todos', 'cantidad': todos.length},
            {'clave': 'muestras', 'etiqueta': 'Muestras', 'cantidad': todos.where((p) => p['pestana'] == 'muestras').length},
            {
              'clave': 'informes',
              'etiqueta': 'Por emitir informe',
              'cantidad': todos.where((p) => p['pestana'] == 'informes').length,
            },
          ],
          'resultados': vistos,
        });
      case ('GET', 'lims/recepciones/'):
        final p = int.parse(r.url.queryParameters['pagina'] ?? '1');
        final total = totalRecepciones + recepcionesCreadas.length;
        return _json({
          'pagina': p,
          'paginas': (total / 20).ceil(),
          'por_pagina': 20,
          'total': total,
          'hay_mas': p * 20 < total,
          'puede_crear': true,
          'resultados': _filasRecepcion(p),
        });
      case ('POST', 'lims/recepciones/'):
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        if (excede == 'excede_bloqueado' || (excede == 'excede_autorizable' && d['motivo_exceso'] == null)) {
          return _json({
            'detail': 'La cotización prevé 2 muestras y ya hay 2 registradas: con estas 1 serían 1 más de lo previsto.',
            'codigo': excede,
          }, 409);
        }
        final nueva = recepcion(900, muestras: (d['muestras'] as List).length)
          ..['responsable_cliente'] = d['responsable_cliente'];
        recepcionesCreadas.insert(0, nueva);
        return _json(nueva, 201);
      case ('GET', 'lims/proyectos/'):
        return _json(proyectosRecepcion());
      case ('POST', 'lims/catalogos/muestras/tipos/'):
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        return _json({
          'id': 9,
          'nombre': d['nombre'],
          'sigla': (d['sigla'] as String).toUpperCase(),
          'prefijo': 'V-M-2026-${(d['sigla'] as String).toUpperCase()}-',
          'siguiente': 1,
        }, 201);
      case ('GET', 'lims/programa/'):
        final f = r.url.queryParameters['fecha'];
        return _json(
          f == null || f == '2026-12-10'
              ? programaDia()
              : {...programaDia(fecha: f, hoy: false), 'grupos': [], 'total': 0, 'rotas': 0, 'atrasadas': 0},
        );
      case ('GET', 'lims/mis-ensayos/'):
        return _json(misEnsayos(vista: r.url.queryParameters['vista'] ?? 'pendientes'));
      case ('GET', 'lims/catalogos/servicios/'):
        return _json({
          'resultados': [
            {
              'id': 9,
              'nombre': 'Contenido de humedad',
              'codigo': 'SU-9',
              'norma': 'ASTM D2216',
              'metodo': '',
              'acreditado': true,
            },
          ],
        });
      case ('GET', 'lims/catalogos/muestras/'):
        return _json(catalogosMuestras());
      case ('GET', 'agenda/calendarios/'):
        return _json([
          {'id': 1, 'nombre': 'Laboratorio', 'color': '#2563eb', 'tipo': 'EQUIPO', 'puede_crear': true},
          {'id': 2, 'nombre': 'Mi agenda', 'color': '#0d9488', 'tipo': 'PERSONAL', 'puede_crear': true},
        ]);
      case ('GET', 'agenda/actividades/'):
        return _json(actividadesHoy);
      case ('GET', 'agenda/personas/'):
        return _json([
          {'trabajador_id': 7, 'nombre': 'Frank Vigo', 'rol': '', 'confirmado': false},
          {'trabajador_id': 8, 'nombre': 'Carmen Díaz', 'rol': '', 'confirmado': false},
        ]);
      case ('POST', 'agenda/actividades/'):
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        final nueva = actividad(50, d['titulo'] as String, DateTime.parse(d['inicio'] as String).toLocal());
        actividadesHoy.add(nueva);
        return _json(nueva, 201);
      case ('PATCH', 'agenda/actividades/40/'):
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        actividadesHoy[0] = {
          ...actividadesHoy[0],
          ...d.map((k, v) => MapEntry(k == 'estado' ? 'estado' : k, v)),
          'estado_visible': d['estado'] == 'COMPLETADA' ? 'Completada' : 'Programada',
        };
        return _json(actividadesHoy[0]);
      case ('DELETE', 'agenda/actividades/40/'):
        actividadesHoy.removeAt(0);
        return _json(null, 204);
    }
    if (ruta.startsWith('capacitaciones/')) return _capacitaciones(r, ruta);
    return _json({'detail': 'No encontrado.'}, 404);
  });

  /// Respuestas enviadas a la evaluación de capacitaciones.
  final evaluacionesEnviadas = <Map<String, dynamic>>[];
  final examenesGuardados = <Map<String, dynamic>>[];
  bool capAdmin = false;

  http.Response _capacitaciones(http.Request r, String ruta) {
    switch ((r.method, ruta)) {
      case ('GET', 'capacitaciones/inicio/'):
        return _json(capInicio(admin: capAdmin));
      case ('GET', 'capacitaciones/portal/'):
        return _json(capPortal(respondida: evaluacionesEnviadas.isNotEmpty));
      case ('GET', 'capacitaciones/mis/301/examen/'):
        return _json(capEvaluacion());
      case ('POST', 'capacitaciones/mis/301/examen/'):
        evaluacionesEnviadas.add(jsonDecode(r.body) as Map<String, dynamic>);
        return _json({'detail': 'Evaluación enviada.', 'resultado': capResultado()}, 201);
      case ('GET', 'capacitaciones/dictar/12/examen/'):
        return _json(capEditorExamen());
      case ('POST', 'capacitaciones/dictar/12/examen/'):
        examenesGuardados.add(jsonDecode(r.body) as Map<String, dynamic>);
        return _json({'detail': 'Examen entregado a RR. HH.'});
    }
    return _json({'detail': 'No encontrado.'}, 404);
  }

  ApiCliente api({AlmacenMemoria? almacen}) =>
      ApiCliente(base: 'https://lab.test/api/v1', cliente: cliente, almacen: almacen ?? AlmacenMemoria());

  List<String> get rutas => pedidos.map((r) => '${r.method} ${r.url.path.replaceFirst('/api/v1/', '')}').toList();
}
