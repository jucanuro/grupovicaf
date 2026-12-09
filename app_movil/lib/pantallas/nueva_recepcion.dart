import 'package:material_ui/material_ui.dart';
import 'package:uuid/uuid.dart';

import '../api/cliente.dart';
import '../modelos/muestras.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';

/// Nueva recepción (HU-APP-17) o, con [agregarA], agregar muestras a una existente (HU-APP-18).
/// Devuelve la recepción guardada.
class PantallaNuevaRecepcion extends StatefulWidget {
  const PantallaNuevaRecepcion({super.key, this.agregarA, this.proyecto});
  final Recepcion? agregarA;

  /// Proyecto ya elegido (se llega desde el panel de proyectos): no se cambia.
  final ProyectoRecepcion? proyecto;

  @override
  State<PantallaNuevaRecepcion> createState() => _PantallaNuevaRecepcionState();
}

class _PantallaNuevaRecepcionState extends State<PantallaNuevaRecepcion> {
  final _entrega = TextEditingController();
  final _telefono = TextEditingController();
  final _procedencia = TextEditingController();
  final _clave = const Uuid().v4(); // la misma en cada reintento: el servidor no la registra dos veces
  ProyectoRecepcion? _proyecto;
  DateTime _fecha = DateTime.now();
  CatalogosMuestras? _catalogos;
  final _muestras = <NuevaMuestra>[];
  bool _guardando = false;
  String? _error;

  bool get _agregando => widget.agregarA != null;

  @override
  void initState() {
    super.initState();
    _proyecto = widget.proyecto;
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_catalogos == null) {
      context.lims.catalogos().then(
        (c) {
          if (mounted) setState(() => _catalogos = c);
        },
        onError: (e) {
          if (mounted) setState(() => _error = e is ApiError ? e.mensaje : '$e');
        },
      );
    }
  }

  @override
  void dispose() {
    _entrega.dispose();
    _telefono.dispose();
    _procedencia.dispose();
    super.dispose();
  }

  String? get _falta {
    if (!_agregando && _proyecto == null) return 'Elige el proyecto.';
    if (!_agregando && _entrega.text.trim().isEmpty) return 'Escribe quién entrega las muestras.';
    if (_muestras.isEmpty) return 'Agrega al menos una muestra.';
    return null;
  }

  Future<void> _elegirProyecto() async {
    final p = await showModalBottomSheet<ProyectoRecepcion>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => const _ElegirProyecto(),
    );
    if (p != null) setState(() => _proyecto = p);
  }

  Future<void> _elegirFecha() async {
    final d = await elegirFechaHora(context, inicial: _fecha);
    if (d != null) setState(() => _fecha = d);
  }

  Future<void> _muestra({NuevaMuestra? editar}) async {
    final cat = _catalogos;
    if (cat == null) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => _HojaMuestra(
        catalogos: cat,
        numero: editar == null ? _muestras.length + 1 : _muestras.indexOf(editar) + 1,
        inicial: editar,
        alAgregar: (m) => setState(() {
          if (editar == null) {
            _muestras.add(m);
          } else {
            _muestras[_muestras.indexOf(editar)] = m;
          }
        }),
      ),
    );
  }

  Future<void> _guardar() async {
    final falta = _falta;
    if (falta != null) {
      avisar(context, falta, error: true);
      return;
    }
    setState(() => _guardando = true);
    try {
      final lims = context.lims;
      final r = _agregando
          ? await lims.agregarMuestras(widget.agregarA!.fila.id, _muestras, clave: _clave)
          : await lims.crearRecepcion(
              proyectoId: _proyecto!.id,
              entrega: _entrega.text.trim(),
              telefono: _telefono.text.trim(),
              procedencia: _procedencia.text.trim(),
              fecha: _fecha,
              muestras: _muestras,
              clave: _clave,
            );
      if (mounted) Navigator.pop(context, r);
    } on ApiError catch (e) {
      if (!mounted) return;
      final porCampo = e.campos.values.expand((l) => l).join(' ');
      avisar(context, porCampo.isNotEmpty ? porCampo : e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final titulo = _agregando ? 'Agregar muestras' : 'Nueva recepción';
    return Scaffold(
      appBar: AppBar(leading: const CloseButton(), title: Text(titulo)),
      body: _error != null
          ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!)
          : ListView(
              padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
              children: [
                if (_agregando)
                  Card(
                    child: ListTile(
                      leading: IconoTonal(Icons.inventory_2_rounded, tamano: 38),
                      title: Text('Recepción #${widget.agregarA!.fila.id}'),
                      subtitle: Text(
                        '${widget.agregarA!.fila.cliente} · ${widget.agregarA!.muestras.length} muestras ya registradas',
                      ),
                    ),
                  )
                else
                  Seccion(
                    icono: Icons.assignment_rounded,
                    titulo: 'Datos',
                    child: Column(
                      children: [
                        ListTile(
                          key: const Key('elegir-proyecto'),
                          contentPadding: EdgeInsets.zero,
                          title: Text(_proyecto == null ? 'Elige el proyecto' : '${_proyecto!.codigo} · ${_proyecto!.cliente}'),
                          subtitle: Text(
                            _proyecto == null ? 'Abiertos y con cotización' : '${_proyecto!.nombre} · ${_proyecto!.cotizacion}',
                          ),
                          trailing: widget.proyecto == null ? const Icon(Icons.chevron_right_rounded) : null,
                          onTap: widget.proyecto == null ? _elegirProyecto : null,
                        ),
                        const SizedBox(height: 6),
                        TextField(
                          key: const Key('campo-entrega'),
                          controller: _entrega,
                          textCapitalization: TextCapitalization.words,
                          decoration: const InputDecoration(labelText: 'Quién entrega'),
                          onChanged: (_) => setState(() {}),
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: _telefono,
                          keyboardType: TextInputType.phone,
                          maxLength: 20,
                          decoration: const InputDecoration(labelText: 'Teléfono de quien entrega', counterText: ''),
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: _procedencia,
                          textCapitalization: TextCapitalization.sentences,
                          decoration: const InputDecoration(labelText: 'Procedencia (obra, cantera…)'),
                        ),
                        const SizedBox(height: 6),
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: const Icon(Icons.schedule_rounded),
                          title: const Text('Fecha y hora de recepción'),
                          subtitle: Text(
                            '${_fecha.day.toString().padLeft(2, '0')}/${_fecha.month.toString().padLeft(2, '0')}/${_fecha.year} '
                            '${_fecha.hour.toString().padLeft(2, '0')}:${_fecha.minute.toString().padLeft(2, '0')}',
                          ),
                          onTap: _elegirFecha,
                        ),
                      ],
                    ),
                  ),
                const SizedBox(height: 10),
                Seccion(
                  icono: Icons.science_rounded,
                  titulo: 'Muestras',
                  contador: _muestras.length,
                  accion: TextButton.icon(
                    key: const Key('agregar-muestra'),
                    onPressed: _catalogos == null ? null : () => _muestra(),
                    icon: const Icon(Icons.add_rounded),
                    label: const Text('Agregar'),
                  ),
                  child: _muestras.isEmpty
                      ? Padding(
                          padding: const EdgeInsets.symmetric(vertical: 12),
                          child: Text('Todavía no agregas muestras.', style: TextStyle(color: c.suave)),
                        )
                      : Column(
                          children: [
                            for (final (i, m) in _muestras.indexed)
                              ListTile(
                                contentPadding: EdgeInsets.zero,
                                leading: CircleAvatar(radius: 15, child: Text('${i + 1}', style: const TextStyle(fontSize: 12))),
                                title: Text('${m.tipo.texto} · ${m.cantidad}${m.unidad == null ? '' : ' ${m.unidad!.texto}'}'),
                                subtitle: Text(
                                  [
                                    '${m.masa.isEmpty ? '0' : m.masa} kg',
                                    if (m.descripcion.isNotEmpty) m.descripcion,
                                  ].join(' · '),
                                ),
                                trailing: IconButton(
                                  tooltip: 'Quitar',
                                  icon: const Icon(Icons.close_rounded),
                                  onPressed: () => setState(() => _muestras.removeAt(i)),
                                ),
                                onTap: () => _muestra(editar: m),
                              ),
                          ],
                        ),
                ),
              ],
            ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 6, 12, 10),
          child: BotonDegradado(
            texto: _guardando
                ? 'Guardando…'
                : _agregando
                ? 'Agregar ${_muestras.length} muestra${_muestras.length == 1 ? '' : 's'}'
                : 'Guardar recepción (${_muestras.length} muestra${_muestras.length == 1 ? '' : 's'})',
            icono: Icons.save_rounded,
            cargando: _guardando,
            alPulsar: _guardando || _falta != null ? null : _guardar,
          ),
        ),
      ),
    );
  }
}

class _ElegirProyecto extends StatefulWidget {
  const _ElegirProyecto();

  @override
  State<_ElegirProyecto> createState() => _ElegirProyectoState();
}

class _ElegirProyectoState extends State<_ElegirProyecto> {
  List<ProyectoRecepcion>? _lista;
  String? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_lista == null && _error == null) _buscar('');
  }

  Future<void> _buscar(String q) async {
    try {
      final l = await context.lims.proyectos(q: q);
      if (mounted) setState(() => _lista = l);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.mensaje);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final l = _lista;
    return SizedBox(
      height: MediaQuery.sizeOf(context).height * .8,
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
            child: SearchBar(
              hintText: 'Proyecto, cliente u oferta',
              leading: const Icon(Icons.search_rounded),
              elevation: const WidgetStatePropertyAll(0),
              onChanged: _buscar,
            ),
          ),
          Expanded(
            child: _error != null
                ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!)
                : l == null
                ? const Center(child: CircularProgressIndicator())
                : l.isEmpty
                ? const Vacio(icono: Icons.search_off_rounded, titulo: 'Sin proyectos abiertos con cotización')
                : ListView.builder(
                    itemCount: l.length,
                    itemBuilder: (_, i) {
                      final p = l[i];
                      return ListTile(
                        title: Text('${p.codigo} · ${p.cliente}', maxLines: 1, overflow: TextOverflow.ellipsis),
                        subtitle: Text(
                          '${p.nombre} · ${p.cotizacion} · ${p.muestras} muestras',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(color: c.suave),
                        ),
                        onTap: () => Navigator.pop(context, p),
                      );
                    },
                  ),
          ),
        ],
      ),
    );
  }
}

/// Hoja para agregar o corregir una muestra (los mismos campos del modal de la web).
class _HojaMuestra extends StatefulWidget {
  const _HojaMuestra({required this.catalogos, required this.numero, required this.alAgregar, this.inicial});
  final CatalogosMuestras catalogos;
  final int numero;
  final NuevaMuestra? inicial;
  final ValueChanged<NuevaMuestra> alAgregar;

  @override
  State<_HojaMuestra> createState() => _HojaMuestraState();
}

class _HojaMuestraState extends State<_HojaMuestra> {
  late Opcion2? _tipo = widget.inicial?.tipo;
  late Opcion2? _unidad = widget.inicial?.unidad;
  late final _cantidad = TextEditingController(text: '${widget.inicial?.cantidad ?? 1}');
  late final _masa = TextEditingController(text: widget.inicial?.masa ?? '');
  late final _descripcion = TextEditingController(text: widget.inicial?.descripcion ?? '');
  late final _observaciones = TextEditingController(text: widget.inicial?.observaciones ?? '');
  late int _numero = widget.numero;

  @override
  void dispose() {
    for (final c in [_cantidad, _masa, _descripcion, _observaciones]) {
      c.dispose();
    }
    super.dispose();
  }

  String? get _error {
    if (_tipo == null) return 'Elige el tipo de muestra.';
    final n = int.tryParse(_cantidad.text.trim());
    if (n == null || n < 1) return 'La cantidad debe ser 1 o más.';
    final masa = _masa.text.trim().replaceAll(',', '.');
    if (masa.isNotEmpty && (double.tryParse(masa) == null || double.parse(masa) < 0)) return 'La masa debe ser un número.';
    return null;
  }

  bool _agregar() {
    final error = _error;
    if (error != null) {
      avisar(context, error, error: true);
      return false;
    }
    widget.alAgregar(
      NuevaMuestra(
        tipo: _tipo!,
        unidad: _unidad,
        cantidad: int.parse(_cantidad.text.trim()),
        masa: _masa.text.trim().isEmpty ? '0' : _masa.text.trim(),
        descripcion: _descripcion.text.trim(),
        observaciones: _observaciones.text.trim(),
      ),
    );
    return true;
  }

  Future<void> _elegir(String titulo, List<Opcion2> lista, ValueChanged<Opcion2> alElegir, Opcion2? actual) async {
    final o = await elegirOpcion<Opcion2>(
      context,
      titulo: titulo,
      opciones: [
        for (final x in lista) Opcion(x, x.detalle.isEmpty ? x.texto : '${x.texto} (${x.detalle})', Icons.label_outline_rounded),
      ],
      actual: actual,
    );
    if (o != null) setState(() => alElegir(o));
  }

  @override
  Widget build(BuildContext context) {
    final cat = widget.catalogos;
    final editando = widget.inicial != null;
    return Padding(
      padding: EdgeInsets.fromLTRB(18, 0, 18, 18 + MediaQuery.viewInsetsOf(context).bottom),
      child: SingleChildScrollView(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              editando ? 'Muestra $_numero' : 'Agregar muestra $_numero',
              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 12),
            OutlinedButton(
              key: const Key('tipo-muestra'),
              onPressed: () => _elegir('Tipo de muestra', cat.tipos, (o) => _tipo = o, _tipo),
              child: Text(_tipo == null ? 'Tipo de muestra' : '${_tipo!.texto} (${_tipo!.detalle})'),
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    key: const Key('campo-cantidad'),
                    controller: _cantidad,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(labelText: 'Cantidad'),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: OutlinedButton(
                    onPressed: () => _elegir('Unidad', cat.unidades, (o) => _unidad = o, _unidad),
                    child: Text(_unidad?.texto ?? 'Unidad'),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: TextField(
                    key: const Key('campo-masa'),
                    controller: _masa,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true),
                    decoration: const InputDecoration(labelText: 'Masa (kg)'),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            TextField(
              key: const Key('campo-descripcion'),
              controller: _descripcion,
              maxLength: 255,
              decoration: const InputDecoration(labelText: 'Descripción', counterText: ''),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: _observaciones,
              decoration: const InputDecoration(labelText: 'Observaciones (opcional)'),
            ),
            const SizedBox(height: 14),
            Row(
              children: [
                if (!editando) ...[
                  Expanded(
                    child: FilledButton.tonal(
                      onPressed: () {
                        if (!_agregar()) return;
                        setState(() {
                          _numero++;
                          _cantidad.text = '1';
                          _masa.clear();
                          _descripcion.clear();
                          _observaciones.clear();
                        });
                        avisar(context, 'Muestra agregada');
                      },
                      child: const Text('Agregar y otra'),
                    ),
                  ),
                  const SizedBox(width: 8),
                ],
                Expanded(
                  child: FilledButton(
                    key: const Key('confirmar-muestra'),
                    onPressed: () {
                      if (_agregar()) Navigator.pop(context);
                    },
                    child: Text(editando ? 'Listo' : 'Agregar'),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
