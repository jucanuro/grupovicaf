/// Recepciones de muestras (api/muestras.py): la app solo pinta lo que manda el servidor.
library;

int _i(Object? v) => (v as num?)?.toInt() ?? 0;
DateTime? _f(Object? v) => v == null ? null : DateTime.parse(v as String).toLocal();

class ProyectoCorto {
  const ProyectoCorto(this.id, this.codigo, this.nombre);
  final int id;
  final String codigo, nombre;
  static ProyectoCorto? json(Object? j) {
    if (j is! Map<String, dynamic>) return null;
    return ProyectoCorto(_i(j['id']), (j['codigo'] as String?) ?? '', (j['nombre'] as String?) ?? '');
  }
}

/// Fila de la lista de recepciones.
class FilaRecepcion {
  const FilaRecepcion({
    required this.id,
    required this.numero,
    required this.fecha,
    required this.cliente,
    required this.cotizacion,
    required this.procedencia,
    required this.responsableCliente,
    required this.muestras,
    required this.estado,
    required this.estadoVisible,
    this.proyecto,
  });
  final int id, muestras;
  final String numero, cliente, cotizacion, procedencia, responsableCliente, estado, estadoVisible;
  final DateTime fecha;
  final ProyectoCorto? proyecto;

  factory FilaRecepcion.json(Map<String, dynamic> j) => FilaRecepcion(
    id: _i(j['id']),
    numero: (j['numero'] as String?) ?? '',
    fecha: _f(j['fecha_recepcion'])!,
    cliente: (j['cliente'] as String?) ?? '',
    cotizacion: (j['cotizacion'] as String?) ?? '',
    procedencia: (j['procedencia'] as String?) ?? '',
    responsableCliente: (j['responsable_cliente'] as String?) ?? '',
    muestras: _i(j['muestras']),
    estado: (j['estado'] as String?) ?? 'sin_solicitud',
    estadoVisible: (j['estado_visible'] as String?) ?? '',
    proyecto: ProyectoCorto.json(j['proyecto']),
  );
}

class PaginaRecepciones {
  const PaginaRecepciones({
    required this.pagina,
    required this.total,
    required this.hayMas,
    required this.puedeCrear,
    required this.filas,
  });
  final int pagina, total;
  final bool hayMas, puedeCrear;
  final List<FilaRecepcion> filas;

  factory PaginaRecepciones.json(Map<String, dynamic> j) => PaginaRecepciones(
    pagina: _i(j['pagina']),
    total: _i(j['total']),
    hayMas: j['hay_mas'] == true,
    puedeCrear: j['puede_crear'] == true,
    filas: (j['resultados'] as List).map((e) => FilaRecepcion.json(e as Map<String, dynamic>)).toList(),
  );
}

class Muestra {
  const Muestra({
    required this.id,
    required this.item,
    required this.codigo,
    required this.tipo,
    required this.sigla,
    required this.cantidad,
    required this.unidad,
    required this.masa,
    required this.descripcion,
    required this.observaciones,
    required this.estado,
    required this.estadoVisible,
  });
  final int id, item, cantidad;
  final String codigo, tipo, sigla, unidad, masa, descripcion, observaciones, estado, estadoVisible;

  factory Muestra.json(Map<String, dynamic> j) {
    final tipo = j['tipo'] as Map<String, dynamic>;
    final unidad = j['unidad'] as Map<String, dynamic>?;
    return Muestra(
      id: _i(j['id']),
      item: _i(j['item']),
      codigo: (j['codigo_laboratorio'] as String?) ?? '',
      tipo: (tipo['nombre'] as String?) ?? '',
      sigla: (tipo['sigla'] as String?) ?? '',
      cantidad: _i(j['cantidad']),
      unidad: (unidad?['codigo'] as String?) ?? '',
      masa: (j['masa'] as String?) ?? '0',
      descripcion: (j['descripcion'] as String?) ?? '',
      observaciones: (j['observaciones'] as String?) ?? '',
      estado: (j['estado'] as String?) ?? 'sin_solicitud',
      estadoVisible: (j['estado_visible'] as String?) ?? '',
    );
  }
}

class Recepcion {
  const Recepcion({
    required this.fila,
    required this.telefono,
    required this.responsableRecepcion,
    required this.muestras,
    required this.puedeEditar,
    this.fechaMuestreo,
  });
  final FilaRecepcion fila;
  final String telefono, responsableRecepcion;
  final DateTime? fechaMuestreo;
  final List<Muestra> muestras;
  final bool puedeEditar;

  factory Recepcion.json(Map<String, dynamic> j) {
    final muestras = (j['muestras'] as List).map((e) => Muestra.json(e as Map<String, dynamic>)).toList();
    return Recepcion(
      fila: FilaRecepcion.json({...j, 'muestras': muestras.length}),
      telefono: (j['telefono'] as String?) ?? '',
      responsableRecepcion: (j['responsable_recepcion'] as String?) ?? '',
      fechaMuestreo: j['fecha_muestreo'] == null ? null : DateTime.parse(j['fecha_muestreo'] as String),
      muestras: muestras,
      puedeEditar: j['puede_editar'] == true,
    );
  }
}

class Opcion2 {
  const Opcion2(this.id, this.texto, {this.detalle = '', this.prefijo = '', this.siguiente = 1});
  final int id;
  final String texto, detalle;

  /// Solo en tipos de muestra: prefijo del ID de laboratorio (V-M-AAAA-SIGLA-) y el número que sigue.
  final String prefijo;
  final int siguiente;

  /// ID de laboratorio que tendrá la muestra número [n] (1 = la próxima) de este tipo.
  String idLaboratorio(int n) => '$prefijo${(siguiente + n - 1).toString().padLeft(4, '0')}';

  factory Opcion2.tipo(Map<String, dynamic> j) => Opcion2(
    _i(j['id']),
    '${j['nombre']}',
    detalle: '${j['sigla']}',
    prefijo: (j['prefijo'] as String?) ?? '',
    siguiente: j['siguiente'] == null ? 1 : _i(j['siguiente']),
  );
}

class CatalogosMuestras {
  const CatalogosMuestras(this.tipos, this.unidades);
  final List<Opcion2> tipos, unidades;

  factory CatalogosMuestras.json(Map<String, dynamic> j) => CatalogosMuestras(
    (j['tipos'] as List).map((e) => Opcion2.tipo(e as Map<String, dynamic>)).toList(),
    (j['unidades'] as List).map((e) => Opcion2(_i(e['id']), '${e['codigo']}', detalle: '${e['nombre']}')).toList(),
  );
}

class ProyectoRecepcion {
  const ProyectoRecepcion({
    required this.id,
    required this.codigo,
    required this.nombre,
    required this.cliente,
    required this.cotizacion,
    required this.muestras,
  });
  final int id, muestras;
  final String codigo, nombre, cliente, cotizacion;

  factory ProyectoRecepcion.json(Map<String, dynamic> j) => ProyectoRecepcion(
    id: _i(j['id']),
    codigo: (j['codigo'] as String?) ?? '',
    nombre: (j['nombre'] as String?) ?? '',
    cliente: (j['cliente'] as String?) ?? '',
    cotizacion: (j['cotizacion'] as String?) ?? '',
    muestras: _i(j['muestras']),
  );
}

/// Muestra que se está registrando (aún no guardada).
class NuevaMuestra {
  NuevaMuestra({
    required this.tipo,
    required this.cantidad,
    required this.masa,
    this.unidad,
    this.descripcion = '',
    this.observaciones = '',
  });
  Opcion2 tipo;
  Opcion2? unidad;
  int cantidad;
  String masa, descripcion, observaciones;

  NuevaMuestra copia() => NuevaMuestra(
    tipo: tipo,
    unidad: unidad,
    cantidad: cantidad,
    masa: masa,
    descripcion: descripcion,
    observaciones: observaciones,
  );

  Map<String, dynamic> json() => {
    'tipo_muestra_id': tipo.id,
    'cantidad': cantidad,
    'unidad_medida_id': unidad?.id,
    'masa': masa.replaceAll(',', '.'),
    'descripcion': descripcion,
    'observaciones': observaciones,
  };
}
