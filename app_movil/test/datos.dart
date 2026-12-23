/// Respuestas de ejemplo con la misma forma que la API (docs/api/openapi-v1.yaml).
library;

Map<String, dynamic> usuario({bool temporal = false}) => {
  'id': 7,
  'username': 'raquel',
  'email': 'raquel@grupovicaf.com',
  'nombre_completo': 'Raquel Cueva',
  'titulo_profesional': '',
  'foto': null,
  'es_superusuario': false,
  'debe_cambiar_clave': temporal,
  'trabajador_id': 3,
  'rol': null,
  'permisos': [
    'correo.ver',
    'calendario.ver',
    'calendario.crear',
    'calendario.editar',
    'muestras.ver',
    'muestras.crear',
    'muestras.editar',
    'proyectos.ver',
    'ensayos.ver',
    'ensayos.registrar',
  ],
};

Map<String, dynamic> login({bool temporal = false}) => {
  'access': 'A1',
  'refresh': 'R1',
  'access_expira_en': 900,
  'usuario': usuario(temporal: temporal),
};

List<Map<String, dynamic>> cuentas() => [
  {
    'slug': 'informes',
    'direccion': 'informes@grupovicaf.com',
    'nombre': 'Informes VICAF',
    'personal': false,
    'rol': 'gestiona',
    'puede_gestionar': true,
    'no_leidos': 3,
    'carpetas': [
      {'id': 11, 'tipo': 'entrada', 'nombre': 'Bandeja de entrada', 'no_leidos': 3, 'total': 45, 'contador': 3},
      {'id': 12, 'tipo': 'enviados', 'nombre': 'Enviados', 'no_leidos': 0, 'total': 9, 'contador': 0},
    ],
  },
];

Map<String, dynamic> fila(int id, {bool noLeido = false, Map<String, dynamic>? asignacion}) => {
  'id': id,
  'asunto': 'Cotización $id',
  'de': {'nombre': 'Obra Norte SAC', 'correo': 'obra@cliente.example'},
  'para': [
    {'nombre': 'Informes VICAF', 'correo': 'informes@grupovicaf.com'},
  ],
  'extracto': 'Buenos días, adjunto los planos…',
  'fecha': '2026-12-03T14:05:00Z',
  'mensajes': 2,
  'no_leido': noLeido,
  'adjuntos': true,
  'tipos_adjunto': ['PDF'],
  'enviado': false,
  'estado_envio': 'recibido',
  'asignacion': asignacion,
};

Map<String, dynamic> pagina(int p, {int total = 45, int por = 20}) {
  final desde = (p - 1) * por + 1;
  final hasta = (p * por).clamp(0, total);
  return {
    'pagina': p,
    'paginas': (total / por).ceil(),
    'por_pagina': por,
    'total': total,
    'desde': desde,
    'hasta': hasta,
    'hay_mas': hasta < total,
    'resultados': [for (var i = desde; i <= hasta; i++) fila(i, noLeido: i <= 3)],
  };
}

Map<String, dynamic> hilo() => {
  'id': 1,
  'asunto': 'Cotización 1',
  'cuenta': {'slug': 'informes', 'direccion': 'informes@grupovicaf.com', 'nombre': 'Informes VICAF'},
  'puede_gestionar': true,
  'asignacion': null,
  'asignables': [
    {'id': 7, 'nombre': 'Raquel Cueva'},
  ],
  'mensajes': [
    {
      'id': 100,
      'de': {'nombre': 'Obra Norte SAC', 'correo': 'obra@cliente.example'},
      'para': [
        {'nombre': '', 'correo': 'informes@grupovicaf.com'},
      ],
      'cc': [
        {'nombre': 'Ing. Pérez', 'correo': 'perez@cliente.example'},
      ],
      'asunto': 'Cotización 1',
      'fecha': '2026-12-03T14:05:00Z',
      'nuevo': true,
      'enviado': false,
      'estado_envio': 'recibido',
      'sin_verificar': true,
      'cuerpo_html': '<p>Buenos días, <b>adjunto</b> los planos.</p>',
      'cuerpo_texto': 'Buenos días, adjunto los planos.',
      'imagenes_remotas_bloqueadas': true,
      'adjuntos': [
        {'id': 5, 'nombre': 'planos.pdf', 'tipo_mime': 'application/pdf', 'tamano': 245760},
      ],
    },
  ],
};

Map<String, dynamic> borrador({bool respuesta = false}) => {
  'id': 90,
  'modo': respuesta ? 'responder' : 'nuevo',
  'original': respuesta
      ? {
          'id': 100,
          'hilo_id': 1,
          'de': {'nombre': 'Obra Norte SAC', 'correo': 'obra@cliente.example'},
          'fecha': '2026-12-03T14:05:00Z',
          'asunto': 'Cotización 1',
          'extracto': 'Buenos días, adjunto los planos.',
        }
      : null,
  'cuenta': 'informes',
  'de': 'informes@grupovicaf.com',
  'para': respuesta
      ? [
          {'nombre': 'Obra Norte SAC', 'correo': 'obra@cliente.example'},
        ]
      : [],
  'cc': [],
  'cco': [],
  'asunto': respuesta ? 'RE: Cotización 1' : '',
  'cuerpo_texto': '',
  'firma_html': '<p>Grupo VICAF</p>',
  'adjuntos': [],
  'total_adjuntos': 0,
  'max_adjuntos': 26214400,
  'actualizado': '2026-12-05T10:00:00Z',
};

List<Map<String, dynamic>> vencimientos() => [
  {
    'tipo': 'tarea',
    'titulo': 'Enviar oferta corregida',
    'hilo_id': 1,
    'cuenta': 'informes',
    'tarea_id': 4,
    'vence_en': '2026-12-01T17:00:00Z',
    'vencido': true,
    'prioridad': 'alta',
    'estado': '',
    'responsable': 'Raquel Cueva',
  },
];

/// GET lims/dashboard/ (api/dashboard.py).
Map<String, dynamic> dashboard({String periodo = '6m', int vencidas = 2, bool conCotizaciones = true}) => {
  'periodo': {
    'clave': periodo,
    'desde': '2026-07-01',
    'hasta': '2026-12-09',
    'opciones': [
      {'clave': 'mes', 'etiqueta': 'Este mes'},
      {'clave': '6m', 'etiqueta': 'Últimos 6 meses'},
      {'clave': '12m', 'etiqueta': '12 meses'},
      {'clave': 'rango', 'etiqueta': 'Rango'},
    ],
  },
  'generado': '2026-12-09T16:00:00Z',
  'clientes': {
    'total': 312,
    'nuevos_periodo': 14,
    'nuevos_por_mes': [1, 2, 0, 3, 1, 2, 4, 1, 2, 3, 1, 2],
  },
  'comercial': {
    'tiene_datos': conCotizaciones,
    'emitidas': conCotizaciones ? 148 : 0,
    'emitidas_anterior': 125,
    'diferencia': 23,
    'tendencia': 'sube',
    'pendientes': 20,
    'enviadas': 121,
    'en_gestion': 52,
    'aceptadas': 76,
    'rechazadas': 31,
    'anuladas': 7,
    'decididas': 107,
    'tasa_aceptacion': conCotizaciones ? 71 : null,
    'conversion_global': 51,
    'pct_enviadas': 82,
    'pct_aceptadas_de_enviadas': 63,
    'emitidas_por_mes': [18, 22, 21, 26, 26, 35],
    'tasa_por_mes': [60, null, 70, 72, 75, 71],
    'por_mes': [
      for (final (m, a, g, p) in [
        ('Jul', 10, 6, 2),
        ('Ago', 12, 7, 3),
        ('Set', 14, 5, 2),
        ('Oct', 15, 8, 3),
        ('Nov', 16, 6, 4),
        ('Dic', 9, 25, 1),
      ])
        {'etiqueta': m, 'etiqueta_larga': '$m 2026', 'aceptadas': a, 'en_gestion': g, 'perdidas': p, 'total': a + g + p},
    ],
  },
  'laboratorio': {
    'tiene_datos': true,
    'solicitudes_total': 94,
    'segmentos': [
      {'clave': 'pendiente', 'etiqueta': 'Pendientes', 'cantidad': 17, 'porcentaje': 18},
      {'clave': 'proceso', 'etiqueta': 'En proceso', 'cantidad': 25, 'porcentaje': 27},
      {'clave': 'finalizado', 'etiqueta': 'Finalizadas', 'cantidad': 52, 'porcentaje': 55},
    ],
    'vencidas_total': vencidas,
    'vencidas': [
      for (var i = 0; i < vencidas && i < 5; i++) {'codigo': 'SOL-2026-04${12 + i}', 'dias_atraso': 5 - i},
    ],
    'ensayos_semana_total': 236,
    'ensayos_semana': [
      for (var i = 0; i < 12; i++)
        {'etiqueta': 'Sem. ${39 + i}', 'etiqueta_larga': 'Semana ${39 + i}', 'cantidad': 14 + (i * 7) % 15},
    ],
  },
  'proyectos': {
    'tiene_datos': true,
    'total': 58,
    'etapas': [
      {'clave': 'PENDIENTE', 'etiqueta': 'Pendiente de Inicio', 'cantidad': 8},
      {'clave': 'EN_CURSO', 'etiqueta': 'En Curso', 'cantidad': 21},
      {'clave': 'MUESTRAS_ASIGNADAS', 'etiqueta': 'Técnicos Asignados', 'cantidad': 14},
      {'clave': 'MUESTRAS_VALIDADAS', 'etiqueta': 'Muestras Validadas (Listo para Informe)', 'cantidad': 0},
      {'clave': 'FINALIZADO', 'etiqueta': 'Finalizado', 'cantidad': 13},
      {'clave': 'CANCELADO', 'etiqueta': 'Cancelado', 'cantidad': 2},
    ],
  },
  'informes': {
    'por_enviar': 6,
    'emitidos_periodo': 41,
    'emitidos_por_mes': [5, 6, 8, 7, 9, 6],
  },
};

/// Recepción de muestras como la manda `lims/recepciones/<id>/`.
Map<String, dynamic> recepcion(
  int id, {
  DateTime? fecha,
  int muestras = 2,
  String estado = 'sin_solicitud',
  String cliente = 'Constructora Cumbe SAC',
}) {
  final f = fecha ?? DateTime.now();
  return {
    'id': id,
    'numero': id.toString().padLeft(5, '0'),
    'fecha_recepcion': f.toUtc().toIso8601String(),
    'cliente': cliente,
    'cotizacion': 'COT-2026-0${100 + id}',
    'proyecto': {'id': 30 + id, 'codigo': 'PRY-2026-0$id', 'nombre': 'Pavimentación Jr. Amalia Puga'},
    'procedencia': 'OBRA JR. AMALIA PUGA',
    'responsable_cliente': 'LUIS CHÁVEZ',
    'telefono': '976 123 456',
    'fecha_muestreo': null,
    'responsable_recepcion': 'Raquel Cueva',
    'estado': estado,
    'estado_visible': {
      'sin_solicitud': 'Sin solicitud',
      'pendiente': 'Por iniciar',
      'proceso': 'En proceso',
      'finalizado': 'Terminado',
    }[estado],
    'muestras': [
      for (var i = 0; i < muestras; i++)
        {
          'id': id * 10 + i,
          'item': i + 1,
          'codigo_laboratorio': 'V-M-2026-PC-0${400 + id * 10 + i}',
          'tipo': {'id': 1, 'nombre': 'Probeta de concreto', 'sigla': 'PC'},
          'cantidad': 3,
          'unidad': {'id': 1, 'codigo': 'UND'},
          'masa': '0.00',
          'descripcion': 'F\'C 210 · 7 DÍAS',
          'observaciones': '',
          'estado': estado,
          'estado_visible': 'Sin solicitud',
        },
    ],
    'puede_editar': true,
  };
}

/// Fila de la lista (la cabecera de la recepción con el conteo de muestras).
Map<String, dynamic> filaRecepcion(
  int id, {
  DateTime? fecha,
  String estado = 'sin_solicitud',
  String cliente = 'Constructora Cumbe SAC',
}) {
  final r = recepcion(id, fecha: fecha, estado: estado, cliente: cliente);
  return {...r, 'muestras': (r['muestras'] as List).length}..remove('puede_editar');
}

Map<String, dynamic> catalogosMuestras() => {
  'tipos': [
    {'id': 1, 'nombre': 'Probeta de concreto', 'sigla': 'PC', 'prefijo': 'V-M-2026-PC-', 'siguiente': 85},
    {'id': 2, 'nombre': 'Suelo', 'sigla': 'SU', 'prefijo': 'V-M-2026-SU-', 'siguiente': 1},
  ],
  'unidades': [
    {'id': 1, 'codigo': 'UND', 'nombre': 'Unidad'},
    {'id': 2, 'codigo': 'KG', 'nombre': 'Kilogramo'},
  ],
};

List<Map<String, dynamic>> proyectosRecepcion() => [
  {
    'id': 31,
    'codigo': 'PRY-2026-01',
    'nombre': 'Pavimentación Jr. Amalia Puga',
    'cliente': 'Constructora Cumbe SAC',
    'cotizacion': 'COT-2026-0101',
    'creado_en': '2026-12-01T15:00:00Z',
    'muestras': 4,
    'recepciones': 2,
  },
];

/// Proyecto del panel como lo manda `lims/panel/proyectos/` (la cotización va primero: de ella nace el proyecto).
Map<String, dynamic> proyectoPanel(
  int id, {
  String cliente = 'Constructora Cumbe SAC',
  bool conCotizacion = true,
  String pestana = 'muestras',
  String accion = 'registrar',
  String textoAccion = 'Registrar 3 muestras',
  bool permitido = true,
}) => {
  'id': id,
  'codigo': 'P-VCF-OTE-2026-0$id',
  'nombre': '$cliente (VCF-OTE-2026-0$id)',
  'cliente': cliente,
  'estado': 'PENDIENTE',
  'estado_visible': 'Pendiente de Inicio',
  'fecha_inicio': '2026-12-09',
  'cotizacion': conCotizacion
      ? {'id': id, 'numero': 'VCF-OTE-2026-0$id', 'estado': 'Aceptada', 'estado_visible': 'Aceptada'}
      : null,
  'pestana': pestana,
  'avance': conCotizacion
      ? {
          'sin_cotizacion': false,
          'porcentaje': 17,
          'total': 4,
          'registradas': 1,
          'completo': false,
          'etapas': [
            {'clave': 'por_ingresar', 'etiqueta': 'Por ingresar', 'cantidad': 3, 'permitido': true},
            {'clave': 'recibida', 'etiqueta': 'Recibidas', 'cantidad': 1, 'permitido': true},
            {'clave': 'en_ensayo', 'etiqueta': 'En ensayo', 'cantidad': 0, 'permitido': true},
            {'clave': 'informe', 'etiqueta': 'Con informe', 'cantidad': 0, 'permitido': true},
          ],
          'accion': {
            'tipo': accion,
            'texto': textoAccion,
            'permitido': permitido,
            'en_app': accion == 'registrar' || accion == 'solicitud',
          },
        }
      : {'sin_cotizacion': true, 'porcentaje': 0, 'total': 0, 'registradas': 0, 'completo': false, 'etapas': [], 'accion': null},
};

// ---------------------------------------------------------------- Ensayos (api/ensayos.py)

Map<String, dynamic> filaSolicitud({bool iniciada = false}) => {
  'id': 50,
  'codigo': 'SOL-031-2026-001',
  'estado': iniciada ? 'proceso' : 'pendiente',
  'estado_visible': iniciada ? 'En proceso' : 'Pendiente',
  'etapa': iniciada ? 'registrar' : 'iniciar',
  'etapa_visible': iniciada ? 'Por registrar' : 'Por iniciar',
  'cliente': 'Constructora Cumbe SAC',
  'cotizacion': 'VCF-OTE-2026-031',
  'fecha_solicitud': '2026-12-09',
  'fecha_entrega': '2099-12-20',
  'ensayos': 3,
  'terminados': 0,
  'avance': 0,
  'puede_iniciar': !iniciada,
};

Map<String, dynamic> solicitudesProyecto({bool iniciada = false}) => {
  'etapas': [
    {'clave': 'iniciar', 'etiqueta': 'Por iniciar', 'cantidad': iniciada ? 0 : 1},
    {'clave': 'registrar', 'etiqueta': 'Por registrar', 'cantidad': iniciada ? 1 : 0},
    {'clave': 'proceso', 'etiqueta': 'En proceso', 'cantidad': 0},
    {'clave': 'terminados', 'etiqueta': 'Terminados', 'cantidad': 0},
  ],
  'resultados': [filaSolicitud(iniciada: iniciada)],
  'puede_asignar': true,
  'muestras_sin_ensayo': 2,
};

Map<String, dynamic> solicitudDetalle({bool iniciada = false}) => {
  ...filaSolicitud(iniciada: iniciada),
  'proyecto': {'id': 31, 'codigo': 'P-VCF-OTE-2026-031'},
  'elaborado_por': 'Rosa Jefe',
  'grupos': [
    {
      'ensayo': 'Compresión de probetas',
      'norma': 'ASTM C39',
      'metodo': '',
      'lineas': [
        for (final (i, c) in ['V-M-2026-PC-0001', 'V-M-2026-PC-0002', 'V-M-2026-PC-0003'].indexed)
          {
            'id': 70 + i,
            'muestra': c,
            'tipo_muestra': 'Probeta',
            'tecnico': 'Luis Técnico',
            'fecha_entrega': '2099-12-18',
            'resultado': null,
            'terminado': false,
          },
      ],
    },
  ],
  'incidencias': [
    {
      'detalle': 'Probeta 2 con fisura',
      'fecha': '2026-12-09T10:00:00-05:00',
      'cliente': 'Juan',
      'responsable': '',
      'autorizada': true,
    },
  ],
  'puede_asignar': true,
  'bloqueadas': 0,
  'omitidas': 0,
};

Map<String, dynamic> asignacionProyecto() => {
  'proyecto': {
    'id': 31,
    'codigo': 'P-VCF-OTE-2026-031',
    'nombre': 'Losa',
    'cliente': 'Constructora Cumbe SAC',
    'cotizacion': 'VCF-OTE-2026-031',
  },
  'solicitud': null,
  'pendientes': [
    {
      'id': 11,
      'nombre': 'Compresión de probetas',
      'norma': 'ASTM C39',
      'metodo': '',
      'cantidad': 2,
      'tipos_muestra': ['PC'],
    },
    {
      'id': 12,
      'nombre': 'Granulometría',
      'norma': 'ASTM D6913',
      'metodo': 'A',
      'cantidad': 1,
      'tipos_muestra': ['SU'],
    },
  ],
  'asignados': [],
  'muestras': [
    {
      'id': 1,
      'codigo': 'V-M-2026-PC-0001',
      'descripcion': 'P1',
      'tipo': 'Probeta',
      'sigla': 'PC',
      'codigo_cliente': '',
      'elemento': '',
    },
    {
      'id': 2,
      'codigo': 'V-M-2026-PC-0002',
      'descripcion': 'P2',
      'tipo': 'Probeta',
      'sigla': 'PC',
      'codigo_cliente': '',
      'elemento': '',
    },
    {
      'id': 3,
      'codigo': 'V-M-2026-SU-0001',
      'descripcion': 'Calicata',
      'tipo': 'Suelo',
      'sigla': 'SU',
      'codigo_cliente': '',
      'elemento': '',
    },
  ],
  'tecnicos': [
    {'id': 5, 'nombre': 'Luis Técnico'},
    {'id': 6, 'nombre': 'Rosa Jefe'},
  ],
  'incidencias': [],
  'puede_editar': true,
};

// ---------------------------------------------------------------- Programa del día (api/programa.py)

Map<String, dynamic> programaDia({String fecha = '2026-12-10', bool hoy = true}) => {
  'fecha': fecha,
  'hoy': '2026-12-10',
  'es_hoy': hoy,
  'anterior': '2026-12-09',
  'siguiente': '2026-12-11',
  'total': 3,
  'rotas': 1,
  'atrasadas': 1,
  'grupos': [
    {
      'cliente_id': 7,
      'nombre': 'Constructora Cumbe SAC',
      'solicitudes': ['SOL-031-2026-001', 'SOL-031-2026-002'],
      'total': 3,
      'rotas': 1,
      'medidas': 2,
      'atrasadas': 1,
      'edades': [7, 28],
      'porcentaje': 33,
    },
  ],
  'sin_fecha': [
    {'muestra': 'V-M-2026-PC-0009', 'solicitud': 'SOL-031-2026-002'},
  ],
  'sin_fecha_total': 1,
  'puede_registrar': true,
};

Map<String, dynamic> hojaCliente() => {
  'fecha': '2026-12-10',
  'hoy': '2026-12-10',
  'cliente_id': 7,
  'nombre': 'Constructora Cumbe SAC',
  'total': 3,
  'rotas': 1,
  'solicitudes': ['SOL-031-2026-001', 'SOL-031-2026-002'],
  'pendientes': 2,
  'por_medir': 1,
  'lineas': [
    {
      'id': 81,
      'codigo': 'V-M-2026-PC-0001',
      'codigo_cliente': 'P-1',
      'elemento': 'Losa',
      'fc_diseno': '210',
      'moldeo': '2026-11-11',
      'edad_dias': 28,
      'atrasada': true,
      'prevista': '2026-12-09',
      'solicitud': 'SOL-031-2026-001',
      'tecnico': 'Luis Técnico',
      'estado': 'por_medir',
      'estado_texto': 'Por medir',
    },
    {
      'id': 82,
      'codigo': 'V-M-2026-PC-0002',
      'codigo_cliente': '',
      'elemento': '',
      'fc_diseno': null,
      'moldeo': '2026-12-03',
      'edad_dias': 7,
      'atrasada': false,
      'prevista': '2026-12-10',
      'solicitud': 'SOL-031-2026-002',
      'tecnico': 'Luis Técnico',
      'estado': 'medida',
      'estado_texto': 'Medida y pesada',
    },
    {
      'id': 83,
      'codigo': 'V-M-2026-PC-0003',
      'codigo_cliente': '',
      'elemento': '',
      'fc_diseno': '210',
      'moldeo': '2026-12-03',
      'edad_dias': 7,
      'atrasada': false,
      'prevista': '2026-12-10',
      'solicitud': 'SOL-031-2026-002',
      'tecnico': 'Luis Técnico',
      'estado': 'terminada',
      'estado_texto': 'Rota',
    },
  ],
  'sesiones': [
    {'tecnico': 'Luis Técnico', 'propia': true, 'sesion': null},
  ],
  'revision': [
    {'codigo': 'SOL-031-2026-001', 'estado': 'proceso', 'estado_visible': 'En proceso', 'informe': null},
  ],
  'puede_registrar': true,
  've_todos': true,
};

Map<String, dynamic> medidasHoja() => {
  'titulo': 'Programa del 10/12/2026',
  'fecha_ensayo': '2026-12-10',
  'hoy': '2026-12-10',
  'campos': [
    {'campo': 'masa_g', 'etiqueta': 'Masa'},
    {'campo': 'd1', 'etiqueta': 'Diámetro D1'},
    {'campo': 'd2', 'etiqueta': 'Diámetro D2'},
    {'campo': 'l1', 'etiqueta': 'Altura L1'},
    {'campo': 'l2', 'etiqueta': 'Altura L2'},
    {'campo': 'l3', 'etiqueta': 'Altura L3'},
  ],
  'filas': [
    {
      'id': 81,
      'codigo': 'V-M-2026-PC-0001',
      'terminado': false,
      'valores': {'masa_g': null, 'd1': null, 'd2': null, 'l1': null, 'l2': null, 'l3': null},
    },
    {
      'id': 82,
      'codigo': 'V-M-2026-PC-0002',
      'terminado': false,
      'valores': {'masa_g': '3914.00', 'd1': '102.10', 'd2': '101.80', 'l1': '205.30', 'l2': '205.20', 'l3': '205.40'},
    },
  ],
};

Map<String, dynamic> misEnsayos({String vista = 'pendientes'}) => {
  'vista': vista,
  'hoy': '2026-12-10',
  'n_pendientes': 2,
  'n_terminados': 1,
  'n_en_curso': 1,
  'resultados': vista == 'terminados'
      ? [
          {
            'id': 83,
            'codigo': 'V-M-2026-PC-0003',
            'plantilla': 'compresion',
            'ensayo': 'Compresión de probeta',
            'solicitud': 'SOL-031-2026-002',
            'norma': 'ASTM C39',
            'entrega': '2026-12-11',
            'grupo': '2026-12-10',
            'fotos': 6,
            'fotos_total': 6,
            'estado': 'terminado',
            'estado_texto': 'Terminado',
            'en_curso': false,
            'por_revisar': false,
          },
        ]
      : [
          {
            'id': 81,
            'codigo': 'V-M-2026-PC-0001',
            'plantilla': 'compresion',
            'ensayo': 'Compresión de probeta',
            'solicitud': 'SOL-031-2026-001',
            'norma': 'ASTM C39',
            'entrega': '2026-12-09',
            'grupo': '2026-12-09',
            'fotos': 0,
            'fotos_total': 6,
            'estado': 'atrasado',
            'estado_texto': 'Atrasado',
            'en_curso': false,
            'por_revisar': false,
          },
          {
            'id': 82,
            'codigo': 'V-M-2026-PC-0002',
            'plantilla': 'compresion',
            'ensayo': 'Compresión de probeta',
            'solicitud': 'SOL-031-2026-002',
            'norma': 'ASTM C39',
            'entrega': '2026-12-10',
            'grupo': '2026-12-10',
            'fotos': 2,
            'fotos_total': 6,
            'estado': 'en_curso',
            'estado_texto': 'En curso · Continuar',
            'en_curso': true,
            'por_revisar': false,
          },
        ],
  'sesion': null,
  'puede_abrir_sesion': true,
};

// ---------------------------------------------------------------- Registro de la probeta (api/registro.py)

Map<String, dynamic> registroProbeta({bool sesion = false, bool terminado = false, Map<String, dynamic>? marcas}) => {
  'id': 81,
  'codigo': 'V-M-2026-PC-0001',
  'solicitud': 'SOL-031-2026-001',
  'ensayo_nombre': 'Compresión de probetas',
  'norma': 'ASTM C39',
  'tecnico': 'Luis Técnico',
  'a_nombre_de': null,
  'a_nombre_de_id': null,
  'codigo_cliente_oficial': 'CLI-0099',
  'plantilla': 'compresion',
  'es_compresion': true,
  'estado': terminado ? 'terminado' : 'borrador',
  'terminado': terminado,
  'solo_lectura': terminado,
  'observacion_revision': marcas == null ? '' : 'Revisa la masa',
  'marcas_revision': marcas ?? {},
  'fecha_minima': '2026-11-10',
  'hoy': '2026-12-10',
  'hoja': {'recepcion': '10/11/2026', 'testigo': 1},
  'muestra': {
    'codigo_cliente': 'P-1',
    'elemento_estructural': 'Losa',
    'fc_diseno': '210.00',
    'fecha_fabricacion': '2026-11-11',
    'hora_moldeo': null,
    'edad_ensayo_dias': 28,
    'ubicacion_proyecto': '',
  },
  'valores': {
    'fecha_ensayo': '2026-12-09',
    'hora_ensayo': null,
    'masa_g': '3914.00',
    'd1': '102.12',
    'd2': '101.82',
    'l1': null,
    'l2': null,
    'l3': null,
    'carga_kn': null,
    'carga_unidad': 'kN',
    'carga_original': null,
    'tipo_fractura': null,
    'tipos_defecto': [],
    'defectos': '',
    'verif_perpendicularidad': null,
    'verif_planitud': null,
    'video_grabado': false,
    'observaciones': '',
    'resumen': '',
  },
  'campos_formulario': [],
  'instrucciones_formulario': '',
  'resultado': null,
  'error_calculo': 'Faltan medidas o la carga máxima.',
  'verificacion_diametro': {'diferencia': '0.29', 'cumple': true},
  'aviso_edad': '',
  'faltan': ['L1', 'L2', 'L3', 'Carga máxima (kN)', 'el tipo de fractura'],
  'fotos': [
    for (final (t, e, a, h) in [
      ('antes', 'Antes del ensayo', 4, 7),
      ('antes_pizarra', 'Antes del ensayo, con pizarra', 4, 7),
      ('durante', 'Durante el ensayo', 4, 7),
      ('carga', 'Durante el ensayo: lectura del equipo', 18, 7),
      ('despues', 'Después del ensayo', 4, 7),
      ('despues_pizarra', 'Después del ensayo, con pizarra', 4, 7),
    ])
      {'tipo': t, 'etiqueta': e, 'ancho': a, 'alto': h, 'foto_id': null, 'version': null},
  ],
  'sesion': sesion
      ? {
          'id': 5,
          'fecha': '2026-12-09',
          'resumen': 'Sesión del 09/12/2026 · 22.5 °C · 51 % HR al inicio.',
          'datos': {'equipos': []},
          'terminadas': 0,
        }
      : null,
  'sesion_ensayo': null,
  'opciones': {
    'unidades_carga': ['kN', 'kgf', 'lbf'],
    'fracturas': [1, 2, 3, 4, 5, 6],
    'tipos_defecto': [
      {'clave': 'a', 'etiqueta': 'Espécimen mal moldeado'},
      {'clave': 'e', 'etiqueta': 'Otros'},
    ],
    'fc_unidades': [],
  },
  'cambios': [],
};

Map<String, dynamic> formularioSesion() => {
  'tecnico': 'Luis Técnico',
  'propia': true,
  'sesion': null,
  'hoy': '2026-12-10',
  'equipos': [
    {
      'campo': 'prensa',
      'tipo': 'prensa',
      'etiqueta': 'Prensa',
      'opciones': [
        {'id': 1, 'texto': 'PR-01 · Prensa'},
      ],
      'inicial': 1,
    },
  ],
  'comprobacion': [
    {'campo': 'comp_prensa_fugas', 'equipo': 'Prensa', 'pregunta': 'Se evidencia fugas de aceite en la máquina.'},
  ],
  'faltan_tipos': [],
  've_todos': false,
};

/// Resumen al guardar (proyectos/solicitudes.resumen_solicitud).
Map<String, dynamic> resumenGuardado() => {
  'id': 7,
  'codigo': 'SOL-2026-0007',
  'estado': 'pendiente',
  'fecha_solicitud': '2026-12-10',
  'fecha_entrega': '2026-12-20',
  'cotizacion': 'VCF-OTE-2026-031',
  'cliente': 'Constructora Cumbe SAC',
  'proyecto': {'id': 31, 'codigo': 'P-VCF-OTE-2026-031', 'nombre': 'Obra'},
  'recepcion': {'id': 3, 'fecha': '2026-12-09', 'procedencia': 'Obra'},
  'ensayos': [
    {
      'nombre': 'Compresión de probetas',
      'norma': 'ASTM C39',
      'total': 2,
      'lineas': [
        {
          'muestra': 'V-M-2026-PC-0001',
          'tipo': 'Probeta',
          'descripcion': 'P1',
          'tecnico': 'Luis Técnico',
          'entrega': '2026-12-20',
        },
        {'muestra': 'V-M-2026-PC-0002', 'tipo': 'Probeta', 'descripcion': 'P2', 'tecnico': 'Rosa Jefe', 'entrega': '2026-12-20'},
      ],
    },
  ],
  'total_lineas': 2,
  'por_asignar': 1,
  'incidencias': [],
};

/// «Resultados de la solicitud» (`lims/solicitudes/<id>/resultados/`), como la pantalla de escritorio.
Map<String, dynamic> resultadosSolicitud() => {
  'id': 7,
  'codigo': 'SOL-2026-0007',
  'estado': 'proceso',
  'cliente': 'Constructora Cumbe SAC',
  'cotizacion': 'VCF-OTE-2026-031',
  'pasos': [
    {'n': 1, 'titulo': 'Iniciar', 'detalle': 'En proceso', 'hecho': true, 'actual': false},
    {'n': 2, 'titulo': 'Registrar resultados', 'detalle': '0 de 2 terminados', 'hecho': false, 'actual': true},
    {'n': 3, 'titulo': 'Revisión', 'detalle': '0 de 2 aprobados', 'hecho': false, 'actual': false},
    {'n': 4, 'titulo': 'Informe', 'detalle': 'Por emitir', 'hecho': false, 'actual': false},
  ],
  'paso_actual': 2,
  'terminadas': 0,
  'aprobadas': 0,
  'total': 2,
  'porcentaje': 0,
  'ocultas': 0,
  'puede_registrar': true,
  'puede_iniciar': true,
  'hay_compresion_pendiente': true,
  'faltan_datos_cliente': ['V-M-2026-PC-0002'],
  'resumen_grupos': {'proceso': 1, 'registrar': 1, 'terminado': 0},
  'sesiones': [
    {'tecnico_id': 5, 'tecnico': 'Luis Técnico', 'propia': true, 'sesion': null},
  ],
  'lineas': [
    {
      'id': 81,
      'codigo': 'V-M-2026-PC-0001',
      'tipo_muestra': 'Probeta',
      'descripcion': 'P1',
      'ensayo': 'Compresión de probetas',
      'norma': 'ASTM C39',
      'tecnico': 'Luis Técnico',
      'a_nombre': false,
      'plantilla': 'compresion',
      'fotos': 3,
      'fotos_total': 6,
      'estado': 'En registro',
      'color': 'ambar',
      'grupo': 'proceso',
      'grupo_texto': 'En proceso',
      'empezado': true,
      'terminado': false,
    },
    {
      'id': 82,
      'codigo': 'V-M-2026-PC-0002',
      'tipo_muestra': 'Probeta',
      'descripcion': 'P2',
      'ensayo': 'Compresión de probetas',
      'norma': 'ASTM C39',
      'tecnico': 'Luis Técnico',
      'a_nombre': false,
      'plantilla': 'compresion',
      'fotos': 0,
      'fotos_total': 6,
      'estado': 'Sin empezar',
      'color': 'gris',
      'grupo': 'registrar',
      'grupo_texto': 'Por registrar',
      'empezado': false,
      'terminado': false,
    },
  ],
};

// ---------- Capacitaciones (HU-APP-40 a 45) ----------

Map<String, dynamic> capInicio({bool admin = false}) => {
  'perfil': {'id': 5, 'nombre': 'Frank Vigo', 'cargo': 'Técnico', 'area': 'Laboratorio', 'correo': 'frank@vicaf.test'},
  'es_admin': admin,
  've_todo': admin,
  'avisos_sin_leer': 2,
  'reaperturas_pendientes': 0,
};

Map<String, dynamic> capCorta(int id, String tema, {String estado = 'ejecutada', bool publicado = true}) => {
  'id': id,
  'tema': tema,
  'estado': estado,
  'estado_visible': estado == 'programada' ? 'Programada' : 'Ejecutada',
  'fecha_programada': '2026-12-10',
  'fecha_real': estado == 'programada' ? null : '2026-12-10',
  'fecha': '2026-12-10',
  'nombre_capacitador': 'Carmen Bernui',
  'cuando': '10/12/2026 · 09:00',
  'examen_publicado': publicado,
  'examen_entregado': false,
  'examen_borrador': false,
  'fotos': estado == 'programada' ? 0 : 3,
};

Map<String, dynamic> capSituacion({bool respondida = false}) => {
  'convocatoria_id': 301,
  'estado': respondida ? 'respondida' : 'abierta',
  'inicio': '2026-12-20',
  'fin': '2026-12-26',
  'convocado': true,
  'asistio': true,
  'resultado': respondida ? capResultado() : null,
  'capacitacion': capCorta(11, 'Manejo de la prensa de compresión'),
};

Map<String, dynamic> capResultado() => {
  'id': 90,
  'nota': 4.4,
  'eficaz': true,
  'aciertos': 9,
  'enviado_en': '2026-12-23T10:00:00-05:00',
  'retroalimentacion': '',
};

Map<String, dynamic> capPortal({bool respondida = false}) => {
  'pendientes': [if (!respondida) capSituacion()],
  'mias': [capSituacion(respondida: respondida)],
  'resultados': [if (respondida) capSituacion(respondida: true)],
  'a_cargo': [capCorta(12, 'Uso del termohigrómetro', estado: 'programada', publicado: false)],
  'tareas': <Object>[],
  'recuperaciones': <Object>[],
  'n_pendientes': respondida ? 0 : 1,
  'avisos_sin_leer': 2,
};

Map<String, dynamic> capEvaluacion() => {
  'capacitacion': capCorta(11, 'Manejo de la prensa de compresión'),
  'situacion': capSituacion(),
  'version': 1,
  'peso_reaccion': 20,
  'peso_conocimiento': 80,
  'criterios_reaccion': [
    for (var i = 1; i <= 5; i++) {'clave': 'c$i', 'texto': 'Criterio $i'},
  ],
  'escala': [
    for (var v = 1; v <= 5; v++) {'valor': v, 'texto': 'Nivel $v'},
  ],
  'preguntas': [
    for (var i = 1; i <= 9; i++)
      {
        'id': 500 + i,
        'orden': i,
        'tipo': 'alternativas',
        'texto': 'Pregunta $i',
        'opciones': [
          {'id': 600 + i * 10 + 1, 'texto': 'A$i'},
          {'id': 600 + i * 10 + 2, 'texto': 'B$i'},
        ],
      },
    {'id': 510, 'orden': 10, 'tipo': 'corta', 'texto': '¿Qué norma rige el ensayo?', 'opciones': <Object>[]},
  ],
};

Map<String, dynamic> capEditorExamen() => {
  'capacitacion': capCorta(12, 'Uso del termohigrómetro', estado: 'programada', publicado: false),
  'tipos': [
    {'valor': 'alternativas', 'texto': 'Alternativas'},
    {'valor': 'vf', 'texto': 'Verdadero o falso'},
    {'valor': 'corta', 'texto': 'Respuesta corta'},
  ],
  'preguntas': [
    for (var i = 1; i <= 10; i++)
      {
        'tipo': 'alternativas',
        'texto': 'P$i',
        'opciones': ['Sí', 'No', ''],
        'correcta': '1',
        'respuesta_corta': '',
      },
  ],
  'publicado': false,
  'puede_entregar': true,
  'archivos': <Object>[],
};
