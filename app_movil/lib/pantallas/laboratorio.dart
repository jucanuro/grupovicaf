import 'package:material_ui/material_ui.dart';

import '../servicios.dart';
import '../widgets/comunes.dart';
import 'lista_recepciones.dart';
import 'proyectos.dart';

/// Pestaña Laboratorio: el panel de proyectos de escritorio y, según el permiso, la lista de muestras
/// [Decisión Gerente 2026-12-09]. Después entrarán ensayos, resultados e informes.
class PantallaLaboratorio extends StatefulWidget {
  const PantallaLaboratorio({super.key});

  @override
  State<PantallaLaboratorio> createState() => _PantallaLaboratorioState();
}

class _PantallaLaboratorioState extends State<PantallaLaboratorio> {
  String? _seccion;

  @override
  Widget build(BuildContext context) {
    final u = context.sesion.usuario;
    final secciones = [
      if (u?.puede('proyectos.ver') ?? false) ('proyectos', 'Proyectos', Icons.folder_rounded),
      if (u?.puede('muestras.ver') ?? false) ('muestras', 'Muestras', Icons.science_rounded),
    ];
    if (secciones.isEmpty) {
      return const Scaffold(
        body: SafeArea(
          child: Vacio(
            icono: Icons.lock_outline_rounded,
            titulo: 'Sin acceso al laboratorio',
            texto: 'Pide al administrador el permiso «Ver proyectos».',
          ),
        ),
      );
    }
    final actual = secciones.any((s) => s.$1 == _seccion) ? _seccion! : secciones.first.$1;
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 16, 20, 4),
              child: Text(
                secciones.firstWhere((s) => s.$1 == actual).$2 == 'Proyectos' ? 'Proyectos' : 'Recepciones',
                style: Theme.of(context).textTheme.headlineSmall,
              ),
            ),
            if (secciones.length > 1)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 4, 16, 6),
                child: SegmentedButton<String>(
                  key: const Key('secciones-laboratorio'),
                  showSelectedIcon: false,
                  segments: [for (final s in secciones) ButtonSegment(value: s.$1, label: Text(s.$2), icon: Icon(s.$3))],
                  selected: {actual},
                  onSelectionChanged: (v) => setState(() => _seccion = v.first),
                ),
              ),
            Expanded(child: actual == 'proyectos' ? const PanelProyectos() : const ListaRecepciones()),
          ],
        ),
      ),
    );
  }
}
