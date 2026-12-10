import 'package:material_ui/material_ui.dart';

import '../servicios.dart';
import '../widgets/comunes.dart';
import 'mis_ensayos.dart';
import 'programa_dia.dart';
import 'proyectos.dart';

/// Pestaña Laboratorio = el panel de proyectos de escritorio [Decisión Gerente 2026-12-09]. Muestras, ensayos,
/// resultados e informes viven dentro de cada proyecto, donde se ve su etapa actual y la que sigue.
class PantallaLaboratorio extends StatelessWidget {
  const PantallaLaboratorio({super.key});

  @override
  Widget build(BuildContext context) {
    final u = context.sesion.usuario;
    final proyectos = u?.puede('proyectos.ver') ?? false;
    final programa = u?.puede('ensayos.ver') ?? false;
    final misEnsayos = u?.puede('ensayos.registrar') ?? false;
    if (!proyectos && !programa && !misEnsayos) {
      return const Scaffold(
        body: SafeArea(
          child: Vacio(
            icono: Icons.lock_outline_rounded,
            titulo: 'Sin acceso a proyectos',
            texto: 'Pide al administrador el permiso «Ver proyectos».',
          ),
        ),
      );
    }
    // Accesos del técnico, como el menú de escritorio: Programa del día y Resultados de ensayo (Mis ensayos).
    final accesos = Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
      child: Row(
        children: [
          if (programa)
            Expanded(
              child: FilledButton.tonalIcon(
                key: const Key('abrir-programa'),
                onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const PantallaProgramaDia())),
                icon: const Icon(Icons.event_note_rounded, size: 18),
                label: const Text('Programa del día'),
              ),
            ),
          if (programa && misEnsayos) const SizedBox(width: 8),
          if (misEnsayos)
            Expanded(
              child: FilledButton.tonalIcon(
                key: const Key('abrir-mis-ensayos'),
                onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const PantallaMisEnsayos())),
                icon: const Icon(Icons.hardware_rounded, size: 18),
                label: const Text('Mis ensayos'),
              ),
            ),
        ],
      ),
    );
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
              child: Text(proyectos ? 'Proyectos' : 'Laboratorio', style: Theme.of(context).textTheme.headlineSmall),
            ),
            if (programa || misEnsayos) accesos,
            if (proyectos) const Expanded(child: PanelProyectos()),
          ],
        ),
      ),
    );
  }
}
