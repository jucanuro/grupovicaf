import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../modelos/ensayos.dart' show fechaCorta;
import '../modelos/programa.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';

/// «Medir y pesar todas primero» de la hoja del día (HU-APP-32), como `/proyectos/programa/<fecha>/cliente/<id>/medidas/`:
/// masa (g), D1-D2 y L1-L3 (mm) de todas las probetas de corrido, con la fecha de ensayo. Lo escrito se guarda solo al
/// salir de cada campo (HU-LIMS-26); sin señal reintenta. «Guardar medidas» valida todo y vuelve a la hoja.
class PantallaMedidas extends StatefulWidget {
  const PantallaMedidas({super.key, required this.fecha, required this.clienteId});
  final DateTime fecha;
  final int clienteId;

  @override
  State<PantallaMedidas> createState() => _PantallaMedidasState();
}

class _PantallaMedidasState extends State<PantallaMedidas> {
  Medidas? _m;
  ApiError? _error;
  DateTime? _fechaEnsayo;
  final _ctrl = <int, Map<String, TextEditingController>>{};
  final _focos = <int, Map<String, FocusNode>>{};
  String _estado = 'Lo que escribas se guarda solo.';
  bool _estadoError = false;
  List<String> _errores = const [];
  List<String> _omitidos = const [];
  bool _guardando = false, _autoguardando = false, _pendiente = false;
  Timer? _reintento;
  Map<int, Map<String, String>> _ultimoGuardado = const {};

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_m == null && _error == null) _cargar();
  }

  @override
  void dispose() {
    _reintento?.cancel();
    for (final f in _ctrl.values) {
      for (final c in f.values) {
        c.dispose();
      }
    }
    for (final f in _focos.values) {
      for (final n in f.values) {
        n.dispose();
      }
    }
    super.dispose();
  }

  Future<void> _cargar() async {
    try {
      final m = await context.lims.medidas(widget.fecha, widget.clienteId);
      if (!mounted) return;
      setState(() {
        _m = m;
        _fechaEnsayo = m.fechaEnsayo;
        for (final f in m.filas) {
          _ctrl[f.id] = {for (final c in m.campos) c.campo: TextEditingController(text: f.valores[c.campo] ?? '')};
          if (!f.terminado) {
            _focos[f.id] = {};
            for (final c in m.campos) {
              final foco = FocusNode();
              // Como `autoguardado.js`: al salir de cada campo se guarda lo escrito.
              foco.addListener(() {
                if (!foco.hasFocus) _autoguardar();
              });
              _focos[f.id]![c.campo] = foco;
            }
          }
        }
        _ultimoGuardado = _valores();
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Map<int, Map<String, String>> _valores() {
    final m = _m!;
    return {
      for (final f in m.filas.where((f) => !f.terminado))
        f.id: {for (final c in m.campos) c.campo: _ctrl[f.id]![c.campo]!.text.trim()},
    };
  }

  bool _iguales(Map<int, Map<String, String>> a, Map<int, Map<String, String>> b) {
    if (a.length != b.length) return false;
    for (final e in a.entries) {
      final otro = b[e.key];
      if (otro == null) return false;
      for (final c in e.value.entries) {
        if (otro[c.key] != c.value) return false;
      }
    }
    return true;
  }

  /// Guarda en silencio lo escrito (como `autoguardado.js`). Si ya hay uno en curso, se repite al terminar.
  Future<void> _autoguardar({bool forzar = false}) async {
    if (_m == null || _guardando) return;
    final valores = _valores();
    if (!forzar && _iguales(valores, _ultimoGuardado)) return;
    if (_autoguardando) {
      _pendiente = true;
      return;
    }
    _reintento?.cancel();
    setState(() {
      _autoguardando = true;
      _estado = 'Guardando…';
      _estadoError = false;
    });
    try {
      final r = await context.lims.guardarMedidas(
        widget.fecha,
        widget.clienteId,
        autoguardar: true,
        fechaEnsayo: _fechaEnsayo!,
        valores: valores,
      );
      if (!mounted) return;
      _ultimoGuardado = valores;
      setState(() {
        _omitidos = r.omitidos;
        _estado = r.omitidos.isEmpty ? 'Guardado a las ${r.hora}' : 'Guardado a las ${r.hora}, salvo lo marcado abajo';
        _estadoError = r.omitidos.isNotEmpty;
      });
    } on ApiError catch (e) {
      if (!mounted) return;
      setState(() {
        _estado = e.sinConexion ? 'Sin señal: se reintentará solo.' : e.mensaje;
        _estadoError = true;
      });
      if (e.sinConexion) _reintento = Timer(const Duration(seconds: 8), () => _autoguardar(forzar: true));
    } finally {
      if (mounted) setState(() => _autoguardando = false);
      if (_pendiente && mounted) {
        _pendiente = false;
        unawaited(_autoguardar());
      }
    }
  }

  Future<void> _elegirFecha() async {
    final m = _m!;
    final d = await showDatePicker(
      context: context,
      initialDate: _fechaEnsayo ?? m.hoy,
      firstDate: m.hoy.subtract(const Duration(days: 365)),
      lastDate: m.hoy,
      helpText: 'Fecha de ensayo',
    );
    if (d == null || !mounted) return;
    setState(() => _fechaEnsayo = d);
    unawaited(_autoguardar(forzar: true));
  }

  Future<void> _guardar() async {
    FocusScope.of(context).unfocus();
    setState(() {
      _guardando = true;
      _errores = const [];
    });
    try {
      final r = await context.lims.guardarMedidas(
        widget.fecha,
        widget.clienteId,
        autoguardar: false,
        fechaEnsayo: _fechaEnsayo!,
        valores: _valores(),
      );
      if (!mounted) return;
      avisar(
        context,
        'Medidas guardadas de ${r.guardadas} probeta${r.guardadas == 1 ? '' : 's'}. Ahora ensaya cada una en la prensa.',
      );
      Navigator.pop(context);
    } on ApiError catch (e) {
      if (!mounted) return;
      final lista = e.campos['errores'];
      setState(() => _errores = lista == null || lista.isEmpty ? [e.mensaje] : lista);
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final m = _m;
    final c = context.col;
    return Scaffold(
      appBar: AppBar(
        leading: const CloseButton(),
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Medir y pesar'),
            if (m != null) Text(m.titulo, style: TextStyle(fontSize: 12, color: c.suave)),
          ],
        ),
      ),
      body: _error != null && m == null
          ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje)
          : m == null
          ? const EsqueletoBandeja(filas: 4)
          : _formulario(m),
      bottomNavigationBar: m == null
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 10),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      _estado,
                      key: const Key('estado-autoguardado'),
                      style: TextStyle(fontSize: 12.5, color: _estadoError ? c.error : c.suave),
                    ),
                    Text(
                      'Si corriges un dato ya guardado, queda en la trazabilidad para el revisor.',
                      style: TextStyle(fontSize: 11.5, color: c.suave),
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 6),
                    BotonDegradado(
                      key: const Key('guardar-medidas'),
                      texto: _guardando ? 'Guardando…' : 'Guardar medidas',
                      icono: Icons.save_rounded,
                      cargando: _guardando,
                      alPulsar: _guardando ? null : _guardar,
                    ),
                  ],
                ),
              ),
            ),
    );
  }

  Widget _formulario(Medidas m) {
    final c = context.col;
    return ListView(
      key: const Key('lista-medidas'),
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
      children: [
        for (final e in _errores)
          Card(
            color: c.error.withValues(alpha: .08),
            child: Padding(
              padding: const EdgeInsets.all(10),
              child: Text(
                e,
                style: TextStyle(color: c.error, fontWeight: FontWeight.w600),
              ),
            ),
          ),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                InkWell(
                  key: const Key('fecha-ensayo'),
                  onTap: _elegirFecha,
                  borderRadius: BorderRadius.circular(12),
                  child: InputDecorator(
                    decoration: const InputDecoration(labelText: 'Fecha de ensayo', suffixIcon: Icon(Icons.event_rounded)),
                    child: Text(
                      fechaCorta(_fechaEnsayo),
                      style: TextStyle(fontWeight: FontWeight.w700, color: c.acento),
                    ),
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  'Masa en gramos; diámetros (D1, D2) y alturas (L1, L2, L3) en mm. Usa coma o punto decimal. Se guarda lo que '
                  'escribas; lo que dejes vacío lo puedes completar después.',
                  style: TextStyle(fontSize: 12.5, color: c.suave),
                ),
              ],
            ),
          ),
        ),
        if (_omitidos.isNotEmpty)
          Card(
            key: const Key('omitidos'),
            color: c.alerta.withValues(alpha: .1),
            child: Padding(
              padding: const EdgeInsets.all(10),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [for (final o in _omitidos) Text('• $o', style: const TextStyle(fontSize: 12.5))],
              ),
            ),
          ),
        for (final f in m.filas)
          Card(
            key: Key('fila-medidas-${f.id}'),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          f.codigo,
                          style: const TextStyle(fontWeight: FontWeight.w800, fontFamily: 'monospace'),
                        ),
                      ),
                      if (f.terminado) Chip2('Terminado', color: c.ok),
                    ],
                  ),
                  const SizedBox(height: 8),
                  LayoutBuilder(
                    builder: (context, cons) {
                      final ancho = (cons.maxWidth - 16) / 3;
                      return Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          for (final campo in m.campos)
                            SizedBox(
                              width: ancho,
                              child: TextField(
                                key: Key('${campo.campo}-${f.id}'),
                                controller: _ctrl[f.id]![campo.campo],
                                focusNode: _focos[f.id]?[campo.campo],
                                enabled: !f.terminado,
                                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                                textInputAction: TextInputAction.next,
                                decoration: InputDecoration(labelText: campo.etiqueta, isDense: true),
                              ),
                            ),
                        ],
                      );
                    },
                  ),
                ],
              ),
            ),
          ),
      ],
    );
  }
}
