/// Modelos del correo, tal como los devuelve la API v1 (docs/api/openapi-v1.yaml).
library;

DateTime _fecha(Object? v) => DateTime.parse(v as String).toLocal();
List<T> _lista<T>(Object? v, T Function(Map<String, dynamic>) f) =>
    (v as List? ?? const []).map((e) => f(e as Map<String, dynamic>)).toList();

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

class Asignacion {
  const Asignacion({required this.asignadoA, required this.estado});
  final UsuarioCorto asignadoA;
  final String estado;
  bool get atendido => estado == 'atendido';

  static Asignacion? json(Object? j) {
    if (j == null) return null;
    final m = j as Map<String, dynamic>;
    return Asignacion(asignadoA: UsuarioCorto.json(m['asignado_a'] as Map<String, dynamic>), estado: m['estado'] as String);
  }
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
  });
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

  FilaHilo leida() => FilaHilo(
        id: id,
        asunto: asunto,
        de: de,
        para: para,
        extracto: extracto,
        fecha: fecha,
        mensajes: mensajes,
        noLeido: false,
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
  });
  final int id;
  final String asunto;
  final String cuentaSlug;
  final String cuentaDireccion;
  final bool puedeGestionar;
  final Asignacion? asignacion;
  final List<UsuarioCorto> asignables;
  final List<Mensaje> mensajes;

  Hilo conAsignacion(Asignacion? a) => Hilo(
        id: id,
        asunto: asunto,
        cuentaSlug: cuentaSlug,
        cuentaDireccion: cuentaDireccion,
        puedeGestionar: puedeGestionar,
        asignacion: a,
        asignables: asignables,
        mensajes: mensajes,
      );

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
      );
}

class Contacto {
  const Contacto({required this.correo, required this.nombre, required this.detalle});
  final String correo;
  final String nombre;
  final String detalle;
  factory Contacto.json(Map<String, dynamic> j) => Contacto(
        correo: j['correo'] as String,
        nombre: (j['nombre'] as String?) ?? '',
        detalle: (j['detalle'] as String?) ?? '',
      );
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
  });
  final int id;
  final String username;
  final String nombreCompleto;
  final String email;
  final bool debeCambiarClave;
  final List<String> permisos;

  bool puede(String permiso) => permisos.contains(permiso);

  factory Usuario.json(Map<String, dynamic> j) => Usuario(
        id: j['id'] as int,
        username: j['username'] as String,
        nombreCompleto: (j['nombre_completo'] as String?) ?? '',
        email: (j['email'] as String?) ?? '',
        debeCambiarClave: (j['debe_cambiar_clave'] as bool?) ?? false,
        permisos: (j['permisos'] as List? ?? const []).cast<String>(),
      );
}
