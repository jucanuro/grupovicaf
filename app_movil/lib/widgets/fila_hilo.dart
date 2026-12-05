import 'package:material_ui/material_ui.dart';

import '../formatos.dart';
import '../modelos/correo.dart';
import '../tema.dart';
import 'comunes.dart';

/// Una conversación en la bandeja: avatar, remitente, asunto, extracto, hora, punto de no leído,
/// fijada, vencida, etiquetas y responsable. Deslizar archiva (→) o elimina (←) si se puede gestionar.
class FilaHiloWidget extends StatelessWidget {
  const FilaHiloWidget({
    super.key,
    required this.fila,
    required this.alPulsar,
    this.alMantener,
    this.marcada = false,
    this.alDeslizar,
  });
  final FilaHilo fila;
  final VoidCallback alPulsar;
  final VoidCallback? alMantener;
  final bool marcada;

  /// 'archivar' o 'eliminar'; null = no se desliza (solo lectura o en selección).
  final Future<bool> Function(String accion)? alDeslizar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final f = fila;
    final peso = f.noLeido ? FontWeight.w800 : FontWeight.w600;
    final quien = f.borrador
        ? 'Borrador'
        : f.enviado
        ? 'Para: ${f.contraparte.visible}'
        : f.contraparte.visible;
    final a = f.asignacion;
    final chips = <Widget>[
      if (f.estadoEnvio == 'fallido') Chip2('Falló el envío', color: c.error, icono: Icons.error_rounded),
      if (f.estadoEnvio == 'en_cola') Chip2('Enviando…', color: c.suave, icono: Icons.schedule_rounded),
      if (f.vencido) Chip2(a?.venceEn != null ? textoPlazo(a!.venceEn!) : 'Vencido', color: c.error, icono: Icons.alarm_rounded),
      if (a != null && a.prioridad == 'alta') Chip2('Alta', color: c.error, icono: Icons.keyboard_double_arrow_up_rounded),
      if (a != null && a.asignadoA != null)
        Chip2(
          a.asignadoA!.nombre,
          color: colorEstado(c, a.estado),
          icono: a.atendido ? Icons.check_circle_rounded : Icons.person_rounded,
        ),
      if (a != null && a.asignadoA == null && a.estado != 'pendiente') Chip2(a.estadoVisible, color: colorEstado(c, a.estado)),
      for (final e in f.etiquetas) PastillaEtiqueta(e),
      for (final t in f.tiposAdjunto) Chip2(t, color: c.suave, icono: Icons.attach_file_rounded, relleno: false),
    ];
    final contenido = Semantics(
      button: true,
      selected: marcada,
      label: '${f.noLeido ? 'No leído. ' : ''}${f.fijado ? 'Fijada. ' : ''}De $quien. ${f.asunto}. ${fechaCorta(f.fecha)}',
      excludeSemantics: true,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 160),
        margin: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
        decoration: BoxDecoration(
          color: marcada ? c.acentoSuave : (f.noLeido ? c.superficie : Colors.transparent),
          borderRadius: BorderRadius.circular(18),
          border: Border.all(color: marcada ? c.acento.withValues(alpha: .4) : (f.noLeido ? c.borde : Colors.transparent)),
        ),
        child: Material(
          color: Colors.transparent,
          child: InkWell(
            borderRadius: BorderRadius.circular(18),
            onTap: alPulsar,
            onLongPress: alMantener,
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 56),
              child: Padding(
                padding: const EdgeInsets.fromLTRB(10, 12, 12, 12),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    GestureDetector(
                      onTap: alMantener,
                      child: Avatar(f.contraparte, marcado: marcada),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              if (f.fijado) ...[
                                Icon(Icons.push_pin_rounded, size: 14, color: c.acento),
                                const SizedBox(width: 4),
                              ],
                              Expanded(
                                child: Text(
                                  quien,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 15, fontWeight: peso, color: f.borrador ? c.error : c.texto),
                                ),
                              ),
                              if (f.mensajes > 1) ...[
                                Container(
                                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
                                  decoration: BoxDecoration(color: c.superficie2, borderRadius: BorderRadius.circular(8)),
                                  child: Text(
                                    '${f.mensajes}',
                                    style: TextStyle(fontSize: 11, color: c.suave, fontWeight: FontWeight.w700),
                                  ),
                                ),
                                const SizedBox(width: 6),
                              ],
                              Text(
                                fechaCorta(f.fecha),
                                style: TextStyle(
                                  fontSize: 12,
                                  color: f.noLeido ? c.acento : c.suave,
                                  fontWeight: f.noLeido ? FontWeight.w700 : FontWeight.w500,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 3),
                          Row(
                            children: [
                              Expanded(
                                child: Text(
                                  f.asunto.isEmpty ? '(sin asunto)' : f.asunto,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(
                                    fontSize: 14,
                                    fontWeight: f.noLeido ? FontWeight.w700 : FontWeight.w500,
                                    color: c.texto,
                                  ),
                                ),
                              ),
                              if (f.adjuntos && f.tiposAdjunto.isEmpty) ...[
                                const SizedBox(width: 6),
                                Icon(Icons.attach_file_rounded, size: 15, color: c.suave),
                              ],
                              if (f.noLeido) ...[
                                const SizedBox(width: 8),
                                Container(
                                  width: 10,
                                  height: 10,
                                  decoration: BoxDecoration(gradient: c.degradado, shape: BoxShape.circle),
                                ),
                              ],
                            ],
                          ),
                          const SizedBox(height: 2),
                          Text(
                            f.extracto,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontSize: 13, color: c.suave),
                          ),
                          if (chips.isNotEmpty) ...[const SizedBox(height: 8), Wrap(spacing: 6, runSpacing: 6, children: chips)],
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
    if (alDeslizar == null) return contenido;
    return Dismissible(
      key: ValueKey('fila-${f.id}'),
      background: _Fondo(color: c.ok, icono: Icons.archive_rounded, texto: 'Archivar', izquierda: true),
      secondaryBackground: _Fondo(color: c.error, icono: Icons.delete_rounded, texto: 'Eliminar', izquierda: false),
      confirmDismiss: (dir) => alDeslizar!(dir == DismissDirection.startToEnd ? 'archivar' : 'eliminar'),
      child: contenido,
    );
  }
}

class _Fondo extends StatelessWidget {
  const _Fondo({required this.color, required this.icono, required this.texto, required this.izquierda});
  final Color color;
  final IconData icono;
  final String texto;
  final bool izquierda;

  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
    padding: const EdgeInsets.symmetric(horizontal: 24),
    alignment: izquierda ? Alignment.centerLeft : Alignment.centerRight,
    decoration: BoxDecoration(color: color.withValues(alpha: .16), borderRadius: BorderRadius.circular(18)),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icono, color: color),
        const SizedBox(width: 8),
        Text(
          texto,
          style: TextStyle(color: color, fontWeight: FontWeight.w700),
        ),
      ],
    ),
  );
}
