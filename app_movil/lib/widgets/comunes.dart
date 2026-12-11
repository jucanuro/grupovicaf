import 'package:material_ui/material_ui.dart';

import '../formatos.dart';
import '../modelos/correo.dart';
import '../tema.dart';

/// Avatar con iniciales; el color sale del correo para que cada remitente tenga siempre el mismo.
class Avatar extends StatelessWidget {
  const Avatar(this.persona, {super.key, this.tamano = 42, this.marcado = false});
  final Persona persona;
  final double tamano;

  /// En modo selección: check en lugar de las iniciales.
  final bool marcado;

  static const _paleta = [
    Color(0xFF3B6FE0),
    Color(0xFF0F9488),
    Color(0xFF7E57D6),
    Color(0xFFD9822B),
    Color(0xFFD9466B),
    Color(0xFF2E9D57),
    Color(0xFF0F8FC4),
    Color(0xFF9B4FD0),
  ];

  static Color colorDe(String correo) => _paleta[correo.codeUnits.fold<int>(0, (a, b) => a + b) % _paleta.length];

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final color = colorDe(persona.correo);
    return ExcludeSemantics(
      child: AnimatedSwitcher(
        duration: const Duration(milliseconds: 180),
        transitionBuilder: (w, a) => ScaleTransition(scale: a, child: w),
        child: marcado
            ? Container(
                key: const ValueKey('marcado'),
                width: tamano,
                height: tamano,
                decoration: BoxDecoration(color: c.marca, shape: BoxShape.circle),
                child: Icon(Icons.check_rounded, color: Colors.white, size: tamano * .55),
              )
            : Container(
                key: const ValueKey('iniciales'),
                width: tamano,
                height: tamano,
                alignment: Alignment.center,
                decoration: BoxDecoration(shape: BoxShape.circle, color: context.oscuro ? color.withValues(alpha: .85) : color),
                child: Text(
                  persona.iniciales,
                  style: TextStyle(color: Colors.white, fontWeight: FontWeight.w600, fontSize: tamano * .4),
                ),
              ),
      ),
    );
  }
}

/// Etiqueta pequeña tipo píldora: asignado, estado, tipo de adjunto, «Falló el envío»…
class Chip2 extends StatelessWidget {
  const Chip2(this.texto, {super.key, required this.color, this.icono, this.relleno = true});
  final String texto;
  final Color color;
  final IconData? icono;
  final bool relleno;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: relleno ? color.withValues(alpha: context.oscuro ? .18 : .1) : null,
        border: relleno ? null : Border.all(color: color.withValues(alpha: .5)),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icono != null) ...[Icon(icono, size: 13, color: color), const SizedBox(width: 4)],
          Flexible(
            child: Text(
              texto,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 11.5, color: color, fontWeight: FontWeight.w600, letterSpacing: .1),
            ),
          ),
        ],
      ),
    );
  }
}

/// Etiqueta del correo (Rotura de probetas, Queja…) con su color.
class PastillaEtiqueta extends StatelessWidget {
  const PastillaEtiqueta(this.etiqueta, {super.key});
  final Etiqueta etiqueta;

  @override
  Widget build(BuildContext context) {
    final base = Color(etiqueta.argb);
    final color = context.oscuro ? Color.lerp(base, Colors.white, .4)! : base;
    return Chip2(etiqueta.nombre, color: color, icono: Icons.sell_rounded);
  }
}

/// Estado vacío o de error, centrado, con ilustración tonal y acción opcional.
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
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 88,
              height: 88,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                gradient: LinearGradient(colors: [c.acentoSuave, c.superficie2]),
              ),
              child: Icon(icono, size: 40, color: c.acento),
            ),
            const SizedBox(height: 16),
            Text(
              titulo,
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700, color: c.texto),
            ),
            if (texto != null) ...[
              const SizedBox(height: 6),
              Text(
                texto!,
                textAlign: TextAlign.center,
                style: TextStyle(color: c.suave, height: 1.4),
              ),
            ],
            if (accion != null) ...[const SizedBox(height: 18), FilledButton.tonal(onPressed: alPulsar, child: Text(accion!))],
          ],
        ),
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
      decoration: BoxDecoration(color: c.esqueleto, borderRadius: BorderRadius.circular(6)),
    );
    return Semantics(
      label: 'Cargando correos',
      child: ListView.builder(
        physics: const NeverScrollableScrollPhysics(),
        itemCount: filas,
        itemBuilder: (_, i) => Padding(
          padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
          child: Row(
            children: [
              CircleAvatar(radius: 21, backgroundColor: c.esqueleto),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(children: [barra(110 + (i % 3) * 30, 12), const Spacer(), barra(36, 10)]),
                    const SizedBox(height: 9),
                    barra(200 + (i % 2) * 40, 11),
                    const SizedBox(height: 7),
                    barra(240, 10),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Tarjeta de sección (Seguimiento, Tareas, Notas…): icono tonal, título y acción a la derecha.
class Seccion extends StatelessWidget {
  const Seccion({
    super.key,
    required this.icono,
    required this.titulo,
    required this.child,
    this.accion,
    this.contador,
    this.color,
  });
  final IconData icono;

  /// Color del icono; sin él, el de `IconoTonal.colorDe`.
  final Color? color;
  final String titulo;
  final Widget child;
  final Widget? accion;
  final int? contador;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 14, 12, 14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                IconoTonal(icono, tamano: 34, color: color == null ? null : tono(context, color!)),
                const SizedBox(width: 10),
                Flexible(
                  child: Text(
                    titulo,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w700, color: c.texto),
                  ),
                ),
                if (contador != null && contador! > 0) ...[const SizedBox(width: 8), Chip2('$contador', color: c.acento)],
                const Spacer(),
                ?accion,
              ],
            ),
            const SizedBox(height: 10),
            child,
          ],
        ),
      ),
    );
  }
}

/// Icono en un cuadro redondeado con fondo tonal. Sin color, toma uno de `tonosIconos` según el icono:
/// así cada sección tiene siempre el mismo color propio.
class IconoTonal extends StatelessWidget {
  const IconoTonal(this.icono, {super.key, this.color, this.tamano = 40});
  final IconData icono;
  final Color? color;
  final double tamano;

  static Color colorDe(IconData i) => tonosIconos[i.codePoint % tonosIconos.length];

  @override
  Widget build(BuildContext context) {
    final col = color ?? tono(context, colorDe(icono));
    return Container(
      width: tamano,
      height: tamano,
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [
            col.withValues(alpha: context.oscuro ? .28 : .16),
            col.withValues(alpha: context.oscuro ? .14 : .07),
          ],
        ),
        borderRadius: BorderRadius.circular(tamano * .32),
        border: Border.all(color: col.withValues(alpha: context.oscuro ? .28 : .12)),
      ),
      child: Icon(icono, color: col, size: tamano * .52),
    );
  }
}

/// Botón principal con degradado (Redactar, Enviar, Continuar…).
class BotonDegradado extends StatelessWidget {
  const BotonDegradado({
    super.key,
    required this.texto,
    required this.icono,
    required this.alPulsar,
    this.cargando = false,
    this.compacto = false,
  });
  final String texto;
  final IconData icono;
  final VoidCallback? alPulsar;
  final bool cargando;
  final bool compacto;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final activo = alPulsar != null && !cargando;
    return Semantics(
      button: true,
      label: texto,
      child: Opacity(
        opacity: activo || cargando ? 1 : .5,
        child: DecoratedBox(
          decoration: BoxDecoration(
            gradient: c.degradado,
            borderRadius: BorderRadius.circular(compacto ? 14 : 18),
            boxShadow: [BoxShadow(color: c.acento.withValues(alpha: .35), blurRadius: 18, offset: const Offset(0, 8))],
          ),
          child: Material(
            color: Colors.transparent,
            child: InkWell(
              borderRadius: BorderRadius.circular(compacto ? 14 : 18),
              onTap: activo ? alPulsar : null,
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: compacto ? 16 : 22, vertical: compacto ? 11 : 16),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    cargando
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                          )
                        : Icon(icono, color: Colors.white, size: 20),
                    const SizedBox(width: 10),
                    Flexible(
                      child: Text(
                        texto,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 15),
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
  }
}

/// Una opción de una hoja de acciones.
class Opcion<T> {
  const Opcion(this.valor, this.texto, this.icono, {this.color, this.detalle});
  final T valor;
  final String texto;
  final IconData icono;
  final Color? color;
  final String? detalle;
}

/// Hoja inferior con opciones en lista (iconos tonales). Devuelve el valor elegido.
Future<T?> elegirOpcion<T>(BuildContext context, {required String titulo, required List<Opcion<T>> opciones, T? actual}) {
  return showModalBottomSheet<T>(
    context: context,
    isScrollControlled: true,
    builder: (ctx) {
      final c = ctx.col;
      return SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: MediaQuery.of(ctx).size.height * .75),
          child: ListView(
            shrinkWrap: true,
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(8, 0, 8, 10),
                child: Text(
                  titulo,
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700, color: c.texto),
                ),
              ),
              for (final o in opciones)
                ListTile(
                  leading: IconoTonal(o.icono, color: o.color, tamano: 38),
                  title: Text(
                    o.texto,
                    style: TextStyle(color: o.color ?? c.texto, fontWeight: FontWeight.w600),
                  ),
                  subtitle: o.detalle == null ? null : Text(o.detalle!),
                  trailing: actual != null && o.valor == actual ? Icon(Icons.check_circle_rounded, color: c.acento) : null,
                  onTap: () => Navigator.pop(ctx, o.valor),
                ),
            ],
          ),
        ),
      );
    },
  );
}

/// Fecha y hora con los selectores del sistema; null si se cancela.
Future<DateTime?> elegirFechaHora(BuildContext context, {DateTime? inicial}) async {
  final ahora = DateTime.now();
  final base = inicial ?? ahora.add(const Duration(days: 1));
  final dia = await showDatePicker(
    context: context,
    initialDate: base,
    firstDate: ahora.subtract(const Duration(days: 365)),
    lastDate: ahora.add(const Duration(days: 365 * 2)),
  );
  if (dia == null || !context.mounted) return null;
  final hora = await showTimePicker(context: context, initialTime: TimeOfDay.fromDateTime(inicial ?? DateTime(0, 1, 1, 18)));
  if (hora == null) return null;
  return DateTime(dia.year, dia.month, dia.day, hora.hour, hora.minute);
}

/// Diálogo de confirmación; true si acepta.
Future<bool> confirmar(BuildContext context, String titulo, {String? texto, String si = 'Aceptar', bool peligro = false}) async {
  final r = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: Text(titulo),
      content: texto == null ? null : Text(texto),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancelar')),
        FilledButton(
          style: peligro ? FilledButton.styleFrom(backgroundColor: ctx.col.error) : null,
          onPressed: () => Navigator.pop(ctx, true),
          child: Text(si),
        ),
      ],
    ),
  );
  return r ?? false;
}

/// Pide un texto en un diálogo (nombre de carpeta, nota…).
Future<String?> pedirTexto(BuildContext context, String titulo, {String? ayuda, String si = 'Guardar', int lineas = 1}) async {
  final ctrl = TextEditingController();
  final r = await showDialog<String>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: Text(titulo),
      content: TextField(
        controller: ctrl,
        autofocus: true,
        minLines: lineas,
        maxLines: lineas == 1 ? 1 : 6,
        textCapitalization: TextCapitalization.sentences,
        decoration: InputDecoration(hintText: ayuda),
        onSubmitted: lineas == 1 ? (v) => Navigator.pop(ctx, v) : null,
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancelar')),
        FilledButton(onPressed: () => Navigator.pop(ctx, ctrl.text), child: Text(si)),
      ],
    ),
  );
  final t = r?.trim();
  return t == null || t.isEmpty ? null : t;
}

/// «Vence hoy 18:00», «Venció ayer», «Vence 12 dic»
String textoPlazo(DateTime d) {
  final ahora = DateTime.now();
  final verbo = d.isBefore(ahora) ? 'Venció' : 'Vence';
  final hoy = DateTime(ahora.year, ahora.month, ahora.day) == DateTime(d.year, d.month, d.day);
  final cuando = fechaCorta(d, ahora: ahora);
  return '$verbo ${hoy ? 'hoy $cuando' : cuando.toLowerCase()}';
}

void avisar(BuildContext context, String texto, {bool error = false, String? accion, VoidCallback? alAccion}) {
  final m = ScaffoldMessenger.of(context);
  m.hideCurrentSnackBar();
  m.showSnackBar(
    SnackBar(
      content: Text(texto),
      backgroundColor: error ? context.col.error : null,
      behavior: SnackBarBehavior.floating,
      action: accion == null ? null : SnackBarAction(label: accion, onPressed: alAccion ?? () {}),
    ),
  );
}
