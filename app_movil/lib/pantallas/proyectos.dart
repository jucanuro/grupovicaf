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
          child: SearchBar(
            controller: _buscar,
            hintText: 'Proyecto, cliente u oferta…',
            leading: const Icon(Icons.search_rounded),
            elevation: const WidgetStatePropertyAll(0),
            onChanged: _alEscribir,
          ),
        ),
        SizedBox(
          height: 52,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
            children: [
              Padding(
                padding: const EdgeInsets.only(right: 8),
                child: FilterChip(
                  key: const Key('periodo-proyectos'),
                  avatar: const Icon(Icons.today_rounded, size: 16),
                  label: Text(_periodo == 'hoy' ? 'Hoy' : 'Todas las fechas'),
                  selected: _periodo == 'hoy',
                  showCheckmark: false,
                  onSelected: (_) => _cambiar(periodo: _periodo == 'hoy' ? 'todas' : 'hoy'),
                ),
              ),
              for (final t in _pestanas)
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: ChoiceChip(
                    label: Text('${t.etiqueta} · ${t.cantidad}'),
                    selected: _tab == t.clave,
                    showCheckmark: false,
                    onSelected: (_) => _cambiar(tab: t.clave),
                  ),
                ),
            ],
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
