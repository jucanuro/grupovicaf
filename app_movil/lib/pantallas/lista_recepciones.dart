import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../formatos.dart';
import '../modelos/muestras.dart';
import '../modelos/panel.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'nueva_recepcion.dart';
import 'recepcion.dart';

/// Color de cada estado de ensayo de una muestra o recepción.
Color colorEstadoMuestra(Colores c, String estado) => switch (estado) {
  'sin_solicitud' => c.alerta,
  'pendiente' => c.acento,
  'proceso' => c.acento2,
  'finalizado' => c.ok,
  _ => c.suave,
};

/// Recepciones de muestras (HU-APP-15). Con [proyecto] son las de ese proyecto (HU-APP-22) y la pantalla trae su
/// propia barra; sin él, es la sección «Muestras» de Laboratorio.
class ListaRecepciones extends StatefulWidget {
  const ListaRecepciones({super.key, this.proyecto});
  final ProyectoPanel? proyecto;

  @override
  State<ListaRecepciones> createState() => _ListaRecepcionesState();
}

class _ListaRecepcionesState extends State<ListaRecepciones> {
  final _buscar = TextEditingController();
  Timer? _espera;
  List<FilaRecepcion>? _filas;
  ApiError? _error;
  String? _filtro;
  int _pagina = 1;
  int _total = 0;
  bool _hayMas = false, _puedeCrear = false, _cargandoMas = false;

  static const _filtros = [(null, 'Todas'), ('hoy', 'Hoy'), ('semana', 'Esta semana'), ('sin_solicitud', 'Sin solicitud')];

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

  bool get _puedeVer => context.sesion.usuario?.puede('muestras.ver') ?? false;

  Future<void> _cargar({bool mas = false}) async {
    if (!_puedeVer) return;
    setState(() {
      _error = null;
      if (mas) _cargandoMas = true;
    });
    try {
      final p = await context.lims.recepciones(
        q: _buscar.text.trim(),
        filtro: _filtro,
        proyectoId: widget.proyecto?.id,
        pagina: mas ? _pagina + 1 : 1,
      );
      if (!mounted) return;
      setState(() {
        _filas = mas ? [...?_filas, ...p.filas] : p.filas;
        _pagina = p.pagina;
        _total = p.total;
        _hayMas = p.hayMas;
        _puedeCrear = p.puedeCrear;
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

  Future<void> _abrir(FilaRecepcion f) async {
    final cambio = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => PantallaRecepcion(id: f.id)));
    if (cambio == true) _cargar();
  }

  Future<void> _nueva() async {
    final creada = await Navigator.push<Recepcion>(
      context,
      MaterialPageRoute(builder: (_) => PantallaNuevaRecepcion(proyecto: _proyectoFijo())),
    );
    if (creada == null || !mounted) return;
    _cargar();
    await Navigator.push<bool>(
      context,
      MaterialPageRoute(
        builder: (_) => PantallaRecepcion(id: creada.fila.id, inicial: creada),
      ),
    );
  }

  ProyectoRecepcion? _proyectoFijo() {
    final p = widget.proyecto;
    if (p == null) return null;
    return ProyectoRecepcion(
      id: p.id,
      codigo: p.codigo,
      nombre: p.nombre,
      cliente: p.cliente,
      cotizacion: p.cotizacion?.numero ?? '',
      muestras: p.avance.registradas,
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    if (!_puedeVer) {
      return Scaffold(
        appBar: widget.proyecto == null ? null : AppBar(),
        body: SafeArea(
          child: Vacio(
            icono: Icons.lock_outline_rounded,
            titulo: 'Sin acceso a muestras',
            texto: 'Pide al administrador el permiso «Ver muestras».',
          ),
        ),
      );
    }
    final proyecto = widget.proyecto;
    return Scaffold(
      backgroundColor: proyecto == null ? Colors.transparent : null,
      appBar: proyecto == null ? null : AppBar(title: Text('Muestras · ${proyecto.codigo}')),
      floatingActionButton: _puedeCrear
          ? FloatingActionButton.extended(
              onPressed: _nueva,
              icon: const Icon(Icons.add_rounded),
              label: const Text('Nueva recepción'),
            )
          : null,
      body: SafeArea(
        top: proyecto != null,
        bottom: false,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (proyecto != null)
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
                child: Text(
                  proyecto.cliente,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: Theme.of(context).textTheme.headlineSmall,
                ),
              ),
            Padding(
              padding: EdgeInsets.fromLTRB(20, proyecto == null ? 4 : 0, 20, 10),
              child: Text(
                _filas == null ? 'Muestras recibidas en el laboratorio' : '$_total recepcion${_total == 1 ? '' : 'es'}',
                style: TextStyle(color: c.suave, fontSize: 13),
              ),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: SearchBar(
                controller: _buscar,
                hintText: 'Cliente, procedencia, N° o código V-M…',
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
                  for (final (clave, texto) in _filtros)
                    Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: ChoiceChip(
                        label: Text(texto),
                        selected: _filtro == clave,
                        showCheckmark: false,
                        onSelected: (_) {
                          setState(() {
                            _filtro = clave;
                            _filas = null;
                          });
                          _cargar();
                        },
                      ),
                    ),
                ],
              ),
            ),
            Expanded(child: _cuerpo()),
          ],
        ),
      ),
    );
  }

  Widget _cuerpo() {
    if (_error != null && _filas == null) {
      return Vacio(icono: Icons.cloud_off_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar);
    }
    final filas = _filas;
    if (filas == null) return const EsqueletoBandeja(filas: 6);
    if (filas.isEmpty) {
      return RefreshIndicator(
        onRefresh: _cargar,
        child: ListView(
          children: const [
            SizedBox(height: 40),
            Vacio(icono: Icons.inventory_2_outlined, titulo: 'No hay recepciones', texto: 'Prueba con otra búsqueda o filtro.'),
          ],
        ),
      );
    }
    final hoy = DateTime.now();
    final items = <Widget>[];
    String? grupo;
    for (final f in filas) {
      final g = _grupo(f.fecha, hoy);
      if (g != grupo) {
        grupo = g;
        items.add(
          Padding(
            padding: const EdgeInsets.fromLTRB(8, 12, 8, 6),
            child: Text(
              g.toUpperCase(),
              style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, letterSpacing: .4, color: context.col.suave),
            ),
          ),
        );
      }
      items.add(
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: _Fila(f, alPulsar: () => _abrir(f)),
        ),
      );
    }
    if (_hayMas) {
      items.add(
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: Center(
            child: FilledButton.tonal(
              onPressed: _cargandoMas ? null : () => _cargar(mas: true),
              child: Text(_cargandoMas ? 'Cargando…' : 'Cargar más'),
            ),
          ),
        ),
      );
    }
    items.add(
      Padding(
        padding: const EdgeInsets.only(top: 4, bottom: 90),
        child: Center(
          child: Text('Mostrando ${filas.length} de $_total', style: TextStyle(fontSize: 12, color: context.col.suave)),
        ),
      ),
    );
    return RefreshIndicator(
      onRefresh: _cargar,
      child: ListView(key: const Key('lista-recepciones'), padding: const EdgeInsets.fromLTRB(12, 0, 12, 88), children: items),
    );
  }

  static String _grupo(DateTime f, DateTime hoy) {
    final d = DateTime(f.year, f.month, f.day);
    final h = DateTime(hoy.year, hoy.month, hoy.day);
    final dias = h.difference(d).inDays;
    if (dias <= 0) return 'Hoy';
    if (dias == 1) return 'Ayer';
    if (dias < h.weekday) return 'Esta semana';
    return mesAnio(f);
  }
}

class _Fila extends StatelessWidget {
  const _Fila(this.f, {required this.alPulsar});
  final FilaRecepcion f;
  final VoidCallback alPulsar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final color = colorEstadoMuestra(c, f.estado);
    final hoy = DateTime.now();
    final esHoy = f.fecha.year == hoy.year && f.fecha.month == hoy.month && f.fecha.day == hoy.day;
    final cuando = esHoy ? hora(f.fecha) : fechaCorta(f.fecha);
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: alPulsar,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 12),
          child: Row(
            children: [
              Container(
                width: 48,
                height: 48,
                alignment: Alignment.center,
                decoration: BoxDecoration(color: c.acentoSuave, borderRadius: BorderRadius.circular(14)),
                child: Text(
                  '#${f.id}',
                  style: TextStyle(color: c.acento, fontWeight: FontWeight.w800, fontSize: 13),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      f.cliente,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: c.texto),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      [f.proyecto?.codigo ?? f.cotizacion, if (f.procedencia.isNotEmpty) f.procedencia, cuando].join(' · '),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 12.5, color: c.suave),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Chip2('${f.muestras} muestra${f.muestras == 1 ? '' : 's'}', color: c.acento),
                  const SizedBox(height: 4),
                  Text(
                    f.estadoVisible,
                    style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: color),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
