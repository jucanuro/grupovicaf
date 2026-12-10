import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../modelos/ensayos.dart' show fechaCorta, fechaIso;
import '../modelos/registro.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';

/// Sesión de ensayo (HU-APP-37), como `compresion_sesion.html`: fecha, temperatura y humedad iniciales, los 6 equipos
/// y 2 accesorios con calibración vigente, n.º de usos de neoprenos y la comprobación funcional (Sí / No). Si un equipo
/// no pasa la comprobación o su calibración venció, el servidor no la abre. Con una sesión abierta, permite cerrarla
/// con las condiciones finales. [tecnico] = abrir a nombre del técnico asignado (quien ve todos los ensayos).
class PantallaSesionEnsayo extends StatefulWidget {
  const PantallaSesionEnsayo({super.key, this.tecnico});
  final int? tecnico;

  @override
  State<PantallaSesionEnsayo> createState() => _PantallaSesionEnsayoState();
}

class _PantallaSesionEnsayoState extends State<PantallaSesionEnsayo> {
  FormularioSesion? _f;
  ApiError? _error;
  late DateTime _fecha = DateTime.now();
  final _t = TextEditingController(), _hr = TextEditingController(), _usos = TextEditingController();
  final _tFin = TextEditingController(), _hrFin = TextEditingController();
  final _equipos = <String, int?>{};
  final _respuestas = <String, String>{};
  List<String> _errores = const [];
  bool _ocupado = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_f == null && _error == null) _cargar();
  }

  @override
  void dispose() {
    for (final c in [_t, _hr, _usos, _tFin, _hrFin]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _cargar() async {
    try {
      final f = await context.lims.sesionEnsayo(tecnico: widget.tecnico);
      if (!mounted) return;
      setState(() {
        _f = f;
        _fecha = f.hoy;
        for (final e in f.equipos) {
          _equipos[e.campo] = e.inicial;
        }
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _abrir() async {
    final f = _f!;
    setState(() {
      _ocupado = true;
      _errores = const [];
    });
    try {
      await context.lims.abrirSesion({
        'fecha': fechaIso(_fecha),
        'temperatura_inicial': _t.text.trim().replaceAll(',', '.'),
        'humedad_inicial': _hr.text.trim().replaceAll(',', '.'),
        for (final e in f.equipos) e.campo: _equipos[e.campo]?.toString() ?? '',
        'neopreno_usos': _usos.text.trim(),
        for (final c in f.comprobacion) c.$1: _respuestas[c.$1] ?? '',
      }, tecnico: widget.tecnico);
      if (!mounted) return;
      avisar(context, 'Sesión abierta. Ya se pueden terminar probetas con fecha ${fechaCorta(_fecha)}.');
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (!mounted) return;
      final lista = e.campos['errores'];
      setState(() => _errores = lista == null || lista.isEmpty ? [e.mensaje] : lista);
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  Future<void> _cerrar() async {
    setState(() {
      _ocupado = true;
      _errores = const [];
    });
    try {
      final m = await context.lims.cerrarSesion({
        'temperatura_final': _tFin.text.trim().replaceAll(',', '.'),
        'humedad_final': _hrFin.text.trim().replaceAll(',', '.'),
        if (widget.tecnico != null) 'tecnico': '${widget.tecnico}',
      });
      if (!mounted) return;
      avisar(context, m.isEmpty ? 'Sesión cerrada.' : m);
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) setState(() => _errores = [e.mensaje]);
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final f = _f;
    final abierta = f?.sesion;
    return Scaffold(
      appBar: AppBar(
        leading: const CloseButton(),
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(abierta == null ? 'Abrir sesión de ensayo' : 'Sesión de ensayo'),
            if (f != null)
              Text('${f.tecnico}${f.propia ? ' (tú)' : ''}', style: TextStyle(fontSize: 12, color: context.col.suave)),
          ],
        ),
      ),
      body: _error != null && f == null
          ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje)
          : f == null
          ? const EsqueletoBandeja(filas: 5)
          : (abierta == null ? _formAbrir(f) : _formCerrar(abierta)),
      bottomNavigationBar: f == null
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(12, 6, 12, 10),
                child: BotonDegradado(
                  key: Key(abierta == null ? 'confirmar-abrir-sesion' : 'confirmar-cerrar-sesion'),
                  texto: _ocupado ? 'Guardando…' : (abierta == null ? 'Abrir sesión' : 'Cerrar sesión'),
                  icono: abierta == null ? Icons.play_arrow_rounded : Icons.stop_rounded,
                  cargando: _ocupado,
                  alPulsar: _ocupado ? null : (abierta == null ? _abrir : _cerrar),
                ),
              ),
            ),
    );
  }

  Widget _errorCard() => Column(
    children: [
      for (final e in _errores)
        Card(
          color: context.col.error.withValues(alpha: .08),
          child: Padding(
            padding: const EdgeInsets.all(10),
            child: Text(
              e,
              style: TextStyle(color: context.col.error, fontWeight: FontWeight.w600),
            ),
          ),
        ),
    ],
  );

  Widget _formAbrir(FormularioSesion f) {
    final c = context.col;
    return ListView(
      key: const Key('form-sesion'),
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
      children: [
        _errorCard(),
        if (f.faltanTipos.isNotEmpty)
          Card(
            color: c.alerta.withValues(alpha: .1),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Text(
                'No hay equipos con calibración vigente de: ${f.faltanTipos.join(', ')}. Pide al supervisor que los dé de alta.',
              ),
            ),
          ),
        Seccion(
          icono: Icons.thermostat_rounded,
          titulo: 'Condiciones ambientales',
          child: Column(
            children: [
              InkWell(
                key: const Key('sesion-fecha'),
                onTap: () async {
                  final d = await showDatePicker(
                    context: context,
                    initialDate: _fecha,
                    firstDate: f.hoy.subtract(const Duration(days: 30)),
                    lastDate: f.hoy,
                    helpText: 'Fecha de la sesión',
                  );
                  if (d != null) setState(() => _fecha = d);
                },
                child: InputDecorator(
                  decoration: const InputDecoration(labelText: 'Fecha'),
                  child: Text(fechaCorta(_fecha)),
                ),
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      key: const Key('sesion-t'),
                      controller: _t,
                      keyboardType: const TextInputType.numberWithOptions(decimal: true),
                      decoration: const InputDecoration(labelText: 'Temperatura inicial', suffixText: '°C'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: TextField(
                      key: const Key('sesion-hr'),
                      controller: _hr,
                      keyboardType: const TextInputType.numberWithOptions(decimal: true),
                      decoration: const InputDecoration(labelText: 'Humedad relativa inicial', suffixText: '%'),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
        Seccion(
          icono: Icons.precision_manufacturing_rounded,
          titulo: 'Equipos y accesorios',
          child: Column(
            children: [
              for (final e in f.equipos)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: InputDecorator(
                    decoration: InputDecoration(labelText: e.etiqueta),
                    child: DropdownButton<int>(
                      key: Key('sesion-${e.campo}'),
                      isExpanded: true,
                      underline: const SizedBox.shrink(),
                      value: _equipos[e.campo],
                      hint: const Text('Elige…'),
                      items: [
                        for (final o in e.opciones)
                          DropdownMenuItem(
                            value: o.$1,
                            child: Text(o.$2, overflow: TextOverflow.ellipsis),
                          ),
                      ],
                      onChanged: (v) => setState(() => _equipos[e.campo] = v),
                    ),
                  ),
                ),
              TextField(
                key: const Key('sesion-usos'),
                controller: _usos,
                maxLength: 20,
                decoration: const InputDecoration(labelText: 'N.º de usos de neoprenos', hintText: 'Ej.: 59-60', counterText: ''),
              ),
            ],
          ),
        ),
        Seccion(
          icono: Icons.fact_check_rounded,
          titulo: 'Comprobación funcional',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final q in f.comprobacion)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('${q.$2}: ${q.$3}', style: const TextStyle(fontSize: 13)),
                      const SizedBox(height: 4),
                      SegmentedButton<String>(
                        key: Key('sesion-${q.$1}'),
                        emptySelectionAllowed: true,
                        showSelectedIcon: false,
                        segments: const [
                          ButtonSegment(value: '1', label: Text('Sí')),
                          ButtonSegment(value: '0', label: Text('No')),
                        ],
                        selected: _respuestas[q.$1] == null ? <String>{} : {_respuestas[q.$1]!},
                        onSelectionChanged: (s) =>
                            setState(() => s.isEmpty ? _respuestas.remove(q.$1) : _respuestas[q.$1] = s.first),
                      ),
                    ],
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _formCerrar(SesionRegistro s) {
    return ListView(
      key: const Key('form-cerrar-sesion'),
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
      children: [
        _errorCard(),
        Card(
          child: ListTile(
            leading: Icon(Icons.play_circle_fill_rounded, color: context.col.ok),
            title: Text(s.resumen),
            subtitle: Text(
              '${s.terminadas} probeta${s.terminadas == 1 ? '' : 's'} terminada${s.terminadas == 1 ? '' : 's'}'
              '${s.equipos.isEmpty ? '' : '\n${s.equipos.join(' · ')}'}',
            ),
          ),
        ),
        Seccion(
          icono: Icons.thermostat_rounded,
          titulo: 'Condiciones finales',
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  key: const Key('sesion-t-final'),
                  controller: _tFin,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: const InputDecoration(labelText: 'Temperatura final', suffixText: '°C'),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: TextField(
                  key: const Key('sesion-hr-final'),
                  controller: _hrFin,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: const InputDecoration(labelText: 'HR final', suffixText: '%'),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}
