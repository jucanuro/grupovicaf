import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../modelos/panel.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'proyecto.dart';

/// Panel de proyectos (HU-APP-20): el mismo de escritorio. El proyecto nace de una cotización aprobada y de él
/// cuelgan muestras, ensayos, resultados e informes [Decisión Gerente 2026-12-09].
class PanelProyectos extends StatefulWidget {
  const PanelProyectos({super.key});

  @override
  State<PanelProyectos> createState() => _PanelProyectosState();
}

class _PanelProyectosState extends State<PanelProyectos> {
  final _buscar = TextEditingController();
  Timer? _espera;
  List<ProyectoPanel>? _filas;
  List<Pestana> _pestanas = const [];
  ApiError? _error;
  String _tab = 'todos';
  String _periodo = 'hoy'; // «Hoy» por defecto, como en escritorio
  int _pagina = 1, _total = 0;
  bool _hayMas = false, _cargandoMas = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_filas == null && _error == null) _cargar();
  }

  @override
  void dispose() {
    _espera?.cancel();
    _buscar.dispose();
    super.dispose();
  }

  Future<void> _cargar({bool mas = false}) async {
    setState(() {
      _error = null;
      if (mas) _cargandoMas = true;
    });
    try {
      final p = await context.lims.panel(q: _buscar.text.trim(), tab: _tab, periodo: _periodo, pagina: mas ? _pagina + 1 : 1);
      if (!mounted) return;
      setState(() {
        _filas = mas ? [...?_filas, ...p.filas] : p.filas;
        _pestanas = p.pestanas;
        _pagina = p.pagina;
        _total = p.total;
        _hayMas = p.hayMas;
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _cargandoMas = false);
    }
  }

  void _alEscribir(String _) {
    _espera?.cancel();
    _espera = Timer(const Duration(milliseconds: 350), _cargar);
  }

  void _cambiar({String? tab, String? periodo}) {
    setState(() {
      _tab = tab ?? _tab;
      _periodo = periodo ?? _periodo;
      _filas = null;
    });
    _cargar();
  }

  /// Filtros distintos del estado inicial (Hoy · Todos).
  int get _filtrosActivos => (_periodo == 'hoy' ? 0 : 1) + (_tab == 'todos' ? 0 : 1);

  String get _resumenFiltros {
    final t = _pestanas.where((x) => x.clave == _tab);
    return '${_periodo == 'hoy' ? 'Hoy' : 'Todas las fechas'} · ${t.isEmpty ? 'Todos' : t.first.etiqueta}';
  }

  Future<void> _abrirFiltros() async {
    final r = await showModalBottomSheet<(String, String)>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => _HojaFiltros(periodo: _periodo, tab: _tab, pestanas: _pestanas),
    );
    if (r != null && (r.$1 != _periodo || r.$2 != _tab)) _cambiar(periodo: r.$1, tab: r.$2);
  }

  Future<void> _abrir(ProyectoPanel p) async {
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => PantallaProyecto(id: p.id, inicial: p),
      ),
    );
    if (mounted) _cargar();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 4, 20, 10),
          child: Text(
            _filas == null
                ? 'Cotización → proyecto → muestras → ensayos → informe'
                : '$_total proyecto${_total == 1 ? '' : 's'}${_periodo == 'hoy' ? ' con movimiento hoy' : ''}',
            style: TextStyle(color: c.suave, fontSize: 13),
          ),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: Row(
            children: [
              Expanded(
                child: SearchBar(
                  controller: _buscar,
                  hintText: 'Proyecto, cliente u oferta…',
                  leading: const Icon(Icons.search_rounded),
                  elevation: const WidgetStatePropertyAll(0),
                  onChanged: _alEscribir,
                ),
              ),
              const SizedBox(width: 8),
              Badge(
                isLabelVisible: _filtrosActivos > 0,
                label: Text('$_filtrosActivos'),
                child: IconButton.filledTonal(
                  key: const Key('abrir-filtros'),
                  tooltip: 'Filtros',
                  icon: const Icon(Icons.tune_rounded),
                  onPressed: _abrirFiltros,
                ),
              ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 8, 20, 4),
          child: Text(
            _resumenFiltros,
            key: const Key('resumen-filtros'),
            style: TextStyle(color: c.suave, fontSize: 12.5),
          ),
        ),
        Expanded(child: _cuerpo()),
      ],
    );
  }

  Widget _cuerpo() {
    if (_error != null && _filas == null) {
      return Vacio(icono: Icons.cloud_off_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar);
    }
    final filas = _filas;
    if (filas == null) return const EsqueletoBandeja(filas: 5);
    if (filas.isEmpty) {
      return RefreshIndicator(
        onRefresh: _cargar,
        child: ListView(
          children: [
            const SizedBox(height: 40),
            Vacio(
              icono: Icons.folder_open_rounded,
              titulo: 'No hay proyectos',
              texto: _periodo == 'hoy'
                  ? 'Hoy no hubo movimiento. Toca «Hoy» para ver todas las fechas.'
                  : 'Prueba con otra búsqueda.',
            ),
          ],
        ),
      );
    }
    return RefreshIndicator(
      onRefresh: _cargar,
      child: ListView(
        key: const Key('lista-proyectos'),
        padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
        children: [
          for (final p in filas)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: TarjetaProyecto(p, alPulsar: () => _abrir(p)),
            ),
          if (_hayMas)
            Center(
              child: FilledButton.tonal(
                onPressed: _cargandoMas ? null : () => _cargar(mas: true),
                child: Text(_cargandoMas ? 'Cargando…' : 'Cargar más'),
              ),
            ),
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Center(
              child: Text('Mostrando ${filas.length} de $_total', style: TextStyle(fontSize: 12, color: context.col.suave)),
            ),
          ),
        ],
      ),
    );
  }
}

/// Color de cada etapa del avance por muestra.
Color colorEtapa(Colores c, String clave) => switch (clave) {
  'por_ingresar' => c.alerta,
  'recibida' => c.acento,
  'en_ensayo' => c.acento2,
  'informe' => c.ok,
  _ => c.suave,
};

class TarjetaProyecto extends StatelessWidget {
  const TarjetaProyecto(this.p, {super.key, required this.alPulsar});
  final ProyectoPanel p;
  final VoidCallback alPulsar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final av = p.avance;
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: alPulsar,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      p.cliente,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: c.texto),
                    ),
                  ),
                  const SizedBox(width: 8),
                  if (!av.sinCotizacion)
                    Text(
                      '${av.porcentaje}%',
                      style: TextStyle(fontWeight: FontWeight.w800, color: c.acento),
                    ),
                ],
              ),
              const SizedBox(height: 2),
              Text(
                [p.codigo, if (p.cotizacion != null) p.cotizacion!.numero].join(' · '),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 12.5, color: c.suave),
              ),
              const SizedBox(height: 10),
              if (av.sinCotizacion)
                Chip2('Sin cotización: vincúlala en escritorio', color: c.alerta, icono: Icons.link_off_rounded)
              else ...[
                ClipRRect(
                  borderRadius: BorderRadius.circular(99),
                  child: LinearProgressIndicator(value: av.porcentaje / 100, minHeight: 6),
                ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final e in av.etapas)
                      if (e.cantidad > 0) Chip2('${e.etiqueta} ${e.cantidad}', color: colorEtapa(c, e.clave)),
                  ],
                ),
                if (av.accion != null) ...[
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      Icon(Icons.arrow_circle_right_rounded, size: 18, color: av.accion!.permitido ? c.acento : c.suave),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Text(
                          av.accion!.texto,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                            color: av.accion!.permitido ? c.acento : c.suave,
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
              ],
            ],
          ),
        ),
      ),
    );
  }
}

/// Hoja inferior de filtros: periodo y etapa, con el conteo de cada etapa.
class _HojaFiltros extends StatefulWidget {
  const _HojaFiltros({required this.periodo, required this.tab, required this.pestanas});
  final String periodo, tab;
  final List<Pestana> pestanas;

  @override
  State<_HojaFiltros> createState() => _HojaFiltrosState();
}

class _HojaFiltrosState extends State<_HojaFiltros> {
  late String _periodo = widget.periodo, _tab = widget.tab;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    Widget titulo(String t) => Padding(
      padding: const EdgeInsets.only(top: 8, bottom: 8),
      child: Text(
        t,
        style: TextStyle(color: c.suave, fontWeight: FontWeight.w600, fontSize: 13),
      ),
    );
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text('Filtros', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
            titulo('PERIODO'),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                ChoiceChip(
                  key: const Key('filtro-hoy'),
                  avatar: const Icon(Icons.today_rounded, size: 16),
                  label: const Text('Hoy'),
                  selected: _periodo == 'hoy',
                  showCheckmark: false,
                  onSelected: (_) => setState(() => _periodo = 'hoy'),
                ),
                ChoiceChip(
                  key: const Key('filtro-todas'),
                  label: const Text('Todas las fechas'),
                  selected: _periodo == 'todas',
                  showCheckmark: false,
                  onSelected: (_) => setState(() => _periodo = 'todas'),
                ),
              ],
            ),
            titulo('ETAPA'),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final t in widget.pestanas)
                  ChoiceChip(
                    key: Key('filtro-etapa-${t.clave}'),
                    label: Text('${t.etiqueta} · ${t.cantidad}'),
                    selected: _tab == t.clave,
                    showCheckmark: false,
                    onSelected: (_) => setState(() => _tab = t.clave),
                  ),
              ],
            ),
            const SizedBox(height: 20),
            Row(
              children: [
                TextButton(
                  key: const Key('filtros-limpiar'),
                  onPressed: () => setState(() {
                    _periodo = 'hoy';
                    _tab = 'todos';
                  }),
                  child: const Text('Limpiar'),
                ),
                const Spacer(),
                FilledButton(
                  key: const Key('filtros-aplicar'),
                  onPressed: () => Navigator.pop(context, (_periodo, _tab)),
                  child: const Text('Aplicar'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
