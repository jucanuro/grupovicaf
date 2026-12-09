import 'package:material_ui/material_ui.dart';

import '../servicios.dart';
import '../widgets/comunes.dart';
import 'proyectos.dart';

/// Pestaña Laboratorio = el panel de proyectos de escritorio [Decisión Gerente 2026-12-09]. Muestras, ensayos,
/// resultados e informes viven dentro de cada proyecto, donde se ve su etapa actual y la que sigue.
class PantallaLaboratorio extends StatelessWidget {
  const PantallaLaboratorio({super.key});

  @override
  Widget build(BuildContext context) {
    if (!(context.sesion.usuario?.puede('proyectos.ver') ?? false)) {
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
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
              child: Text('Proyectos', style: Theme.of(context).textTheme.headlineSmall),
            ),
            const Expanded(child: PanelProyectos()),
          ],
        ),
      ),
    );
  }
}
