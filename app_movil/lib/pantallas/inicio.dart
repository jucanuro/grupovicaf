import 'package:material_ui/material_ui.dart';

import '../servicios.dart';
import 'agenda.dart';
import 'bandeja.dart';
import 'bandeja_estado.dart';
import 'mas.dart';
import 'pendientes.dart';

/// Pantalla principal: barra inferior con Correo (contador de no leídos), Pendientes y Más.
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
      body: IndexedStack(
        index: _pestana,
        children: [
          PantallaBandeja(estado: b, alMenu: () => _andamio.currentState?.openDrawer()),
          _agendaAbierta ? const PantallaAgenda() : const SizedBox(),
          // Pendientes se vuelve a pedir cada vez que se abre: así no muestra plazos viejos.
          _pestana == 2 ? PantallaPendientes(alCambiar: b.refrescar) : const SizedBox(),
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
                  if (i == 1) _agendaAbierta = true;
                }),
                destinations: [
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
                    icon: Icon(Icons.calendar_month_outlined),
                    selectedIcon: Icon(Icons.calendar_month_rounded),
                    label: 'Agenda',
                  ),
                  const NavigationDestination(
                    icon: Icon(Icons.task_alt_outlined),
                    selectedIcon: Icon(Icons.task_alt_rounded),
                    label: 'Pendientes',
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
