/// Programa del día, hoja del cliente, «Medir y pesar todas» y Mis ensayos (api/programa.py).
/// La app solo pinta lo que manda el servidor: las reglas son las de escritorio.
library;

int _i(Object? v) => (v as num?)?.toInt() ?? 0;
String _s(Object? v) => (v as String?) ?? '';
DateTime? _d(Object? v) => v == null ? null : DateTime.tryParse(v as String);

class GrupoPrograma {
  const GrupoPrograma({
    required this.clienteId,
    required this.nombre,
    required this.solicitudes,
    required this.total,
    required this.rotas,
    required this.medidas,
    required this.atrasadas,
    required this.edades,
    required this.porcentaje,
  });
  final int clienteId, total, rotas, medidas, atrasadas, porcentaje;
  final String nombre;
  final List<String> solicitudes;
  final List<int> edades;
}

class SinFecha {
  const SinFecha(this.muestra, this.solicitud);
  final String muestra, solicitud;
}

class ProgramaDia {
  const ProgramaDia({
    required this.fecha,
    required this.hoy,
    required this.esHoy,
    required this.total,
    required this.rotas,
    required this.atrasadas,
    required this.grupos,
    required this.sinFecha,
    required this.sinFechaTotal,
    required this.puedeRegistrar,
  });
  final DateTime fecha, hoy;
  final bool esHoy, puedeRegistrar;
  final int total, rotas, atrasadas, sinFechaTotal;
  final List<GrupoPrograma> grupos;
  final List<SinFecha> sinFecha;

  factory ProgramaDia.json(Map<String, dynamic> j) => ProgramaDia(
    fecha: _d(j['fecha'])!,
    hoy: _d(j['hoy'])!,
    esHoy: j['es_hoy'] == true,
    total: _i(j['total']),
    rotas: _i(j['rotas']),
    atrasadas: _i(j['atrasadas']),
    grupos: [
      for (final g in (j['grupos'] as List? ?? const []))
        GrupoPrograma(
          clienteId: _i(g['cliente_id']),
          nombre: _s(g['nombre']),
          solicitudes: [for (final s in (g['solicitudes'] as List? ?? const [])) '$s'],
          total: _i(g['total']),
          rotas: _i(g['rotas']),
          medidas: _i(g['medidas']),
          atrasadas: _i(g['atrasadas']),
          edades: [for (final e in (g['edades'] as List? ?? const [])) _i(e)],
          porcentaje: _i(g['porcentaje']),
        ),
    ],
    sinFecha: [for (final s in (j['sin_fecha'] as List? ?? const [])) SinFecha(_s(s['muestra']), _s(s['solicitud']))],
    sinFechaTotal: _i(j['sin_fecha_total']),
    puedeRegistrar: j['puede_registrar'] == true,
  );
}

/// Estados de la probeta en el programa (proyectos/programa.py).
const estadosProbeta = ['por_medir', 'medida', 'en_registro', 'terminada', 'devuelta'];

class LineaHoja {
  const LineaHoja({
    required this.id,
    required this.codigo,
    required this.codigoCliente,
    required this.elemento,
    required this.solicitud,
    required this.tecnico,
    required this.estado,
    required this.estadoTexto,
    required this.atrasada,
    this.fcDiseno,
    this.moldeo,
    this.edadDias,
    this.prevista,
  });
  final int id;
  final String codigo, codigoCliente, elemento, solicitud, tecnico, estado, estadoTexto;
  final String? fcDiseno;
  final DateTime? moldeo, prevista;
  final int? edadDias;
  final bool atrasada;
}

class SesionAbierta {
  const SesionAbierta({required this.fecha, this.temperatura, this.humedad, this.terminadas = 0, this.equipos = const []});
  final DateTime? fecha;
  final String? temperatura, humedad;
  final int terminadas;
  final List<String> equipos;

  static SesionAbierta? json(Object? j) {
    if (j is! Map<String, dynamic>) return null;
    return SesionAbierta(
      fecha: _d(j['fecha']),
      temperatura: j['temperatura_inicial'] as String?,
      humedad: j['humedad_inicial'] as String?,
      terminadas: _i(j['terminadas']),
      equipos: [for (final e in (j['equipos'] as List? ?? const [])) '$e'],
    );
  }
}

class SesionTecnico {
  const SesionTecnico(this.tecnico, this.propia, this.sesion);
  final String tecnico;
  final bool propia;
  final SesionAbierta? sesion;
}

class RevisionSolicitud {
  const RevisionSolicitud(this.codigo, this.estado, this.estadoVisible, this.informe);
  final String codigo, estado, estadoVisible;
  final String? informe;
}

class HojaCliente {
  const HojaCliente({
    required this.fecha,
    required this.clienteId,
    required this.nombre,
    required this.total,
    required this.rotas,
    required this.solicitudes,
    required this.pendientes,
    required this.porMedir,
    required this.lineas,
    required this.sesiones,
    required this.revision,
    required this.puedeRegistrar,
    required this.veTodos,
  });
  final DateTime fecha;
  final int clienteId, total, rotas, pendientes, porMedir;
  final String nombre;
  final List<String> solicitudes;
  final List<LineaHoja> lineas;
  final List<SesionTecnico> sesiones;
  final List<RevisionSolicitud> revision;
  final bool puedeRegistrar, veTodos;

  factory HojaCliente.json(Map<String, dynamic> j) => HojaCliente(
    fecha: _d(j['fecha'])!,
    clienteId: _i(j['cliente_id']),
    nombre: _s(j['nombre']),
    total: _i(j['total']),
    rotas: _i(j['rotas']),
    solicitudes: [for (final s in (j['solicitudes'] as List? ?? const [])) '$s'],
    pendientes: _i(j['pendientes']),
    porMedir: _i(j['por_medir']),
    lineas: [
      for (final l in (j['lineas'] as List? ?? const []))
        LineaHoja(
          id: _i(l['id']),
          codigo: _s(l['codigo']),
          codigoCliente: _s(l['codigo_cliente']),
          elemento: _s(l['elemento']),
          fcDiseno: l['fc_diseno'] as String?,
          moldeo: _d(l['moldeo']),
          edadDias: l['edad_dias'] == null ? null : _i(l['edad_dias']),
          atrasada: l['atrasada'] == true,
          prevista: _d(l['prevista']),
          solicitud: _s(l['solicitud']),
          tecnico: _s(l['tecnico']),
          estado: _s(l['estado']),
          estadoTexto: _s(l['estado_texto']),
        ),
    ],
    sesiones: [
      for (final s in (j['sesiones'] as List? ?? const []))
        SesionTecnico(_s(s['tecnico']), s['propia'] == true, SesionAbierta.json(s['sesion'])),
    ],
    revision: [
      for (final r in (j['revision'] as List? ?? const []))
        RevisionSolicitud(_s(r['codigo']), _s(r['estado']), _s(r['estado_visible']), r['informe'] as String?),
    ],
    puedeRegistrar: j['puede_registrar'] == true,
    veTodos: j['ve_todos'] == true,
  );
}

// ---------------------------------------------------------------- Medir y pesar todas

class CampoMedida {
  const CampoMedida(this.campo, this.etiqueta);
  final String campo, etiqueta;
}

class FilaMedidas {
  FilaMedidas({required this.id, required this.codigo, required this.terminado, required this.valores});
  final int id;
  final String codigo;
  final bool terminado;
  final Map<String, String> valores;
}

class Medidas {
  const Medidas({required this.titulo, required this.fechaEnsayo, required this.hoy, required this.campos, required this.filas});
  final String titulo;
  final DateTime fechaEnsayo, hoy;
  final List<CampoMedida> campos;
  final List<FilaMedidas> filas;

  factory Medidas.json(Map<String, dynamic> j) => Medidas(
    titulo: _s(j['titulo']),
    fechaEnsayo: _d(j['fecha_ensayo'])!,
    hoy: _d(j['hoy'])!,
    campos: [for (final c in (j['campos'] as List? ?? const [])) CampoMedida(_s(c['campo']), _s(c['etiqueta']))],
    filas: [
      for (final f in (j['filas'] as List? ?? const []))
        FilaMedidas(
          id: _i(f['id']),
          codigo: _s(f['codigo']),
          terminado: f['terminado'] == true,
          valores: {
            for (final e in ((f['valores'] as Map<String, dynamic>?) ?? const {}).entries) e.key: (e.value as String?) ?? '',
          },
        ),
    ],
  );
}

class ResultadoMedidas {
  const ResultadoMedidas({
    required this.ok,
    required this.hora,
    required this.guardadas,
    required this.omitidos,
    required this.errores,
  });
  final bool ok;
  final String hora;
  final int guardadas;
  final List<String> omitidos, errores;

  factory ResultadoMedidas.json(Map<String, dynamic> j) => ResultadoMedidas(
    ok: j['ok'] == true,
    hora: _s(j['hora']),
    guardadas: _i(j['guardadas']),
    omitidos: [for (final o in (j['omitidos'] as List? ?? const [])) '$o'],
    errores: [for (final o in (j['errores'] as List? ?? const [])) '$o'],
  );
}

// ---------------------------------------------------------------- Mis ensayos

class FilaMiEnsayo {
  const FilaMiEnsayo({
    required this.id,
    required this.codigo,
    required this.plantilla,
    required this.ensayo,
    required this.solicitud,
    required this.norma,
    required this.fotos,
    required this.fotosTotal,
    required this.estado,
    required this.estadoTexto,
    this.entrega,
    this.grupo,
  });
  final int id, fotos, fotosTotal;
  final String codigo, plantilla, ensayo, solicitud, norma, estado, estadoTexto;
  final DateTime? entrega, grupo;
}

class MisEnsayos {
  const MisEnsayos({
    required this.vista,
    required this.hoy,
    required this.nPendientes,
    required this.nTerminados,
    required this.nEnCurso,
    required this.filas,
    required this.puedeAbrirSesion,
    this.sesion,
  });
  final String vista;
  final DateTime hoy;
  final int nPendientes, nTerminados, nEnCurso;
  final List<FilaMiEnsayo> filas;
  final SesionAbierta? sesion;
  final bool puedeAbrirSesion;

  factory MisEnsayos.json(Map<String, dynamic> j) => MisEnsayos(
    vista: _s(j['vista']),
    hoy: _d(j['hoy'])!,
    nPendientes: _i(j['n_pendientes']),
    nTerminados: _i(j['n_terminados']),
    nEnCurso: _i(j['n_en_curso']),
    filas: [
      for (final f in (j['resultados'] as List? ?? const []))
        FilaMiEnsayo(
          id: _i(f['id']),
          codigo: _s(f['codigo']),
          plantilla: _s(f['plantilla']),
          ensayo: _s(f['ensayo']),
          solicitud: _s(f['solicitud']),
          norma: _s(f['norma']),
          entrega: _d(f['entrega']),
          grupo: _d(f['grupo']),
          fotos: _i(f['fotos']),
          fotosTotal: _i(f['fotos_total']),
          estado: _s(f['estado']),
          estadoTexto: _s(f['estado_texto']),
        ),
    ],
    sesion: SesionAbierta.json(j['sesion']),
    puedeAbrirSesion: j['puede_abrir_sesion'] == true,
  );
}
