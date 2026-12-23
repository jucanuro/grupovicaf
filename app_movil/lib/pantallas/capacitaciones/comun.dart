import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:image_picker/image_picker.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api/cliente.dart';
import '../../modelos/capacitaciones.dart';
import '../../servicios.dart';
import '../../tema.dart';
import '../../widgets/comunes.dart';

/// Color de la etapa del plan (como `CLASE_ETAPA` de la web: azul, ámbar, rojo, verde, gris).
Color colorEtapa(Colores c, String etapa) => switch (etapa) {
  'Eficaz' => c.ok,
  'Vencida' || 'Volver a dictar' => c.error,
  'Por registrar' || 'Preparar examen' || 'Revisión de RR. HH.' => c.alerta,
  'Cancelada' => c.suave,
  _ => c.acento,
};

Color colorSituacion(Colores c, String estado, {bool eficaz = false}) => switch (estado) {
  'abierta' => c.acento,
  'vencida' => c.error,
  'esperando' => c.suave,
  'respondida' => eficaz ? c.ok : c.alerta,
  _ => c.suave,
};

/// Abre una descarga de la web (CSV, Excel, FOR-008, expediente, PDF) en el navegador del celular con un enlace
/// firmado de un solo uso.
Future<void> abrirEnNavegador(BuildContext context, String destino) async {
  final api = context.capacitaciones;
  try {
    final url = await api.enlace(destino);
    await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
  } on ApiError catch (e) {
    if (context.mounted) avisar(context, e.mensaje, error: true);
  }
}

/// Fotos desde la cámara (una) o la galería (varias). Null si se cancela.
Future<List<ArchivoSubir>?> elegirFotos(BuildContext context, {bool varias = true}) async {
  final origen = await elegirOpcion<ImageSource>(
    context,
    titulo: 'Fotos de la sesión',
    opciones: const [
      Opcion(ImageSource.camera, 'Tomar foto', Icons.photo_camera_rounded),
      Opcion(ImageSource.gallery, 'Elegir de la galería', Icons.photo_library_rounded),
    ],
  );
  if (origen == null) return null;
  final picker = ImagePicker();
  final archivos = origen == ImageSource.camera || !varias
      ? [?await picker.pickImage(source: origen, maxWidth: 2400, maxHeight: 2400, imageQuality: 85)]
      : await picker.pickMultiImage(maxWidth: 2400, maxHeight: 2400, imageQuality: 85, limit: 30);
  if (archivos.isEmpty) return null;
  return [for (final a in archivos) ArchivoSubir('fotos', a.name, await a.readAsBytes())];
}

/// Registro firmado o examen: foto con la cámara o archivo (PDF, Word, Excel…).
Future<ArchivoSubir?> elegirDocumento(BuildContext context, String titulo) async {
  final origen = await elegirOpcion<String>(
    context,
    titulo: titulo,
    opciones: const [
      Opcion('camara', 'Tomar foto', Icons.photo_camera_rounded),
      Opcion('archivo', 'Elegir archivo (PDF, Word, Excel o imagen)', Icons.attach_file_rounded),
    ],
  );
  if (origen == null) return null;
  if (origen == 'camara') {
    final f = await ImagePicker().pickImage(source: ImageSource.camera, maxWidth: 2400, maxHeight: 2400, imageQuality: 85);
    return f == null ? null : ArchivoSubir('archivo', f.name, await f.readAsBytes());
  }
  final archivos = await FilePicker.pickFiles();
  if (archivos.isEmpty) return null;
  final f = archivos.first;
  return ArchivoSubir('archivo', f.name, await f.readAsBytes());
}

/// Miniatura de una foto protegida (se baja con el token).
class FotoEvidencia extends StatefulWidget {
  const FotoEvidencia(this.evidencia, {super.key, this.tamano = 96, this.alQuitar});
  final Evidencia evidencia;
  final double tamano;
  final VoidCallback? alQuitar;

  @override
  State<FotoEvidencia> createState() => _FotoEvidenciaState();
}

class _FotoEvidenciaState extends State<FotoEvidencia> {
  Future<List<int>>? _bytes;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _bytes ??= context.capacitaciones.evidencia(widget.evidencia.id);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return SizedBox(
      width: widget.tamano,
      height: widget.tamano,
      child: Stack(
        children: [
          Positioned.fill(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(14),
              child: FutureBuilder<List<int>>(
                future: _bytes,
                builder: (_, s) => s.hasData
                    ? GestureDetector(
                        onTap: () => _ver(context, Uint8List.fromList(s.data!)),
                        child: Image.memory(Uint8List.fromList(s.data!), fit: BoxFit.cover),
                      )
                    : Container(
                        color: c.superficie2,
                        child: s.hasError ? Icon(Icons.broken_image_rounded, color: c.suave) : null,
                      ),
              ),
            ),
          ),
          if (widget.alQuitar != null)
            Positioned(
              top: 2,
              right: 2,
              child: Material(
                color: Colors.black54,
                shape: const CircleBorder(),
                child: InkWell(
                  customBorder: const CircleBorder(),
                  onTap: widget.alQuitar,
                  child: const Padding(
                    padding: EdgeInsets.all(4),
                    child: Icon(Icons.close_rounded, size: 16, color: Colors.white),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }

  void _ver(BuildContext context, Uint8List bytes) {
    showDialog<void>(
      context: context,
      builder: (ctx) => Dialog(
        insetPadding: const EdgeInsets.all(12),
        child: InteractiveViewer(child: Image.memory(bytes)),
      ),
    );
  }
}

/// Miniaturas de archivos elegidos y aún no subidos.
class FotosElegidas extends StatelessWidget {
  const FotosElegidas(this.fotos, {super.key, required this.alQuitar});
  final List<ArchivoSubir> fotos;
  final void Function(int) alQuitar;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: [
        for (var i = 0; i < fotos.length; i++)
          Stack(
            children: [
              ClipRRect(
                borderRadius: BorderRadius.circular(12),
                child: Image.memory(Uint8List.fromList(fotos[i].bytes), width: 84, height: 84, fit: BoxFit.cover),
              ),
              Positioned(
                top: 2,
                right: 2,
                child: Material(
                  color: Colors.black54,
                  shape: const CircleBorder(),
                  child: InkWell(
                    customBorder: const CircleBorder(),
                    onTap: () => alQuitar(i),
                    child: const Padding(
                      padding: EdgeInsets.all(4),
                      child: Icon(Icons.close_rounded, size: 16, color: Colors.white),
                    ),
                  ),
                ),
              ),
            ],
          ),
      ],
    );
  }
}

/// Carga con error y reintento (patrón de todas las pantallas de capacitaciones).
class Cargador<T> extends StatefulWidget {
  const Cargador({super.key, required this.cargar, required this.construir, this.esqueleto = 5});
  final Future<T> Function(BuildContext) cargar;
  final Widget Function(BuildContext, T, Future<void> Function() recargar) construir;
  final int esqueleto;

  @override
  State<Cargador<T>> createState() => CargadorState<T>();
}

class CargadorState<T> extends State<Cargador<T>> {
  T? _dato;
  ApiError? _error;
  bool _iniciado = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_iniciado) {
      _iniciado = true;
      recargar();
    }
  }

  Future<void> recargar() async {
    setState(() => _error = null);
    try {
      final d = await widget.cargar(context);
      if (mounted) setState(() => _dato = d);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _dato;
    if (_error != null && d == null) {
      return Vacio(icono: Icons.cloud_off_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: recargar);
    }
    if (d == null) return EsqueletoBandeja(filas: widget.esqueleto);
    return RefreshIndicator(onRefresh: recargar, child: widget.construir(context, d, recargar));
  }
}

/// Fila de la lista (como las listas `.linea` del portal web): título, detalle y etiqueta a la derecha.
class LineaCap extends StatelessWidget {
  const LineaCap({super.key, required this.titulo, this.detalle, this.etiqueta, this.color, this.icono, this.alPulsar, this.pie});
  final String titulo;
  final String? detalle;
  final String? etiqueta;
  final Color? color;
  final IconData? icono;
  final VoidCallback? alPulsar;
  final Widget? pie;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: alPulsar,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 10, 12),
          child: Row(
            children: [
              if (icono != null) ...[IconoTonal(icono!, tamano: 38, color: color), const SizedBox(width: 12)],
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      titulo,
                      style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15, color: c.texto),
                    ),
                    if (detalle != null && detalle!.isNotEmpty) ...[
                      const SizedBox(height: 2),
                      Text(detalle!, style: TextStyle(fontSize: 12.5, color: c.suave)),
                    ],
                    if (etiqueta != null) ...[const SizedBox(height: 6), Chip2(etiqueta!, color: color ?? c.acento)],
                    if (pie != null) ...[const SizedBox(height: 8), pie!],
                  ],
                ),
              ),
              if (alPulsar != null) Icon(Icons.chevron_right_rounded, color: c.suave),
            ],
          ),
        ),
      ),
    );
  }
}

/// Título de un grupo de la lista.
class TituloGrupo extends StatelessWidget {
  const TituloGrupo(this.texto, {super.key});
  final String texto;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(4, 14, 4, 6),
    child: Text(
      texto.toUpperCase(),
      style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, letterSpacing: .6, color: context.col.suave),
    ),
  );
}

/// Ejecuta una acción del servidor, avisa su mensaje o el error y devuelve si salió bien.
Future<bool> hacer(BuildContext context, Future<String> Function() accion) async {
  try {
    final texto = await accion();
    if (context.mounted) avisar(context, texto);
    return true;
  } on ApiError catch (e) {
    if (context.mounted) avisar(context, e.mensaje, error: true);
    return false;
  }
}

/// Elige una fecha (formato es-PE por la localización de la app).
Future<DateTime?> elegirFecha(BuildContext context, {DateTime? inicial, DateTime? primera, DateTime? ultima}) {
  final hoy = DateTime.now();
  return showDatePicker(
    context: context,
    initialDate: inicial ?? hoy,
    firstDate: primera ?? DateTime(hoy.year - 3),
    lastDate: ultima ?? DateTime(hoy.year + 3),
  );
}

/// «09:30» con el selector del sistema.
Future<String?> elegirHora(BuildContext context, {String? inicial}) async {
  final partes = (inicial ?? '09:00').split(':');
  final t = await showTimePicker(
    context: context,
    initialTime: TimeOfDay(hour: int.tryParse(partes[0]) ?? 9, minute: int.tryParse(partes.length > 1 ? partes[1] : '0') ?? 0),
  );
  if (t == null) return null;
  return '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
}
