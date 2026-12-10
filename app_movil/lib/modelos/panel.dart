/// Panel de proyectos (api/panel.py): el proyecto nace de una cotización aprobada y de él cuelgan
/// las muestras, los ensayos y los informes. La app solo pinta lo que manda el servidor.
library;

int _i(Object? v) => (v as num?)?.toInt() ?? 0;

class CotizacionCorta {
  const CotizacionCorta(this.id, this.numero, this.estado, this.estadoVisible);
  final int id;
  final String numero, estado, estadoVisible;

  static CotizacionCorta? json(Object? j) {
    if (j is! Map<String, dynamic>) return null;
    return CotizacionCorta(
      _i(j['id']),
      (j['numero'] as String?) ?? '',
      (j['estado'] as String?) ?? '',
      (j['estado_visible'] as String?) ?? '',
    );
  }
}

/// Una etapa del avance por muestra: por_ingresar, recibida, en_ensayo o informe.
class EtapaProyecto {
  const EtapaProyecto(this.clave, this.etiqueta, this.cantidad, this.permitido);
  final String clave, etiqueta;
  final int cantidad;
  final bool permitido;
}

/// La acción más urgente del proyecto (la misma que el botón del panel de escritorio).
class AccionProyecto {
  const AccionProyecto(this.tipo, this.texto, {required this.permitido, required this.enApp});
  final String tipo, texto;
  final bool permitido, enApp;
}

class AvanceProyecto {
  const AvanceProyecto({
    required this.sinCotizacion,
    required this.porcentaje,
    required this.total,
    required this.registradas,
    required this.completo,
    required this.etapas,
    this.accion,
  });
  final bool sinCotizacion, completo;
  final int porcentaje, total, registradas;
  final List<EtapaProyecto> etapas;
  final AccionProyecto? accion;

  factory AvanceProyecto.json(Map<String, dynamic> j) {
    final a = j['accion'] as Map<String, dynamic>?;
    return AvanceProyecto(
      sinCotizacion: j['sin_cotizacion'] == true,
      porcentaje: _i(j['porcentaje']),
      total: _i(j['total']),
      registradas: _i(j['registradas']),
      completo: j['completo'] == true,
      etapas: [
        for (final e in (j['etapas'] as List? ?? const []))
          EtapaProyecto(
            (e['clave'] as String?) ?? '',
            (e['etiqueta'] as String?) ?? '',
            _i(e['cantidad']),
            e['permitido'] == true,
          ),
      ],
      accion: a == null
          ? null
          : AccionProyecto(
              (a['tipo'] as String?) ?? '',
              (a['texto'] as String?) ?? '',
              permitido: a['permitido'] == true,
              enApp: a['en_app'] == true,
            ),
    );
  }

  EtapaProyecto? etapa(String clave) {
    for (final e in etapas) {
      if (e.clave == clave) return e;
    }
    return null;
  }
}

class ProyectoPanel {
  const ProyectoPanel({
    required this.id,
    required this.codigo,
    required this.nombre,
    required this.cliente,
    required this.estadoVisible,
    required this.pestana,
    required this.avance,
    this.cotizacion,
    this.descripcion = '',
    this.puedeRegistrarMuestras = false,
    this.puedeVerMuestras = false,
    this.muestrasPrevistas = 0,
    this.puedeAutorizarMuestras = false,
    this.puedeVerEnsayos = false,
    this.puedeAsignarEnsayos = false,
  });
  final int id;
  final String codigo, nombre, cliente, estadoVisible, pestana, descripcion;
  final CotizacionCorta? cotizacion;
  final AvanceProyecto avance;
  final bool puedeRegistrarMuestras, puedeVerMuestras, puedeAutorizarMuestras, puedeVerEnsayos, puedeAsignarEnsayos;
  final int muestrasPrevistas;

  factory ProyectoPanel.json(Map<String, dynamic> j) => ProyectoPanel(
    id: _i(j['id']),
    codigo: (j['codigo'] as String?) ?? '',
    nombre: (j['nombre'] as String?) ?? '',
    cliente: (j['cliente'] as String?) ?? '',
    estadoVisible: (j['estado_visible'] as String?) ?? '',
    pestana: (j['pestana'] as String?) ?? 'muestras',
    cotizacion: CotizacionCorta.json(j['cotizacion']),
    avance: AvanceProyecto.json(j['avance'] as Map<String, dynamic>),
    descripcion: (j['descripcion'] as String?) ?? '',
    puedeRegistrarMuestras: j['puede_registrar_muestras'] == true,
    puedeVerMuestras: j['puede_ver_muestras'] == true,
    muestrasPrevistas: _i(j['muestras_previstas']),
    puedeAutorizarMuestras: j['puede_autorizar_muestras'] == true,
    puedeVerEnsayos: j['puede_ver_ensayos'] == true,
    puedeAsignarEnsayos: j['puede_asignar_ensayos'] == true,
  );
}

class Pestana {
  const Pestana(this.clave, this.etiqueta, this.cantidad);
  final String clave, etiqueta;
  final int cantidad;
}

class PaginaPanel {
  const PaginaPanel({
    required this.pagina,
    required this.total,
    required this.hayMas,
    required this.periodo,
    required this.pestanas,
    required this.filas,
  });
  final int pagina, total;
  final bool hayMas;
  final String periodo;
  final List<Pestana> pestanas;
  final List<ProyectoPanel> filas;

  factory PaginaPanel.json(Map<String, dynamic> j) => PaginaPanel(
    pagina: _i(j['pagina']),
    total: _i(j['total']),
    hayMas: j['hay_mas'] == true,
    periodo: ((j['periodo'] as Map<String, dynamic>?)?['clave'] as String?) ?? 'hoy',
    pestanas: [
      for (final t in (j['pestanas'] as List? ?? const []))
        Pestana((t['clave'] as String?) ?? '', (t['etiqueta'] as String?) ?? '', _i(t['cantidad'])),
    ],
    filas: (j['resultados'] as List).map((e) => ProyectoPanel.json(e as Map<String, dynamic>)).toList(),
  );
}
