import 'package:material_ui/material_ui.dart';

import '../servicios.dart';
import 'agenda.dart';
import 'bandeja.dart';
import 'bandeja_estado.dart';
import 'dashboard.dart';
import 'mas.dart';
import 'laboratorio.dart';

/// Pantalla principal: barra inferior con Inicio (dashboard del LIMS), Correo (contador de no leídos), Laboratorio,
/// Agenda y Más. [Decisión Gerente 2026-12-09] la app abre en Inicio; Pendientes pasó al menú del correo y a Más.
class PantallaInicio extends StatefulWidget {
  const PantallaInicio({super.key});

  @override
  State<PantallaInicio> createState() => _PantallaInicioState();
}

class _PantallaInicioState extends State<PantallaInicio> {
  BandejaEstado? _bandeja;
  int _pestana = 0;
  final _andamio = GlobalKey<ScaffoldState>();
  bool _agendaAbierta = false; // se pide al abrirla por primera vez y luego se conserva
  bool _labAbierto = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _bandeja ??= BandejaEstado(context.correo)..iniciar();
  }

  @override
  void dispose() {
    _bandeja?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final b = _bandeja!;
    return Scaffold(
      key: _andamio,
      drawer: CajonCorreo(estado: b),
      drawerEnableOpenDragGesture: _pestana == 1,
      body: IndexedStack(
        index: _pestana,
        children: [
          const PantallaDashboard(),
          PantallaBandeja(estado: b, alMenu: () => _andamio.currentState?.openDrawer()),
          _labAbierto ? const PantallaLaboratorio() : const SizedBox(),
          _agendaAbierta ? const PantallaAgenda() : const SizedBox(),
          const PantallaMas(),
        ],
      ),
      bottomNavigationBar: ListenableBuilder(
        listenable: b,
        builder: (context, _) => b.seleccionando
            ? const SizedBox.shrink()
            : NavigationBar(
                selectedIndex: _pestana,
                onDestinationSelected: (i) => setState(() {
                  _pestana = i;
                  if (i == 2) _labAbierto = true;
                  if (i == 3) _agendaAbierta = true;
                }),
                destinations: [
                  const NavigationDestination(
                    icon: Icon(Icons.space_dashboard_outlined),
                    selectedIcon: Icon(Icons.space_dashboard_rounded),
                    label: 'Inicio',
                  ),
                  NavigationDestination(
                    icon: Badge(
                      isLabelVisible: b.noLeidosTotal > 0,
                      label: Text(b.noLeidosTotal > 99 ? '99+' : '${b.noLeidosTotal}'),
                      child: const Icon(Icons.mail_outline_rounded),
                    ),
                    selectedIcon: Badge(
                      isLabelVisible: b.noLeidosTotal > 0,
                      label: Text(b.noLeidosTotal > 99 ? '99+' : '${b.noLeidosTotal}'),
                      child: const Icon(Icons.mail_rounded),
                    ),
                    label: 'Correo',
                  ),
                  const NavigationDestination(
                    icon: Icon(Icons.science_outlined),
                    selectedIcon: Icon(Icons.science_rounded),
                    label: 'Laboratorio',
                  ),
                  const NavigationDestination(
                    icon: Icon(Icons.calendar_month_outlined),
                    selectedIcon: Icon(Icons.calendar_month_rounded),
                    label: 'Agenda',
                  ),
                  const NavigationDestination(
                    icon: Icon(Icons.grid_view_outlined),
                    selectedIcon: Icon(Icons.grid_view_rounded),
                    label: 'Más',
                  ),
                ],
              ),
      ),
    );
  }
}
