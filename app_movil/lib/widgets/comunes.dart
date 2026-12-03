import 'package:material_ui/material_ui.dart';

import '../modelos/correo.dart';
import '../tema.dart';

/// Avatar con iniciales; el color sale del correo para que cada remitente tenga siempre el mismo.
class Avatar extends StatelessWidget {
  const Avatar(this.persona, {super.key, this.tamano = 40});
  final Persona persona;
  final double tamano;

  static const _paleta = [
    Color(0xFF1D4ED8), Color(0xFF0F766E), Color(0xFF7C3AED), Color(0xFFB45309),
    Color(0xFFBE123C), Color(0xFF15803D), Color(0xFF0369A1), Color(0xFF4D7C0F),
  ];

  @override
  Widget build(BuildContext context) {
    final color = _paleta[persona.correo.codeUnits.fold<int>(0, (a, b) => a + b) % _paleta.length];
    return ExcludeSemantics(
      child: CircleAvatar(
        radius: tamano / 2,
        backgroundColor: color.withValues(alpha: .14),
        child: Text(persona.iniciales,
            style: TextStyle(color: color, fontWeight: FontWeight.w700, fontSize: tamano * .36)),
      ),
    );
  }
}

/// Etiqueta pequeña: asignado, atendido, tipo de adjunto, «Falló el envío»…
class Chip2 extends StatelessWidget {
  const Chip2(this.texto, {super.key, required this.color, this.icono});
  final String texto;
  final Color color;
  final IconData? icono;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
      decoration: BoxDecoration(
        color: color.withValues(alpha: .12),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        if (icono != null) ...[Icon(icono, size: 12, color: color), const SizedBox(width: 3)],
        Flexible(
          child: Text(texto,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 11.5, color: color, fontWeight: FontWeight.w600)),
        ),
      ]),
    );
  }
}

/// Estado vacío o de error, centrado, con acción opcional.
class Vacio extends StatelessWidget {
  const Vacio({super.key, required this.icono, required this.titulo, this.texto, this.accion, this.alPulsar});
  final IconData icono;
  final String titulo;
  final String? texto;
  final String? accion;
  final VoidCallback? alPulsar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Icon(icono, size: 48, color: c.suave),
          const SizedBox(height: 12),
          Text(titulo,
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600, color: c.texto)),
          if (texto != null) ...[
            const SizedBox(height: 6),
            Text(texto!, textAlign: TextAlign.center, style: TextStyle(color: c.suave)),
          ],
          if (accion != null) ...[
            const SizedBox(height: 16),
            OutlinedButton(onPressed: alPulsar, child: Text(accion!)),
          ],
        ]),
      ),
    );
  }
}

/// Filas grises mientras carga la bandeja (mismo alto que una fila real: sin saltos).
class EsqueletoBandeja extends StatelessWidget {
  const EsqueletoBandeja({super.key, this.filas = 8});
  final int filas;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    Widget barra(double ancho, double alto) => Container(
          width: ancho,
          height: alto,
          decoration: BoxDecoration(color: c.esqueleto, borderRadius: BorderRadius.circular(4)),
        );
    return Semantics(
      label: 'Cargando correos',
      child: ListView.builder(
        physics: const NeverScrollableScrollPhysics(),
        itemCount: filas,
        itemBuilder: (_, i) => Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
          child: Row(children: [
            CircleAvatar(radius: 20, backgroundColor: c.esqueleto),
            const SizedBox(width: 12),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [barra(110 + (i % 3) * 30, 12), const Spacer(), barra(36, 10)]),
                const SizedBox(height: 8),
                barra(200 + (i % 2) * 40, 11),
                const SizedBox(height: 6),
                barra(240, 10),
              ]),
            ),
          ]),
        ),
      ),
    );
  }
}

void avisar(BuildContext context, String texto, {bool error = false}) {
  final m = ScaffoldMessenger.of(context);
  m.hideCurrentSnackBar();
  m.showSnackBar(SnackBar(
    content: Text(texto),
    backgroundColor: error ? context.col.error : null,
    behavior: SnackBarBehavior.floating,
  ));
}
