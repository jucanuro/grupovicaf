import 'package:material_ui/material_ui.dart';

import '../formatos.dart';
import '../modelos/correo.dart';
import '../tema.dart';
import 'comunes.dart';

/// Una conversación en la bandeja (diseño aprobado 2026-12-03): remitente, asunto,
/// extracto de una línea, hora, punto de no leído y etiqueta de asignado. Alto mínimo 56 px.
class FilaHiloWidget extends StatelessWidget {
  const FilaHiloWidget({super.key, required this.fila, required this.alPulsar});
  final FilaHilo fila;
  final VoidCallback alPulsar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final f = fila;
    final peso = f.noLeido ? FontWeight.w700 : FontWeight.w500;
    final quien = f.enviado ? 'Para: ${f.contraparte.visible}' : f.contraparte.visible;
    return Semantics(
      button: true,
      label: '${f.noLeido ? 'No leído. ' : ''}De $quien. ${f.asunto}. ${fechaCorta(f.fecha)}',
      excludeSemantics: true,
      child: InkWell(
        onTap: alPulsar,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 56),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Avatar(f.contraparte),
              const SizedBox(width: 12),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Row(children: [
                    Expanded(
                      child: Text(
                        f.mensajes > 1 ? '$quien  (${f.mensajes})' : quien,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 15, fontWeight: peso, color: c.texto),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Text(fechaCorta(f.fecha),
                        style: TextStyle(
                            fontSize: 12,
                            color: f.noLeido ? c.acento : c.suave,
                            fontWeight: f.noLeido ? FontWeight.w700 : FontWeight.w400)),
                  ]),
                  const SizedBox(height: 2),
                  Row(children: [
                    Expanded(
                      child: Text(f.asunto.isEmpty ? '(sin asunto)' : f.asunto,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(fontSize: 14, fontWeight: peso, color: c.texto)),
                    ),
                    if (f.adjuntos) ...[const SizedBox(width: 6), Icon(Icons.attach_file, size: 15, color: c.suave)],
                    if (f.noLeido) ...[
                      const SizedBox(width: 8),
                      Container(width: 9, height: 9, decoration: BoxDecoration(color: c.acento, shape: BoxShape.circle)),
                    ],
                  ]),
                  const SizedBox(height: 2),
                  Text(f.extracto,
                      maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: c.suave)),
                  if (f.asignacion != null || f.estadoEnvio == 'fallido' || f.estadoEnvio == 'en_cola') ...[
                    const SizedBox(height: 6),
                    Wrap(spacing: 6, runSpacing: 4, children: [
                      if (f.estadoEnvio == 'fallido')
                        Chip2('Falló el envío', color: c.error, icono: Icons.error_outline),
                      if (f.estadoEnvio == 'en_cola') Chip2('Enviando…', color: c.suave, icono: Icons.schedule),
                      if (f.asignacion != null)
                        Chip2(
                          f.asignacion!.asignadoA.nombre,
                          color: f.asignacion!.atendido ? c.ok : c.alerta,
                          icono: f.asignacion!.atendido ? Icons.check_circle_outline : Icons.person_outline,
                        ),
                    ]),
                  ],
                ]),
              ),
            ]),
          ),
        ),
      ),
    );
  }
}
