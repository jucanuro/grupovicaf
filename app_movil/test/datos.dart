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
  'permisos': ['correo.ver', 'calendario.ver', 'calendario.crear', 'calendario.editar'],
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
