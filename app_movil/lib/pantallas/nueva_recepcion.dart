import 'package:material_ui/material_ui.dart';
import 'package:uuid/uuid.dart';

import '../api/cliente.dart';
import '../api/lims_api.dart';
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
  DateTime? _muestreo;
  CatalogosMuestras? _catalogos;
  final _muestras = <NuevaMuestra>[];
  bool _guardando = false;
  String? _error;
  late int _paso = widget.agregarA != null ? 1 : 0; // 0 Control · 1 Muestras, como en escritorio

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

  /// Lo que falta en «Control» (mismas reglas que escritorio: procedencia y responsable, mínimo 2 letras).
  String? get _faltaControl {
    if (_agregando) return null;
    if (_proyecto == null) return 'Elige el proyecto.';
    if (_procedencia.text.trim().length < 2) return 'Escribe la procedencia o la obra.';
    if (_entrega.text.trim().length < 2) return 'Escribe quién entrega las muestras.';
    return null;
  }

  String? get _falta => _faltaControl ?? (_muestras.isEmpty ? 'Agrega al menos una muestra.' : null);

  /// ID de laboratorio de cada muestra aún sin guardar: V-M-AAAA-SIGLA-NNNN, igual que lo asigna el servidor.
  List<String> get _codigos {
    final usados = <int, int>{};
    return [for (final m in _muestras) m.tipo.idLaboratorio(usados[m.tipo.id] = (usados[m.tipo.id] ?? 0) + 1)];
  }

  /// ID que tendría una muestra nueva (o la que se edita) de [tipo].
  String _codigoPara(Opcion2 tipo, {NuevaMuestra? editando}) {
    var antes = 0;
    for (final m in _muestras) {
      if (m == editando) break;
      if (m.tipo.id == tipo.id) antes++;
    }
    return tipo.idLaboratorio(antes + 1);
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

  Future<void> _elegirMuestreo() async {
    final ahora = DateTime.now();
    final d = await showDatePicker(
      context: context,
      initialDate: _muestreo ?? ahora,
      firstDate: ahora.subtract(const Duration(days: 365 * 2)),
      lastDate: ahora,
    );
    if (d != null) setState(() => _muestreo = d);
  }

  Future<void> _muestra({NuevaMuestra? editar, NuevaMuestra? copiar}) async {
    final cat = _catalogos;
    if (cat == null) return;
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        fullscreenDialog: true,
        builder: (_) => _PaginaMuestra(
          catalogos: cat,
          inicial: editar ?? copiar,
          editando: editar != null,
          codigoPara: (t) => _codigoPara(t, editando: editar),
          enLista: () => _muestras.length,
          alGuardar: (m) => setState(() {
            if (editar == null) {
              _muestras.add(m);
            } else {
              _muestras[_muestras.indexOf(editar)] = m;
            }
          }),
        ),
      ),
    );
  }

  void _duplicar(NuevaMuestra m) {
    final i = _muestras.indexOf(m);
    setState(() => _muestras.insert(i + 1, m.copia()));
  }

  Future<void> _guardar({String motivo = ''}) async {
    final falta = _falta;
    if (falta != null) {
      avisar(context, falta, error: true);
      return;
    }
    setState(() => _guardando = true);
    try {
      final lims = context.lims;
      final r = _agregando
          ? await lims.agregarMuestras(widget.agregarA!.fila.id, _muestras, clave: _clave, motivoExceso: motivo)
          : await lims.crearRecepcion(
              proyectoId: _proyecto!.id,
              entrega: _entrega.text.trim(),
              telefono: _telefono.text.trim(),
              procedencia: _procedencia.text.trim(),
              fecha: _fecha,
              fechaMuestreo: _muestreo,
              muestras: _muestras,
              clave: _clave,
              motivoExceso: motivo,
            );
      if (mounted) Navigator.pop(context, r);
    } on ApiError catch (e) {
      if (!mounted) return;
      // Más muestras que las previstas en la cotización: bloquea, o pide autorización con motivo.
      if (e.status == 409 && e.campo('codigo') != null && e.campo('codigo')!.startsWith('excede')) {
        setState(() => _guardando = false);
        await _excede(e);
        return;
      }
      final porCampo = e.campos.values.expand((l) => l).join(' ');
      avisar(context, porCampo.isNotEmpty ? porCampo : e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  Future<void> _excede(ApiError e) async {
    final autorizable = e.campo('codigo') == 'excede_autorizable';
    if (!autorizable) {
      await showDialog<void>(
        context: context,
        builder: (ctx) => AlertDialog(
          key: const Key('excede-bloqueado'),
          icon: const Icon(Icons.block_rounded),
          title: const Text('Pasa de lo previsto'),
          content: Text(e.mensaje),
          actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Entendido'))],
        ),
      );
      return;
    }
    final motivo = await showDialog<String>(
      context: context,
      builder: (_) => _DialogoExceso(mensaje: e.mensaje),
    );
    if (motivo != null && mounted) await _guardar(motivo: motivo);
  }

  static String _dia(DateTime d) => '${d.day.toString().padLeft(2, '0')}/${d.month.toString().padLeft(2, '0')}/${d.year}';

  @override
  Widget build(BuildContext context) {
    final titulo = _agregando ? 'Agregar muestras' : 'Recepción';
    return Scaffold(
      appBar: AppBar(
        leading: const CloseButton(),
        title: Text(titulo),
        actions: [
          if (_proyecto != null)
            Padding(
              padding: const EdgeInsets.only(right: 12),
              child: Center(child: Chip2(_proyecto!.codigo, color: context.col.acento)),
            ),
        ],
      ),
      body: _error != null
          ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!)
          : Column(
              children: [
                if (!_agregando) _Pasos(paso: _paso, alElegir: (p) => _irA(p)),
                Expanded(child: _paso == 0 ? _control() : _lista()),
              ],
            ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 6, 12, 10),
          child: _paso == 0
              ? BotonDegradado(
                  key: const Key('continuar-muestras'),
                  texto: 'Continuar a muestras',
                  icono: Icons.arrow_forward_rounded,
                  alPulsar: () => _irA(1),
                )
              : Row(
                  children: [
                    if (!_agregando) ...[
                      IconButton.outlined(
                        key: const Key('volver-control'),
                        tooltip: 'Volver a control',
                        onPressed: () => setState(() => _paso = 0),
                        icon: const Icon(Icons.arrow_back_rounded),
                      ),
                      const SizedBox(width: 8),
                    ],
                    Expanded(
                      child: BotonDegradado(
                        key: const Key('finalizar-recepcion'),
                        texto: _guardando
                            ? 'Guardando…'
                            : _agregando
                            ? 'Agregar ${_muestras.length} muestra${_muestras.length == 1 ? '' : 's'}'
                            : 'Finalizar registro (${_muestras.length})',
                        icono: Icons.save_rounded,
                        cargando: _guardando,
                        alPulsar: _guardando || _falta != null ? null : _guardar,
                      ),
                    ),
                  ],
                ),
        ),
      ),
    );
  }

  void _irA(int paso) {
    if (paso == 1) {
      final falta = _faltaControl;
      if (falta != null) {
        avisar(context, falta, error: true);
        return;
      }
    }
    FocusScope.of(context).unfocus();
    setState(() => _paso = paso);
  }

  /// 01 · Control: datos de la recepción (FOR-022).
  Widget _control() {
    final c = context.col;
    final u = context.sesion.usuario;
    final quien = (u?.nombreCompleto.isNotEmpty ?? false) ? u!.nombreCompleto : (u?.username ?? '');
    return ListView(
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
      children: [
        Seccion(
          icono: Icons.assignment_rounded,
          titulo: 'Control',
          child: Column(
            children: [
              ListTile(
                key: const Key('elegir-proyecto'),
                contentPadding: EdgeInsets.zero,
                title: Text(_proyecto == null ? 'Elige el proyecto' : '${_proyecto!.codigo} · ${_proyecto!.nombre}'),
                subtitle: Text(_proyecto == null ? 'Abiertos y con cotización' : _proyecto!.cotizacion),
                trailing: widget.proyecto == null ? const Icon(Icons.chevron_right_rounded) : null,
                onTap: widget.proyecto == null ? _elegirProyecto : null,
              ),
              if (_proyecto != null) ...[
                const SizedBox(height: 6),
                InputDecorator(
                  decoration: const InputDecoration(labelText: 'Razón social'),
                  child: Text(_proyecto!.cliente, key: const Key('razon-social')),
                ),
              ],
              const SizedBox(height: 12),
              TextField(
                key: const Key('campo-procedencia'),
                controller: _procedencia,
                maxLength: 255,
                textCapitalization: TextCapitalization.sentences,
                decoration: const InputDecoration(
                  labelText: 'Procedencia / obra *',
                  hintText: 'Ej: Cantera La Gloria',
                  counterText: '',
                ),
                onChanged: (_) => setState(() {}),
              ),
              const SizedBox(height: 10),
              TextField(
                key: const Key('campo-entrega'),
                controller: _entrega,
                maxLength: 255,
                textCapitalization: TextCapitalization.words,
                decoration: const InputDecoration(labelText: 'Responsable de entrega *', counterText: ''),
                onChanged: (_) => setState(() {}),
              ),
              const SizedBox(height: 10),
              TextField(
                key: const Key('campo-telefono'),
                controller: _telefono,
                keyboardType: TextInputType.phone,
                maxLength: 20,
                decoration: const InputDecoration(labelText: 'Teléfono', counterText: ''),
              ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        Seccion(
          icono: Icons.event_rounded,
          titulo: 'Fechas y registro',
          child: Column(
            children: [
              ListTile(
                key: const Key('fecha-recepcion'),
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.schedule_rounded),
                title: const Text('Fecha y hora de arribo'),
                subtitle: Text(
                  '${_dia(_fecha)} ${_fecha.hour.toString().padLeft(2, '0')}:${_fecha.minute.toString().padLeft(2, '0')}',
                ),
                onTap: _elegirFecha,
              ),
              ListTile(
                key: const Key('fecha-muestreo'),
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.science_outlined),
                title: const Text('Fecha de muestreo (campo)'),
                subtitle: Text(_muestreo == null ? 'Sin fecha' : _dia(_muestreo!)),
                trailing: _muestreo == null
                    ? null
                    : IconButton(
                        tooltip: 'Quitar',
                        icon: const Icon(Icons.close_rounded),
                        onPressed: () => setState(() => _muestreo = null),
                      ),
                onTap: _elegirMuestreo,
              ),
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.badge_outlined),
                title: const Text('Responsable del registro'),
                subtitle: Text(quien),
                trailing: Chip2('Autenticado', color: c.ok),
              ),
            ],
          ),
        ),
      ],
    );
  }

  /// 02 · Muestras: detalle y tabla.
  Widget _lista() {
    final c = context.col;
    final codigos = _codigos;
    return ListView(
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
      children: [
        if (_agregando)
          Card(
            child: ListTile(
              leading: IconoTonal(Icons.inventory_2_rounded, tamano: 38),
              title: Text('Recepción #${widget.agregarA!.fila.id}'),
              subtitle: Text('${widget.agregarA!.fila.cliente} · ${widget.agregarA!.muestras.length} muestras ya registradas'),
            ),
          ),
        Seccion(
          icono: Icons.science_rounded,
          titulo: 'Muestras',
          contador: _muestras.length,
          accion: FilledButton.icon(
            key: const Key('agregar-muestra'),
            onPressed: _catalogos == null ? null : () => _muestra(),
            style: FilledButton.styleFrom(
              visualDensity: VisualDensity.compact,
              padding: const EdgeInsets.symmetric(horizontal: 12),
            ),
            icon: const Icon(Icons.add_circle_outline_rounded, size: 18),
            label: const Text('Registrar'),
          ),
          child: _muestras.isEmpty
              ? Padding(
                  padding: const EdgeInsets.symmetric(vertical: 20),
                  child: Column(
                    children: [
                      Icon(Icons.inventory_2_outlined, size: 40, color: c.suave),
                      const SizedBox(height: 8),
                      const Text('Todavía no registraste muestras', style: TextStyle(fontWeight: FontWeight.w600)),
                      Text(
                        'Pulsa «Registrar muestras» para agregarlas una tras otra.',
                        style: TextStyle(color: c.suave, fontSize: 12.5),
                        textAlign: TextAlign.center,
                      ),
                    ],
                  ),
                )
              : Column(
                  children: [
                    for (final (i, m) in _muestras.indexed)
                      Container(
                        key: Key('muestra-$i'),
                        margin: const EdgeInsets.only(top: 8),
                        padding: const EdgeInsets.fromLTRB(12, 10, 4, 10),
                        decoration: BoxDecoration(
                          border: Border.all(color: c.borde),
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    codigos[i],
                                    style: TextStyle(
                                      fontFamily: 'monospace',
                                      fontSize: 12,
                                      color: c.acento,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    '${i + 1}. ${m.tipo.texto} · ${m.cantidad}${m.unidad == null ? '' : ' ${m.unidad!.texto}'} · ${m.masa.isEmpty ? '0' : m.masa} kg',
                                    style: const TextStyle(fontWeight: FontWeight.w600),
                                  ),
                                  if (m.descripcion.isNotEmpty)
                                    Text(m.descripcion, style: TextStyle(color: c.suave, fontSize: 13)),
                                  if (m.observaciones.isNotEmpty)
                                    Text(
                                      m.observaciones,
                                      style: TextStyle(color: c.suave, fontSize: 12.5, fontStyle: FontStyle.italic),
                                    ),
                                ],
                              ),
                            ),
                            IconButton(
                              tooltip: 'Editar',
                              visualDensity: VisualDensity.compact,
                              icon: const Icon(Icons.edit_rounded, size: 19),
                              onPressed: () => _muestra(editar: m),
                            ),
                            IconButton(
                              tooltip: 'Duplicar',
                              visualDensity: VisualDensity.compact,
                              icon: const Icon(Icons.copy_rounded, size: 19),
                              onPressed: () => _duplicar(m),
                            ),
                            IconButton(
                              key: Key('quitar-$i'),
                              tooltip: 'Quitar',
                              visualDensity: VisualDensity.compact,
                              icon: const Icon(Icons.delete_outline_rounded, size: 19),
                              onPressed: () => setState(() => _muestras.removeAt(i)),
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
        ),
        const SizedBox(height: 10),
        Container(
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(color: c.alerta.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(12)),
          child: Row(
            children: [
              Icon(Icons.info_outline_rounded, size: 18, color: c.alerta),
              const SizedBox(width: 8),
              const Expanded(
                child: Text(
                  'El ID de laboratorio (V-M-año-SIGLA-NNNN) se confirma al guardar; rotula la muestra con ese código.',
                  style: TextStyle(fontSize: 12.5),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// Pasos 01 Control y 02 Muestras, como en escritorio.
class _Pasos extends StatelessWidget {
  const _Pasos({required this.paso, required this.alElegir});
  final int paso;
  final ValueChanged<int> alElegir;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    Widget uno(int n, String t, String sub) => Expanded(
      child: InkWell(
        key: Key('paso-$n'),
        borderRadius: BorderRadius.circular(12),
        onTap: () => alElegir(n),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
          decoration: BoxDecoration(
            border: Border.all(color: paso == n ? c.acento : c.borde, width: paso == n ? 1.5 : 1),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Row(
            children: [
              CircleAvatar(
                radius: 12,
                backgroundColor: paso == n ? c.acento : c.borde,
                child: Text(
                  '0${n + 1}',
                  style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: paso == n ? Colors.white : c.suave),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(t, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13)),
                    Text(
                      sub,
                      style: TextStyle(color: c.suave, fontSize: 11),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 8),
      child: Row(
        children: [uno(0, 'Control', 'Datos de recepción'), const SizedBox(width: 8), uno(1, 'Muestras', 'Detalle y tabla')],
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
/// Registrar muestras a pantalla completa (como el modal de escritorio): el tipo, la unidad y la cantidad
/// quedan listos para la siguiente muestra y se muestra el ID de laboratorio que le tocará.
class _PaginaMuestra extends StatefulWidget {
  const _PaginaMuestra({
    required this.catalogos,
    required this.codigoPara,
    required this.enLista,
    required this.alGuardar,
    this.inicial,
    this.editando = false,
  });
  final CatalogosMuestras catalogos;
  final NuevaMuestra? inicial;
  final bool editando;
  final String Function(Opcion2 tipo) codigoPara;
  final int Function() enLista;
  final ValueChanged<NuevaMuestra> alGuardar;

  @override
  State<_PaginaMuestra> createState() => _PaginaMuestraState();
}

class _PaginaMuestraState extends State<_PaginaMuestra> {
  late Opcion2? _tipo = widget.inicial?.tipo ?? (widget.catalogos.tipos.isEmpty ? null : widget.catalogos.tipos.first);
  late Opcion2? _unidad =
      widget.inicial?.unidad ?? widget.catalogos.unidades.where((u) => u.texto.toUpperCase() == 'UND').firstOrNull;
  late final _cantidad = TextEditingController(text: '${widget.inicial?.cantidad ?? 1}');
  late final _masa = TextEditingController(text: widget.inicial?.masa ?? '');
  late final _descripcion = TextEditingController(text: widget.inicial?.descripcion ?? '');
  late final _observaciones = TextEditingController(text: widget.inicial?.observaciones ?? '');
  final _foco = FocusNode();

  @override
  void dispose() {
    for (final c in [_cantidad, _masa, _descripcion, _observaciones]) {
      c.dispose();
    }
    _foco.dispose();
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

  bool _guardar() {
    final error = _error;
    if (error != null) {
      avisar(context, error, error: true);
      return false;
    }
    widget.alGuardar(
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

  Future<void> _elegirTipo() async {
    final cat = widget.catalogos;
    const nuevo = Opcion2(-1, '+ Nuevo tipo');
    final o = await elegirOpcion<Opcion2>(
      context,
      titulo: 'Tipo de muestra',
      opciones: [
        for (final x in cat.tipos) Opcion(x, '${x.texto} (${x.detalle})', Icons.label_outline_rounded),
        const Opcion(nuevo, '+ Nuevo tipo', Icons.add_circle_outline_rounded),
      ],
      actual: _tipo,
    );
    if (o == null || !mounted) return;
    if (o.id != -1) {
      setState(() => _tipo = o);
      return;
    }
    final creado = await _crearTipo();
    if (creado != null && mounted) {
      setState(() {
        if (!cat.tipos.any((t) => t.id == creado.id)) {
          cat.tipos
            ..add(creado)
            ..sort((a, b) => a.texto.toLowerCase().compareTo(b.texto.toLowerCase()));
        }
        _tipo = cat.tipos.firstWhere((t) => t.id == creado.id);
      });
    }
  }

  Future<Opcion2?> _crearTipo() => showDialog<Opcion2>(
    context: context,
    builder: (_) => _DialogoTipo(lims: context.lims),
  );

  Future<void> _elegirUnidad() async {
    final o = await elegirOpcion<Opcion2>(
      context,
      titulo: 'Unidad',
      opciones: [for (final x in widget.catalogos.unidades) Opcion(x, '${x.texto} (${x.detalle})', Icons.straighten_rounded)],
      actual: _unidad,
    );
    if (o != null) setState(() => _unidad = o);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final editando = widget.editando;
    final enLista = widget.enLista();
    return Scaffold(
      appBar: AppBar(
        leading: const CloseButton(),
        title: Text(editando ? 'Editar muestra' : 'Registrar muestras'),
        actions: [
          if (!editando)
            Padding(
              padding: const EdgeInsets.only(right: 4),
              child: Center(child: Chip2('$enLista en la lista', color: c.acento)),
            ),
          TextButton(
            key: const Key('muestras-listo'),
            onPressed: () {
              if (editando) {
                if (_guardar()) Navigator.pop(context);
              } else {
                Navigator.pop(context);
              }
            },
            child: Text(editando ? 'Guardar' : 'Listo'),
          ),
        ],
      ),
      body: SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(16, 4, 16, 16 + MediaQuery.viewInsetsOf(context).bottom),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.only(left: 4, bottom: 4),
              child: Text(
                'TIPO DE MUESTRA',
                style: TextStyle(color: c.suave, fontSize: 11.5, fontWeight: FontWeight.w700),
              ),
            ),
            OutlinedButton(
              key: const Key('tipo-muestra'),
              onPressed: _elegirTipo,
              child: Text(_tipo == null ? 'Tipo de muestra' : '${_tipo!.texto} (${_tipo!.detalle})'),
            ),
            if (_tipo != null)
              Padding(
                padding: const EdgeInsets.only(top: 6, left: 4),
                child: Text(
                  'ID de laboratorio: ${widget.codigoPara(_tipo!)}',
                  key: const Key('id-laboratorio'),
                  style: TextStyle(fontFamily: 'monospace', fontSize: 12.5, color: c.acento, fontWeight: FontWeight.w700),
                ),
              ),
            const SizedBox(height: 12),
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
                    key: const Key('unidad-muestra'),
                    onPressed: _elegirUnidad,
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
            const SizedBox(height: 12),
            TextField(
              key: const Key('campo-descripcion'),
              controller: _descripcion,
              focusNode: _foco,
              maxLength: 255,
              minLines: 3,
              maxLines: 4,
              decoration: const InputDecoration(
                labelText: 'Descripción',
                hintText: 'Ej.: Calicata C-01, 1.50 m de profundidad',
                counterText: '',
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              key: const Key('campo-observaciones'),
              controller: _observaciones,
              minLines: 2,
              maxLines: 3,
              decoration: const InputDecoration(labelText: 'Observaciones', hintText: 'Opcional'),
            ),
            const SizedBox(height: 16),
            if (!editando) ...[
              FilledButton.icon(
                key: const Key('confirmar-muestra'),
                onPressed: () {
                  if (!_guardar()) return;
                  // El tipo, la unidad y la cantidad se conservan para la siguiente (igual que escritorio).
                  setState(() {
                    _masa.clear();
                    _descripcion.clear();
                    _observaciones.clear();
                  });
                  _foco.requestFocus();
                  avisar(context, 'Muestra agregada a la lista');
                },
                icon: const Icon(Icons.add_rounded),
                label: const Text('Agregar a la lista'),
              ),
              const SizedBox(height: 8),
              Text(
                'El tipo, la unidad y la cantidad se conservan para la siguiente.',
                style: TextStyle(color: c.suave, fontSize: 12),
                textAlign: TextAlign.center,
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// «Nuevo tipo» de muestra: nombre y sigla de 1 a 5 letras, con el aviso del servidor si la sigla ya existe.
class _DialogoTipo extends StatefulWidget {
  const _DialogoTipo({required this.lims});
  final LimsApi lims;

  @override
  State<_DialogoTipo> createState() => _DialogoTipoState();
}

class _DialogoTipoState extends State<_DialogoTipo> {
  final _nombre = TextEditingController();
  final _sigla = TextEditingController();
  String? _error;
  bool _creando = false;

  @override
  void dispose() {
    _nombre.dispose();
    _sigla.dispose();
    super.dispose();
  }

  Future<void> _crear() async {
    setState(() {
      _error = null;
      _creando = true;
    });
    try {
      final t = await widget.lims.crearTipoMuestra(_nombre.text.trim(), _sigla.text.trim());
      if (mounted) Navigator.pop(context, t);
    } on ApiError catch (e) {
      final campos = e.campos.values.expand((l) => l).join(' ');
      if (mounted) {
        setState(() {
          _error = campos.isNotEmpty ? campos : e.mensaje;
          _creando = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Nuevo tipo de muestra'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          TextField(
            key: const Key('tipo-nombre'),
            controller: _nombre,
            autofocus: true,
            decoration: const InputDecoration(labelText: 'Nombre'),
          ),
          const SizedBox(height: 10),
          TextField(
            key: const Key('tipo-sigla'),
            controller: _sigla,
            maxLength: 5,
            textCapitalization: TextCapitalization.characters,
            decoration: const InputDecoration(labelText: 'Sigla (1 a 5 letras)', counterText: ''),
          ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(_error!, style: TextStyle(color: context.col.error)),
            ),
        ],
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancelar')),
        FilledButton(key: const Key('tipo-guardar'), onPressed: _creando ? null : _crear, child: const Text('Crear')),
      ],
    );
  }
}

/// Pide autorizar muestras por encima de las previstas: quien tiene el permiso confirma e indica el motivo.
class _DialogoExceso extends StatefulWidget {
  const _DialogoExceso({required this.mensaje});
  final String mensaje;

  @override
  State<_DialogoExceso> createState() => _DialogoExcesoState();
}

class _DialogoExcesoState extends State<_DialogoExceso> {
  final _motivo = TextEditingController();

  @override
  void dispose() {
    _motivo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      key: const Key('excede-autorizable'),
      icon: const Icon(Icons.gpp_maybe_rounded),
      title: const Text('Autorizar muestras adicionales'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(widget.mensaje),
          const SizedBox(height: 12),
          TextField(
            key: const Key('motivo-exceso'),
            controller: _motivo,
            autofocus: true,
            maxLength: 500,
            maxLines: 2,
            decoration: const InputDecoration(labelText: 'Motivo (queda en la bitácora)', counterText: ''),
            onChanged: (_) => setState(() {}),
          ),
        ],
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancelar')),
        FilledButton(
          key: const Key('autorizar-exceso'),
          onPressed: _motivo.text.trim().length < 3 ? null : () => Navigator.pop(context, _motivo.text.trim()),
          child: const Text('Autorizar y guardar'),
        ),
      ],
    );
  }
}
