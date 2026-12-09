/// Dashboard del laboratorio (GET lims/dashboard/, api/dashboard.py): las mismas cifras de la web.
library;

int _i(Object? v) => (v as num?)?.toInt() ?? 0;
int? _n(Object? v) => (v as num?)?.toInt();
List<int> _lista(Object? v) => (v as List? ?? const []).map(_i).toList();
List<Map<String, dynamic>> _filas(Object? v) => (v as List? ?? const []).cast<Map<String, dynamic>>();

class OpcionPeriodo {
  const OpcionPeriodo(this.clave, this.etiqueta);
  final String clave, etiqueta;
}

class MesCotizaciones {
  const MesCotizaciones({
    required this.etiqueta,
    required this.etiquetaLarga,
    required this.aceptadas,
    required this.enGestion,
    required this.perdidas,
  });
  final String etiqueta, etiquetaLarga;
  final int aceptadas, enGestion, perdidas;
  int get total => aceptadas + enGestion + perdidas;
}

class Cantidad {
  const Cantidad(this.clave, this.etiqueta, this.cantidad, {this.etiquetaLarga = ''});
  final String clave, etiqueta, etiquetaLarga;
  final int cantidad;
}

class Vencida {
  const Vencida(this.codigo, this.diasAtraso);
  final String codigo;
  final int diasAtraso;
}

class Dashboard {
  const Dashboard({
    required this.periodo,
    required this.desde,
    required this.hasta,
    required this.opciones,
    required this.clientesTotal,
    required this.clientesNuevos,
    required this.clientesPorMes,
    required this.comercialConDatos,
    required this.emitidas,
    required this.diferencia,
    required this.tendencia,
    required this.enviadas,
    required this.aceptadas,
    required this.tasaAceptacion,
    required this.pctEnviadas,
    required this.pctAceptadasDeEnviadas,
    required this.tasaPorMes,
    required this.emitidasPorMes,
    required this.porMes,
    required this.solicitudesTotal,
    required this.segmentos,
    required this.vencidasTotal,
    required this.vencidas,
    required this.ensayosSemanaTotal,
    required this.ensayosSemana,
    required this.proyectosTotal,
    required this.etapas,
    required this.informesPorEnviar,
    required this.informesEmitidos,
    required this.informesPorMes,
  });

  final String periodo;
  final DateTime desde, hasta;
  final List<OpcionPeriodo> opciones;
  final int clientesTotal, clientesNuevos;
  final List<int> clientesPorMes;
  final bool comercialConDatos;
  final int emitidas, diferencia, enviadas, aceptadas;

  /// 'sube', 'baja' o 'igual' frente al periodo anterior.
  final String tendencia;

  /// null si nada se decidió: se muestra «—», no 0 % (RN-03).
  final int? tasaAceptacion, pctEnviadas, pctAceptadasDeEnviadas;
  final List<int?> tasaPorMes;
  final List<int> emitidasPorMes;
  final List<MesCotizaciones> porMes;
  final int solicitudesTotal;
  final List<Cantidad> segmentos;
  final int vencidasTotal;
  final List<Vencida> vencidas;
  final int ensayosSemanaTotal;
  final List<Cantidad> ensayosSemana;
  final int proyectosTotal;
  final List<Cantidad> etapas;
  final int informesPorEnviar, informesEmitidos;
  final List<int> informesPorMes;

  factory Dashboard.json(Map<String, dynamic> j) {
    final p = j['periodo'] as Map<String, dynamic>;
    final cli = j['clientes'] as Map<String, dynamic>;
    final com = j['comercial'] as Map<String, dynamic>;
    final lab = j['laboratorio'] as Map<String, dynamic>;
    final pro = j['proyectos'] as Map<String, dynamic>;
    final inf = j['informes'] as Map<String, dynamic>;
    return Dashboard(
      periodo: p['clave'] as String,
      desde: DateTime.parse(p['desde'] as String),
      hasta: DateTime.parse(p['hasta'] as String),
      opciones: _filas(p['opciones']).map((o) => OpcionPeriodo(o['clave'] as String, o['etiqueta'] as String)).toList(),
      clientesTotal: _i(cli['total']),
      clientesNuevos: _i(cli['nuevos_periodo']),
      clientesPorMes: _lista(cli['nuevos_por_mes']),
      comercialConDatos: com['tiene_datos'] == true,
      emitidas: _i(com['emitidas']),
      diferencia: _i(com['diferencia']),
      tendencia: (com['tendencia'] as String?) ?? 'igual',
      enviadas: _i(com['enviadas']),
      aceptadas: _i(com['aceptadas']),
      tasaAceptacion: _n(com['tasa_aceptacion']),
      pctEnviadas: _n(com['pct_enviadas']),
      pctAceptadasDeEnviadas: _n(com['pct_aceptadas_de_enviadas']),
      tasaPorMes: (com['tasa_por_mes'] as List? ?? const []).map(_n).toList(),
      emitidasPorMes: _lista(com['emitidas_por_mes']),
      porMes: _filas(com['por_mes'])
          .map(
            (m) => MesCotizaciones(
              etiqueta: m['etiqueta'] as String,
              etiquetaLarga: (m['etiqueta_larga'] as String?) ?? '',
              aceptadas: _i(m['aceptadas']),
              enGestion: _i(m['en_gestion']),
              perdidas: _i(m['perdidas']),
            ),
          )
          .toList(),
      solicitudesTotal: _i(lab['solicitudes_total']),
      segmentos: _filas(lab['segmentos'])
          .map((s) => Cantidad(s['clave'] as String, s['etiqueta'] as String, _i(s['cantidad'])))
          .toList(),
      vencidasTotal: _i(lab['vencidas_total']),
      vencidas: _filas(lab['vencidas']).map((v) => Vencida(v['codigo'] as String, _i(v['dias_atraso']))).toList(),
      ensayosSemanaTotal: _i(lab['ensayos_semana_total']),
      ensayosSemana: _filas(lab['ensayos_semana'])
          .map(
            (s) =>
                Cantidad('', s['etiqueta'] as String, _i(s['cantidad']), etiquetaLarga: (s['etiqueta_larga'] as String?) ?? ''),
          )
          .toList(),
      proyectosTotal: _i(pro['total']),
      etapas: _filas(pro['etapas'])
          .map((e) => Cantidad(e['clave'] as String, e['etiqueta'] as String, _i(e['cantidad'])))
          .toList(),
      informesPorEnviar: _i(inf['por_enviar']),
      informesEmitidos: _i(inf['emitidos_periodo']),
      informesPorMes: _lista(inf['emitidos_por_mes']),
    );
  }
}
