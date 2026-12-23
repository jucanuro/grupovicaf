import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'login.dart';
import 'capacitaciones/portal.dart';
import 'pendientes.dart';

/// Perfil, apariencia (sistema, claro u oscuro), firmas del correo y cerrar sesión.
class PantallaMas extends StatefulWidget {
  const PantallaMas({super.key});

  @override
  State<PantallaMas> createState() => _PantallaMasState();
}

class _PantallaMasState extends State<PantallaMas> {
  List<Firma>? _firmas;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_firmas == null) _cargarFirmas();
  }

  Future<void> _cargarFirmas() async {
    try {
      final f = await context.correo.firmas();
      if (mounted) setState(() => _firmas = f);
    } on ApiError {
      if (mounted) setState(() => _firmas = const []);
    }
  }

  Future<void> _salir() async {
    final sesion = context.sesion;
    final ok = await confirmar(
      context,
      '¿Cerrar sesión?',
      texto: 'Dejarás de recibir avisos en este celular.',
      si: 'Cerrar sesión',
    );
    if (ok) await sesion.salir();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final u = context.sesion.usuario;
    final control = context.controlTema;
    final nombre = (u?.nombreCompleto.isNotEmpty ?? false) ? u!.nombreCompleto : (u?.username ?? '');
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
          children: [
            Text('Más', style: Theme.of(context).textTheme.headlineSmall),
            const SizedBox(height: 16),
            Container(
              padding: const EdgeInsets.all(18),
              decoration: BoxDecoration(
                gradient: c.degradado,
                borderRadius: BorderRadius.circular(24),
                boxShadow: [BoxShadow(color: c.marca.withValues(alpha: .35), blurRadius: 24, offset: const Offset(0, 10))],
              ),
              child: Row(
                children: [
                  Container(
                    width: 56,
                    height: 56,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(color: Colors.white.withValues(alpha: .2), shape: BoxShape.circle),
                    child: Text(
                      Persona(nombre: nombre, correo: u?.email ?? '').iniciales,
                      style: const TextStyle(color: Colors.white, fontSize: 20, fontWeight: FontWeight.w800),
                    ),
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          nombre,
                          style: const TextStyle(color: Colors.white, fontSize: 18, fontWeight: FontWeight.w800),
                        ),
                        if ((u?.email ?? '').isNotEmpty)
                          Text(u!.email, style: TextStyle(color: Colors.white.withValues(alpha: .85), fontSize: 13)),
                      ],
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 16),
            Card(
              child: ListTile(
                leading: IconoTonal(Icons.task_alt_rounded, tamano: 38, color: tono(context, const Color(0xFFEA580C))),
                title: const Text('Pendientes'),
                subtitle: const Text('Plazos de conversaciones y tareas del correo'),
                trailing: const Icon(Icons.chevron_right_rounded),
                onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const PantallaPendientes())),
              ),
            ),
            const SizedBox(height: 8),
            Card(
              child: ListTile(
                key: const Key('mas-capacitaciones'),
                leading: IconoTonal(Icons.school_rounded, tamano: 38, color: tono(context, const Color(0xFF0D9488))),
                title: const Text('Capacitaciones'),
                subtitle: const Text('Evaluaciones, capacitaciones a tu cargo y plan de RR. HH.'),
                trailing: const Icon(Icons.chevron_right_rounded),
                onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const PantallaCapacitaciones())),
              ),
            ),
            const SizedBox(height: 16),
            Seccion(
              icono: Icons.palette_rounded,
              color: const Color(0xFF7C3AED),
              titulo: 'Apariencia',
              child: ListenableBuilder(
                listenable: control,
                builder: (_, _) => SizedBox(
                  width: double.infinity,
                  child: SegmentedButton<ThemeMode>(
                    showSelectedIcon: false,
                    style: SegmentedButton.styleFrom(
                      padding: const EdgeInsets.symmetric(horizontal: 4),
                      textStyle: const TextStyle(fontFamily: 'Figtree', fontSize: 13.5, fontWeight: FontWeight.w600),
                    ),
                    segments: const [
                      ButtonSegment(value: ThemeMode.system, label: Text('Sistema')),
                      ButtonSegment(value: ThemeMode.light, label: Text('Claro')),
                      ButtonSegment(value: ThemeMode.dark, label: Text('Oscuro')),
                    ],
                    selected: {control.modo},
                    onSelectionChanged: (s) => control.cambiar(s.first),
                  ),
                ),
              ),
            ),
            const SizedBox(height: 12),
            Seccion(
              icono: Icons.draw_rounded,
              color: const Color(0xFFEA580C),
              titulo: 'Mis firmas',
              contador: _firmas?.length,
              child: _firmas == null
                  ? const LinearProgressIndicator()
                  : _firmas!.isEmpty
                  ? Text('No tienes firmas. Se crean en el correo web.', style: TextStyle(color: c.suave))
                  : Column(
                      children: [
                        for (final f in _firmas!)
                          ListTile(
                            contentPadding: EdgeInsets.zero,
                            title: Text(f.nombre, style: const TextStyle(fontWeight: FontWeight.w600)),
                            subtitle: Text(
                              [
                                f.cuenta ?? 'Todas las cuentas',
                                if (f.texto.isNotEmpty) f.texto.replaceAll('\n', ' · '),
                              ].join(' — '),
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        Align(
                          alignment: Alignment.centerLeft,
                          child: Text('Para editarlas usa el correo web.', style: TextStyle(fontSize: 12.5, color: c.suave)),
                        ),
                      ],
                    ),
            ),
            const SizedBox(height: 12),
            Card(
              child: Column(
                children: [
                  ListTile(
                    leading: IconoTonal(Icons.password_rounded, tamano: 38, color: tono(context, const Color(0xFF0D9488))),
                    title: const Text('Cambiar contraseña'),
                    trailing: const Icon(Icons.chevron_right_rounded),
                    onTap: () => Navigator.push(
                      context,
                      MaterialPageRoute(builder: (_) => const PantallaCambiarClave(obligatoria: false)),
                    ),
                  ),
                  Divider(height: 1, indent: 66, color: c.borde),
                  ListTile(
                    leading: IconoTonal(Icons.logout_rounded, color: c.error, tamano: 38),
                    title: Text(
                      'Cerrar sesión',
                      style: TextStyle(color: c.error, fontWeight: FontWeight.w600),
                    ),
                    onTap: _salir,
                  ),
                ],
              ),
            ),
            const SizedBox(height: 20),
            Center(
              child: Text('VICAF · Grupo VICAF, Cajamarca', style: TextStyle(fontSize: 12, color: c.suave)),
            ),
          ],
        ),
      ),
    );
  }
}
