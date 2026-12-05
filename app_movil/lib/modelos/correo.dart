/// Modelos del correo, tal como los devuelve la API v1 (docs/api/openapi-v1.yaml).
library;

DateTime _fecha(Object? v) => DateTime.parse(v as String).toLocal();
DateTime? _fechaNula(Object? v) => v == null ? null : _fecha(v);
List<T> _lista<T>(Object? v, T Function(Map<String, dynamic>) f) =>
    (v as List? ?? const []).map((e) => f(e as Map<String, dynamic>)).toList();
String _txt(Object? v) => (v as String?) ?? '';
bool _si(Object? v) => (v as bool?) ?? false;

class Persona {
  const Persona({required this.nombre, required this.correo});
  final String nombre;
  final String correo;

  String get visible => nombre.isNotEmpty ? nombre : correo;

  /// Iniciales para el avatar: «Raquel Cueva» → RC; sin nombre, la primera letra del correo.
  String get iniciales {
    final partes = (nombre.isNotEmpty ? nombre : correo)
        .replaceAll(RegExp(r'[^A-Za-zÁÉÍÓÚÑáéíóúñ ]'), ' ')
        .split(' ')
        .where((p) => p.isNotEmpty)
        .toList();
    if (partes.isEmpty) return '?';
    if (partes.length == 1 || nombre.isEmpty) return partes.first[0].toUpperCase();
    return (partes[0][0] + partes[1][0]).toUpperCase();
  }

  factory Persona.json(Map<String, dynamic> j) =>
      Persona(nombre: (j['nombre'] as String?) ?? '', correo: (j['correo'] as String?) ?? '');
}

class Carpeta {
  const Carpeta({
    required this.id,
    required this.tipo,
    required this.nombre,
    required this.noLeidos,
    required this.total,
    required this.contador,
  });
  final int id;
  final String tipo;
  final String nombre;
  final int noLeidos;
  final int total;
  final int contador;

  factory Carpeta.json(Map<String, dynamic> j) => Carpeta(
    id: j['id'] as int,
    tipo: j['tipo'] as String,
    nombre: j['nombre'] as String,
    noLeidos: j['no_leidos'] as int,
    total: j['total'] as int,
    contador: j['contador'] as int,
  );
}

class Cuenta {
  const Cuenta({
    required this.slug,
    required this.direccion,
    required this.nombre,
    required this.personal,
    required this.rol,
    required this.puedeGestionar,
    required this.noLeidos,
    required this.carpetas,
  });
  final String slug;
  final String direccion;
  final String nombre;
  final bool personal;
  final String rol;
  final bool puedeGestionar;
  final int noLeidos;
  final List<Carpeta> carpetas;

  Carpeta? get entrada => carpetas.where((c) => c.tipo == 'entrada').firstOrNull ?? carpetas.firstOrNull;

  factory Cuenta.json(Map<String, dynamic> j) => Cuenta(
    slug: j['slug'] as String,
    direccion: j['direccion'] as String,
    nombre: j['nombre'] as String,
    personal: j['personal'] as bool,
    rol: j['rol'] as String,
    puedeGestionar: j['puede_gestionar'] as bool,
    noLeidos: j['no_leidos'] as int,
    carpetas: _lista(j['carpetas'], Carpeta.json),
  );
}

class UsuarioCorto {
  const UsuarioCorto(this.id, this.nombre);
  final int id;
  final String nombre;
  factory UsuarioCorto.json(Map<String, dynamic> j) => UsuarioCorto(j['id'] as int, j['nombre'] as String);
}

/// Seguimiento de la conversación: responsable (puede faltar), estado, prioridad y plazo.
class Asignacion {
  const Asignacion({
    required this.asignadoA,
    required this.estado,
    this.estadoNombre = '',
    this.prioridad = 'normal',
    this.venceEn,
    this.recordatorioEn,
    this.vencido = false,
    this.abierta = true,
  });
  final UsuarioCorto? asignadoA;
  final String estado;
  final String estadoNombre;
  final String prioridad;
  final DateTime? venceEn;
  final DateTime? recordatorioEn;
  final bool vencido;
  final bool abierta;

  bool get atendido => estado == 'atendido' || estado == 'resuelto' || estado == 'cerrado';
  String get estadoVisible => estadoNombre.isNotEmpty ? estadoNombre : nombreEstado(estado);

  static const estados = {
    'pendiente': 'Pendiente',
    'en_proceso': 'En proceso',
    'esperando': 'Esperando al cliente',
    'resuelto': 'Resuelto',
    'cerrado': 'Cerrado',
  };
  static String nombreEstado(String e) => estados[e] ?? (e == 'atendido' ? 'Atendido' : e);

  static Asignacion? json(Object? j) {
    if (j == null) return null;
    final m = j as Map<String, dynamic>;
    final a = m['asignado_a'];
    return Asignacion(
      asignadoA: a == null ? null : UsuarioCorto.json(a as Map<String, dynamic>),
      estado: _txt(m['estado']),
      estadoNombre: _txt(m['estado_nombre']),
      prioridad: (m['prioridad'] as String?) ?? 'normal',
      venceEn: _fechaNula(m['vence_en']),
      recordatorioEn: _fechaNula(m['recordatorio_en']),
      vencido: _si(m['vencido']),
      abierta: (m['abierta'] as bool?) ?? true,
    );
  }
}

class Etiqueta {
  const Etiqueta(this.id, this.nombre, this.color);
  final int id;
  final String nombre;
  final String color;

  /// «#B91C1C» → 0xFFB91C1C (gris si no se entiende).
  int get argb {
    final h = color.replaceAll('#', '');
    return h.length == 6 ? int.tryParse('FF$h', radix: 16) ?? 0xFF475569 : 0xFF475569;
  }

  factory Etiqueta.json(Map<String, dynamic> j) =>
      Etiqueta(j['id'] as int, _txt(j['nombre']), (j['color'] as String?) ?? '#475569');
}

class FilaHilo {
  const FilaHilo({
    required this.id,
    required this.asunto,
    required this.de,
    required this.para,
    required this.extracto,
    required this.fecha,
    required this.mensajes,
    required this.noLeido,
    required this.adjuntos,
    required this.tiposAdjunto,
    required this.enviado,
    required this.estadoEnvio,
    required this.asignacion,
    this.mensajeId = 0,
    this.borrador = false,
    this.fijado = false,
    this.vencido = false,
    this.etiquetas = const [],
  });
  final int mensajeId;
  final bool borrador;
  final bool fijado;
  final bool vencido;
  final List<Etiqueta> etiquetas;
  final int id;
  final String asunto;
  final Persona de;
  final List<Persona> para;
  final String extracto;
  final DateTime fecha;
  final int mensajes;
  final bool noLeido;
  final bool adjuntos;
  final List<String> tiposAdjunto;
  final bool enviado;
  final String estadoEnvio;
  final Asignacion? asignacion;

  /// En Enviados se muestra a quién se escribió.
  Persona get contraparte => enviado && para.isNotEmpty ? para.first : de;

  FilaHilo leida([bool leida = true]) => FilaHilo(
    mensajeId: mensajeId,
    borrador: borrador,
    fijado: fijado,
    vencido: vencido,
    etiquetas: etiquetas,
    id: id,
    asunto: asunto,
    de: de,
    para: para,
    extracto: extracto,
    fecha: fecha,
    mensajes: mensajes,
    noLeido: !leida,
    adjuntos: adjuntos,
    tiposAdjunto: tiposAdjunto,
    enviado: enviado,
    estadoEnvio: estadoEnvio,
    asignacion: asignacion,
  );

  factory FilaHilo.json(Map<String, dynamic> j) => FilaHilo(
    id: j['id'] as int,
    asunto: (j['asunto'] as String?) ?? '',
    de: Persona.json(j['de'] as Map<String, dynamic>),
    para: _lista(j['para'], Persona.json),
    extracto: (j['extracto'] as String?) ?? '',
    fecha: _fecha(j['fecha']),
    mensajes: j['mensajes'] as int,
    noLeido: j['no_leido'] as bool,
    adjuntos: j['adjuntos'] as bool,
    tiposAdjunto: (j['tipos_adjunto'] as List? ?? const []).cast<String>(),
    enviado: j['enviado'] as bool,
    estadoEnvio: (j['estado_envio'] as String?) ?? '',
    asignacion: Asignacion.json(j['asignacion']),
    mensajeId: (j['mensaje_id'] as int?) ?? 0,
    borrador: _si(j['borrador']),
    fijado: _si(j['fijado']),
    vencido: _si(j['vencido']),
    etiquetas: _lista(j['etiquetas'], Etiqueta.json),
  );
}

class PaginaHilos {
  const PaginaHilos({
    required this.pagina,
    required this.paginas,
    required this.total,
    required this.desde,
    required this.hasta,
    required this.hayMas,
    required this.resultados,
  });
  final int pagina;
  final int paginas;
  final int total;
  final int desde;
  final int hasta;
  final bool hayMas;
  final List<FilaHilo> resultados;

  factory PaginaHilos.json(Map<String, dynamic> j) => PaginaHilos(
    pagina: j['pagina'] as int,
    paginas: j['paginas'] as int,
    total: j['total'] as int,
    desde: j['desde'] as int,
    hasta: j['hasta'] as int,
    hayMas: j['hay_mas'] as bool,
    resultados: _lista(j['resultados'], FilaHilo.json),
  );
}

class Adjunto {
  const Adjunto({required this.id, required this.nombre, required this.tipoMime, required this.tamano});
  final int id;
  final String nombre;
  final String tipoMime;
  final int tamano;

  factory Adjunto.json(Map<String, dynamic> j) => Adjunto(
    id: j['id'] as int,
    nombre: j['nombre'] as String,
    tipoMime: (j['tipo_mime'] as String?) ?? '',
    tamano: (j['tamano'] as int?) ?? 0,
  );
}

class Mensaje {
  const Mensaje({
    required this.id,
    required this.de,
    required this.para,
    required this.cc,
    required this.asunto,
    required this.fecha,
    required this.nuevo,
    required this.enviado,
    required this.estadoEnvio,
    required this.sinVerificar,
    required this.cuerpoHtml,
    required this.cuerpoTexto,
    required this.imagenesBloqueadas,
    required this.adjuntos,
  });
  final int id;
  final Persona de;
  final List<Persona> para;
  final List<Persona> cc;
  final String asunto;
  final DateTime fecha;
  final bool nuevo;
  final bool enviado;
  final String estadoEnvio;
  final bool sinVerificar;
  final String cuerpoHtml;
  final String cuerpoTexto;
  final bool imagenesBloqueadas;
  final List<Adjunto> adjuntos;

  bool get fallido => estadoEnvio == 'fallido';
  bool get enCola => estadoEnvio == 'en_cola';

  factory Mensaje.json(Map<String, dynamic> j) => Mensaje(
    id: j['id'] as int,
    de: Persona.json(j['de'] as Map<String, dynamic>),
    para: _lista(j['para'], Persona.json),
    cc: _lista(j['cc'], Persona.json),
    asunto: (j['asunto'] as String?) ?? '',
    fecha: _fecha(j['fecha']),
    nuevo: (j['nuevo'] as bool?) ?? false,
    enviado: (j['enviado'] as bool?) ?? false,
    estadoEnvio: (j['estado_envio'] as String?) ?? 'recibido',
    sinVerificar: (j['sin_verificar'] as bool?) ?? false,
    cuerpoHtml: (j['cuerpo_html'] as String?) ?? '',
    cuerpoTexto: (j['cuerpo_texto'] as String?) ?? '',
    imagenesBloqueadas: (j['imagenes_remotas_bloqueadas'] as bool?) ?? false,
    adjuntos: _lista(j['adjuntos'], Adjunto.json),
  );
}

class Nota {
  const Nota({required this.id, required this.autor, required this.texto, required this.creadaEn, required this.puedeBorrar});
  final int id;
  final String autor;
  final String texto;
  final DateTime creadaEn;
  final bool puedeBorrar;
  factory Nota.json(Map<String, dynamic> j) => Nota(
    id: j['id'] as int,
    autor: _txt(j['autor']),
    texto: _txt(j['texto']),
    creadaEn: _fecha(j['creada_en']),
    puedeBorrar: _si(j['puede_borrar']),
  );
}

class Tarea {
  const Tarea({
    required this.id,
    required this.titulo,
    required this.responsable,
    required this.venceEn,
    required this.prioridad,
    required this.hecha,
    required this.vencida,
  });
  final int id;
  final String titulo;
  final UsuarioCorto? responsable;
  final DateTime? venceEn;
  final String prioridad;
  final bool hecha;
  final bool vencida;
  factory Tarea.json(Map<String, dynamic> j) => Tarea(
    id: j['id'] as int,
    titulo: _txt(j['titulo']),
    responsable: j['responsable'] == null ? null : UsuarioCorto.json(j['responsable'] as Map<String, dynamic>),
    venceEn: _fechaNula(j['vence_en']),
    prioridad: (j['prioridad'] as String?) ?? 'normal',
    hecha: _si(j['hecha']),
    vencida: _si(j['vencida']),
  );
}

class Vinculo {
  const Vinculo({required this.id, required this.tipo, required this.tipoNombre, required this.codigo, required this.url});
  final int id;
  final String tipo;
  final String tipoNombre;
  final String codigo;
  final String url;

  static const tipos = {
    'cotizacion': 'Cotización',
    'proyecto': 'Proyecto',
    'solicitud': 'Orden de servicio',
    'informe': 'Informe',
  };

  factory Vinculo.json(Map<String, dynamic> j) => Vinculo(
    id: j['id'] as int,
    tipo: _txt(j['tipo']),
    tipoNombre: _txt(j['tipo_nombre']),
    codigo: _txt(j['codigo']),
    url: _txt(j['url']),
  );
}

class Requerimiento {
  const Requerimiento({required this.codigo, required this.estado, required this.proyecto, required this.tipoEnsayo});
  final String codigo, estado, proyecto, tipoEnsayo;
  factory Requerimiento.json(Map<String, dynamic> j) => Requerimiento(
    codigo: _txt(j['codigo']),
    estado: _txt(j['estado']),
    proyecto: _txt(j['proyecto']),
    tipoEnsayo: _txt(j['tipo_ensayo']),
  );
}

class Evento {
  const Evento({required this.quien, required this.que, required this.tipo, required this.cuando, required this.detalle});
  final String quien, que, tipo, detalle;
  final DateTime cuando;
  factory Evento.json(Map<String, dynamic> j) => Evento(
    quien: _txt(j['quien']),
    que: _txt(j['que']),
    tipo: _txt(j['tipo']),
    cuando: _fecha(j['cuando']),
    detalle: _txt(j['detalle']),
  );
}

class PlantillaRapida {
  const PlantillaRapida(this.id, this.texto, this.icono);
  final int id;
  final String texto;
  final String icono;
  factory PlantillaRapida.json(Map<String, dynamic> j) => PlantillaRapida(j['id'] as int, _txt(j['texto']), _txt(j['icono']));
}

class CarpetaCorta {
  const CarpetaCorta(this.id, this.tipo, this.nombre);
  final int id;
  final String tipo;
  final String nombre;
  factory CarpetaCorta.json(Map<String, dynamic> j) => CarpetaCorta(j['id'] as int, _txt(j['tipo']), _txt(j['nombre']));
}

class Hilo {
  const Hilo({
    required this.id,
    required this.asunto,
    required this.cuentaSlug,
    required this.cuentaDireccion,
    required this.puedeGestionar,
    required this.asignacion,
    required this.asignables,
    required this.mensajes,
    this.fijado = false,
    this.etiquetas = const [],
    this.notas = const [],
    this.tareas = const [],
    this.vinculos = const [],
    this.requerimientos = const [],
    this.eventos = const [],
    this.plantillasRapidas = const [],
    this.carpetas = const [],
    this.puedeCotizar = false,
    this.plazoCuentaHoras = 24,
  });
  final int id;
  final String asunto;
  final String cuentaSlug;
  final String cuentaDireccion;
  final bool puedeGestionar;
  final Asignacion? asignacion;
  final List<UsuarioCorto> asignables;
  final List<Mensaje> mensajes;
  final bool fijado;
  final List<Etiqueta> etiquetas;
  final List<Nota> notas;
  final List<Tarea> tareas;
  final List<Vinculo> vinculos;
  final List<Requerimiento> requerimientos;
  final List<Evento> eventos;
  final List<PlantillaRapida> plantillasRapidas;
  final List<CarpetaCorta> carpetas;
  final bool puedeCotizar;
  final int plazoCuentaHoras;

  int get tareasPendientes => tareas.where((t) => !t.hecha).length;

  Hilo copia({
    Asignacion? asignacion,
    bool quitarAsignacion = false,
    bool? fijado,
    List<Etiqueta>? etiquetas,
    List<Nota>? notas,
    List<Tarea>? tareas,
    List<Vinculo>? vinculos,
  }) => Hilo(
    id: id,
    asunto: asunto,
    cuentaSlug: cuentaSlug,
    cuentaDireccion: cuentaDireccion,
    puedeGestionar: puedeGestionar,
    asignacion: quitarAsignacion ? null : (asignacion ?? this.asignacion),
    asignables: asignables,
    mensajes: mensajes,
    fijado: fijado ?? this.fijado,
    etiquetas: etiquetas ?? this.etiquetas,
    notas: notas ?? this.notas,
    tareas: tareas ?? this.tareas,
    vinculos: vinculos ?? this.vinculos,
    requerimientos: requerimientos,
    eventos: eventos,
    plantillasRapidas: plantillasRapidas,
    carpetas: carpetas,
    puedeCotizar: puedeCotizar,
    plazoCuentaHoras: plazoCuentaHoras,
  );

  Hilo conAsignacion(Asignacion? a) => a == null ? copia(quitarAsignacion: true) : copia(asignacion: a);

  factory Hilo.json(Map<String, dynamic> j) {
    final cuenta = j['cuenta'] as Map<String, dynamic>;
    return Hilo(
      id: j['id'] as int,
      asunto: (j['asunto'] as String?) ?? '',
      cuentaSlug: cuenta['slug'] as String,
      cuentaDireccion: cuenta['direccion'] as String,
      puedeGestionar: j['puede_gestionar'] as bool,
      asignacion: Asignacion.json(j['asignacion']),
      asignables: _lista(j['asignables'], UsuarioCorto.json),
      mensajes: _lista(j['mensajes'], Mensaje.json),
      fijado: _si(j['fijado']),
      etiquetas: _lista(j['etiquetas'], Etiqueta.json),
      notas: _lista(j['notas'], Nota.json),
      tareas: _lista(j['tareas'], Tarea.json),
      vinculos: _lista(j['vinculos'], Vinculo.json),
      requerimientos: _lista(j['requerimientos'], Requerimiento.json),
      eventos: _lista(j['eventos'], Evento.json),
      plantillasRapidas: _lista(j['plantillas_rapidas'], PlantillaRapida.json),
      carpetas: _lista(j['carpetas'], CarpetaCorta.json),
      puedeCotizar: _si(j['puede_cotizar']),
      plazoCuentaHoras: (j['plazo_cuenta_horas'] as int?) ?? 24,
    );
  }
}

class Original {
  const Original({
    required this.id,
    required this.hiloId,
    required this.de,
    required this.fecha,
    required this.asunto,
    required this.extracto,
  });
  final int id;
  final int hiloId;
  final Persona de;
  final DateTime fecha;
  final String asunto;
  final String extracto;
  static Original? json(Object? v) {
    if (v == null) return null;
    final j = v as Map<String, dynamic>;
    return Original(
      id: j['id'] as int,
      hiloId: (j['hilo_id'] as int?) ?? 0,
      de: Persona.json(j['de'] as Map<String, dynamic>),
      fecha: _fecha(j['fecha']),
      asunto: _txt(j['asunto']),
      extracto: _txt(j['extracto']),
    );
  }
}

class Borrador {
  const Borrador({
    required this.id,
    required this.cuenta,
    required this.de,
    required this.para,
    required this.cc,
    required this.cco,
    required this.asunto,
    required this.cuerpoTexto,
    required this.firmaHtml,
    required this.adjuntos,
    required this.totalAdjuntos,
    required this.maxAdjuntos,
    this.modo = 'nuevo',
    this.original,
  });
  final int id;
  final String cuenta;
  final String de;
  final List<Persona> para;
  final List<Persona> cc;
  final List<Persona> cco;
  final String asunto;
  final String cuerpoTexto;
  final String firmaHtml;
  final List<Adjunto> adjuntos;
  final int totalAdjuntos;
  final int maxAdjuntos;

  /// nuevo, responder o reenviar.
  final String modo;
  final Original? original;

  factory Borrador.json(Map<String, dynamic> j) => Borrador(
    id: j['id'] as int,
    cuenta: j['cuenta'] as String,
    de: j['de'] as String,
    para: _lista(j['para'], Persona.json),
    cc: _lista(j['cc'], Persona.json),
    cco: _lista(j['cco'], Persona.json),
    asunto: (j['asunto'] as String?) ?? '',
    cuerpoTexto: (j['cuerpo_texto'] as String?) ?? '',
    firmaHtml: (j['firma_html'] as String?) ?? '',
    adjuntos: _lista(j['adjuntos'], Adjunto.json),
    totalAdjuntos: (j['total_adjuntos'] as int?) ?? 0,
    maxAdjuntos: (j['max_adjuntos'] as int?) ?? 25 * 1024 * 1024,
    modo: (j['modo'] as String?) ?? 'nuevo',
    original: Original.json(j['original']),
  );
}

class Plantilla {
  const Plantilla(this.id, this.nombre, this.asunto, this.texto);
  final int id;
  final String nombre, asunto, texto;
  factory Plantilla.json(Map<String, dynamic> j) =>
      Plantilla(j['id'] as int, _txt(j['nombre']), _txt(j['asunto']), _txt(j['texto']));
}

class Firma {
  const Firma({required this.id, required this.nombre, required this.cuenta, required this.texto});
  final int id;
  final String nombre;
  final String? cuenta;
  final String texto;
  factory Firma.json(Map<String, dynamic> j) =>
      Firma(id: j['id'] as int, nombre: _txt(j['nombre']), cuenta: j['cuenta'] as String?, texto: _txt(j['texto']));
}

class Vencimiento {
  const Vencimiento({
    required this.tipo,
    required this.titulo,
    required this.hiloId,
    required this.cuenta,
    required this.tareaId,
    required this.venceEn,
    required this.vencido,
    required this.prioridad,
    required this.estado,
    required this.responsable,
  });
  final String tipo, titulo, cuenta, prioridad, estado;
  final int hiloId;
  final int? tareaId;
  final DateTime venceEn;
  final bool vencido;
  final String? responsable;
  bool get esTarea => tipo == 'tarea';
  factory Vencimiento.json(Map<String, dynamic> j) => Vencimiento(
    tipo: _txt(j['tipo']),
    titulo: _txt(j['titulo']),
    hiloId: j['hilo_id'] as int,
    cuenta: _txt(j['cuenta']),
    tareaId: j['tarea_id'] as int?,
    venceEn: _fecha(j['vence_en']),
    vencido: _si(j['vencido']),
    prioridad: (j['prioridad'] as String?) ?? 'normal',
    estado: _txt(j['estado']),
    responsable: j['responsable'] as String?,
  );
}

class ClienteCorto {
  const ClienteCorto(this.id, this.razonSocial, [this.ruc = '']);
  final int id;
  final String razonSocial;
  final String ruc;
  factory ClienteCorto.json(Map<String, dynamic> j) => ClienteCorto(j['id'] as int, _txt(j['razon_social']), _txt(j['ruc']));
}

class ItemCotizacion {
  ItemCotizacion({
    required this.servicioId,
    required this.codigo,
    required this.nombre,
    required this.cantidad,
    this.dudoso = false,
  });
  final int servicioId;
  final String codigo, nombre;
  int cantidad;
  bool incluir = true;
  final bool dudoso;
  factory ItemCotizacion.json(Map<String, dynamic> j) => ItemCotizacion(
    servicioId: j['servicio_id'] as int,
    codigo: _txt(j['codigo']),
    nombre: _txt(j['nombre']),
    cantidad: (j['cantidad'] as int?) ?? 1,
    dudoso: _si(j['dudoso']),
  );
}

class PropuestaCotizacion {
  PropuestaCotizacion({
    required this.cliente,
    required this.clienteComo,
    required this.candidatos,
    required this.campos,
    required this.items,
    required this.porRevisar,
  });
  ClienteCorto? cliente;
  final String clienteComo;
  final List<ClienteCorto> candidatos;

  /// persona_contacto, correo_contacto, telefono_contacto, asunto_servicio, proyecto_asociado, referencia.
  final Map<String, String> campos;
  final List<ItemCotizacion> items;
  final List<String> porRevisar;

  static const nombres = {
    'persona_contacto': 'Persona de contacto',
    'correo_contacto': 'Correo de contacto',
    'telefono_contacto': 'Teléfono',
    'asunto_servicio': 'Asunto del servicio',
    'proyecto_asociado': 'Proyecto',
    'referencia': 'Referencia (SOL-…)',
  };

  factory PropuestaCotizacion.json(Map<String, dynamic> j) => PropuestaCotizacion(
    cliente: j['cliente'] == null ? null : ClienteCorto.json(j['cliente'] as Map<String, dynamic>),
    clienteComo: _txt(j['cliente_como']),
    candidatos: _lista(j['candidatos'], ClienteCorto.json),
    campos: {for (final k in nombres.keys) k: _txt(j[k])},
    items: _lista(j['items'], ItemCotizacion.json),
    porRevisar: (j['por_revisar'] as List? ?? const []).cast<String>(),
  );
}

class CotizacionCorta {
  const CotizacionCorta({
    required this.id,
    required this.numero,
    required this.cliente,
    required this.asunto,
    required this.estado,
  });
  final int id;
  final String numero, cliente, asunto, estado;
  factory CotizacionCorta.json(Map<String, dynamic> j) => CotizacionCorta(
    id: j['id'] as int,
    numero: _txt(j['numero']),
    cliente: _txt(j['cliente']),
    asunto: _txt(j['asunto']),
    estado: _txt(j['estado']),
  );
}

class FichaContacto {
  const FichaContacto({
    required this.correo,
    required this.nombre,
    required this.cliente,
    required this.total,
    required this.cotizaciones,
    required this.historial,
  });
  final String correo, nombre;
  final String? cliente;
  final int total;
  final List<({int id, String numero, String estado, String url})> cotizaciones;
  final List<ResultadoBusqueda> historial;
  factory FichaContacto.json(Map<String, dynamic> j) => FichaContacto(
    correo: _txt(j['correo']),
    nombre: _txt(j['nombre']),
    cliente: j['cliente'] as String?,
    total: (j['total'] as int?) ?? 0,
    cotizaciones: [
      for (final c in (j['cotizaciones'] as List? ?? const []).cast<Map<String, dynamic>>())
        (id: c['id'] as int, numero: _txt(c['numero']), estado: _txt(c['estado']), url: _txt(c['url'])),
    ],
    historial: [
      for (final m in (j['historial'] as List? ?? const []).cast<Map<String, dynamic>>())
        ResultadoBusqueda(
          mensajeId: m['mensaje_id'] as int,
          hiloId: m['hilo_id'] as int,
          cuenta: _txt(m['cuenta']),
          carpeta: _txt(m['carpeta']),
          de: Persona.json(m['de'] as Map<String, dynamic>),
          asunto: _txt(m['asunto']),
          extracto: '',
          fecha: _fecha(m['fecha']),
          leido: true,
          adjuntos: false,
        ),
    ],
  );
}

class Contacto {
  const Contacto({required this.correo, required this.nombre, required this.detalle});
  final String correo;
  final String nombre;
  final String detalle;
  factory Contacto.json(Map<String, dynamic> j) =>
      Contacto(correo: j['correo'] as String, nombre: (j['nombre'] as String?) ?? '', detalle: (j['detalle'] as String?) ?? '');
}

class ResultadoBusqueda {
  const ResultadoBusqueda({
    required this.mensajeId,
    required this.hiloId,
    required this.cuenta,
    required this.carpeta,
    required this.de,
    required this.asunto,
    required this.extracto,
    required this.fecha,
    required this.leido,
    required this.adjuntos,
  });
  final int mensajeId;
  final int hiloId;
  final String cuenta;
  final String carpeta;
  final Persona de;
  final String asunto;
  final String extracto;
  final DateTime fecha;
  final bool leido;
  final bool adjuntos;

  factory ResultadoBusqueda.json(Map<String, dynamic> j) => ResultadoBusqueda(
    mensajeId: j['mensaje_id'] as int,
    hiloId: j['hilo_id'] as int,
    cuenta: j['cuenta'] as String,
    carpeta: j['carpeta'] as String,
    de: Persona.json(j['de'] as Map<String, dynamic>),
    asunto: (j['asunto'] as String?) ?? '',
    extracto: (j['extracto'] as String?) ?? '',
    fecha: _fecha(j['fecha']),
    leido: j['leido'] as bool,
    adjuntos: j['adjuntos'] as bool,
  );
}

class Usuario {
  const Usuario({
    required this.id,
    required this.username,
    required this.nombreCompleto,
    required this.email,
    required this.debeCambiarClave,
    required this.permisos,
    this.trabajadorId,
    this.esSuperusuario = false,
  });
  final int id;
  final String username;
  final String nombreCompleto;
  final String email;
  final bool debeCambiarClave;
  final List<String> permisos;

  /// Su ficha de trabajador (para no invitarse a sí mismo en la agenda).
  final int? trabajadorId;
  final bool esSuperusuario;

  /// El superusuario puede todo (como en el servidor), aunque su lista de permisos no traiga el código.
  bool puede(String permiso) => esSuperusuario || permisos.contains(permiso);

  factory Usuario.json(Map<String, dynamic> j) => Usuario(
    id: j['id'] as int,
    username: j['username'] as String,
    nombreCompleto: (j['nombre_completo'] as String?) ?? '',
    email: (j['email'] as String?) ?? '',
    debeCambiarClave: (j['debe_cambiar_clave'] as bool?) ?? false,
    permisos: (j['permisos'] as List? ?? const []).cast<String>(),
    trabajadorId: j['trabajador_id'] as int?,
    esSuperusuario: j['es_superusuario'] == true,
  );
}
