import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'hilo.dart';

/// Plazos de conversaciones y tareas del correo (como «Vencimientos» de la web), vencidos primero.
class PantallaPendientes extends StatefulWidget {
  const PantallaPendientes({super.key, this.alCambiar});
  final VoidCallback? alCambiar;

  @override
  State<PantallaPendientes> createState() => _PantallaPendientesState();
}

class _PantallaPendientesState extends State<PantallaPendientes> {
  List<Vencimiento>? _lista;
  ApiError? _error;
  bool _mios = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_lista == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final l = await context.correo.vencimientos(mios: _mios);
      if (mounted) setState(() => _lista = l);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _hecha(Vencimiento v) async {
    try {
      await context.correo.marcarTarea(v.hiloId, v.tareaId!, true);
      if (!mounted) return;
      setState(() => _lista!.remove(v));
      avisar(context, 'Tarea hecha');
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    }
  }

  Future<void> _abrir(Vencimiento v) async {
    final cambio = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => PantallaHilo(hiloId: v.hiloId)));
    if (cambio == true) {
      widget.alCambiar?.call();
      _cargar();
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final l = _lista;
    final vencidos = l?.where((v) => v.vencido).length ?? 0;
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: EdgeInsets.fromLTRB(Navigator.canPop(context) ? 4 : 20, 16, 20, 4),
              child: Row(
                children: [
                  if (Navigator.canPop(context)) const BackButton(),
                  Text('Pendientes', style: Theme.of(context).textTheme.headlineSmall),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
              child: Text(
                l == null
                    ? 'Plazos de conversaciones y tareas'
                    : vencidos > 0
                    ? '$vencidos vencido${vencidos == 1 ? '' : 's'} · ${l.length} en total'
                    : '${l.length} con plazo',
                style: TextStyle(color: vencidos > 0 ? c.error : c.suave, fontWeight: FontWeight.w500),
              ),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: SegmentedButton<bool>(
                showSelectedIcon: false,
                segments: const [
                  ButtonSegment(value: false, label: Text('Todos'), icon: Icon(Icons.groups_rounded)),
                  ButtonSegment(value: true, label: Text('Míos'), icon: Icon(Icons.person_rounded)),
                ],
                selected: {_mios},
                onSelectionChanged: (s) {
                  setState(() {
                    _mios = s.first;
                    _lista = null;
                  });
                  _cargar();
                },
              ),
            ),
            const SizedBox(height: 8),
            Expanded(child: _cuerpo()),
          ],
        ),
      ),
    );
  }

  Widget _cuerpo() {
    final c = context.col;
    if (_error != null) {
      return Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar);
    }
    final l = _lista;
    if (l == null) return const EsqueletoBandeja(filas: 5);
    if (l.isEmpty) {
      return RefreshIndicator(
        onRefresh: _cargar,
        child: ListView(
          children: const [
            SizedBox(height: 60),
            Vacio(icono: Icons.celebration_rounded, titulo: 'Nada pendiente', texto: 'No hay plazos ni tareas por vencer.'),
          ],
        ),
      );
    }
    return RefreshIndicator(
      onRefresh: _cargar,
      child: ListView.separated(
        padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
        itemCount: l.length,
        separatorBuilder: (_, _) => const SizedBox(height: 8),
        itemBuilder: (_, i) {
          final v = l[i];
          final color = v.vencido ? c.error : colorPrioridad(c, v.prioridad);
          return Card(
            child: InkWell(
              borderRadius: BorderRadius.circular(20),
              onTap: () => _abrir(v),
              child: Padding(
                padding: const EdgeInsets.fromLTRB(14, 12, 8, 12),
                child: Row(
                  children: [
                    IconoTonal(v.esTarea ? Icons.checklist_rounded : Icons.forum_rounded, color: color, tamano: 40),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            v.titulo.isEmpty ? '(sin asunto)' : v.titulo,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontWeight: FontWeight.w700, color: c.texto),
                          ),
                          const SizedBox(height: 5),
                          Wrap(
                            spacing: 6,
                            runSpacing: 4,
                            children: [
                              Chip2(textoPlazo(v.venceEn), color: v.vencido ? c.error : c.suave, icono: Icons.alarm_rounded),
                              if (v.prioridad == 'alta')
                                Chip2('Alta', color: c.error, icono: Icons.keyboard_double_arrow_up_rounded),
                              if (v.responsable != null) Chip2(v.responsable!, color: c.acento, icono: Icons.person_rounded),
                              Chip2(v.cuenta, color: c.suave, icono: Icons.alternate_email_rounded),
                            ],
                          ),
                        ],
                      ),
                    ),
                    if (v.esTarea && v.tareaId != null)
                      IconButton(
                        tooltip: 'Marcar hecha',
                        icon: Icon(Icons.check_circle_outline_rounded, color: c.ok),
                        onPressed: () => _hecha(v),
                      ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}
