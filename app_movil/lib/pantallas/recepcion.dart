import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/cliente.dart';
import '../formatos.dart';
import '../modelos/muestras.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'lista_recepciones.dart';
import 'nueva_recepcion.dart';

/// Detalle de una recepción con sus muestras, PDF, WhatsApp y «＋ Muestras» (HU-APP-16 y 18).
/// Devuelve `true` al volver si se agregaron muestras.
class PantallaRecepcion extends StatefulWidget {
  const PantallaRecepcion({super.key, required this.id, this.inicial});
  final int id;
  final Recepcion? inicial;

  @override
  State<PantallaRecepcion> createState() => _PantallaRecepcionState();
}

class _PantallaRecepcionState extends State<PantallaRecepcion> {
  late Recepcion? _r = widget.inicial;
  ApiError? _error;
  bool _cambio = false, _abriendo = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_r == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final r = await context.lims.recepcion(widget.id);
      if (mounted) setState(() => _r = r);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _abrirEnlace(Future<String> Function() pedir) async {
    setState(() => _abriendo = true);
    try {
      final url = await pedir();
      await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _abriendo = false);
    }
  }

  Future<void> _agregar() async {
    final r = await Navigator.push<Recepcion>(context, MaterialPageRoute(builder: (_) => PantallaNuevaRecepcion(agregarA: _r)));
    if (r != null && mounted) {
      setState(() {
        _r = r;
        _cambio = true;
      });
      avisar(context, 'Muestras agregadas');
    }
  }

  @override
  Widget build(BuildContext context) {
    final r = _r;
    final lims = context.lims;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (hecho, _) {
        if (!hecho) Navigator.pop(context, _cambio);
      },
      child: Scaffold(
        appBar: AppBar(title: Text(r == null ? 'Recepción' : 'Recepción #${r.fila.id}')),
        body: _error != null && r == null
            ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
            : r == null
            ? const EsqueletoBandeja(filas: 5)
            : RefreshIndicator(onRefresh: _cargar, child: _contenido(r)),
        bottomNavigationBar: r == null
            ? null
            : SafeArea(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(12, 6, 12, 10),
                  child: Row(
                    children: [
                      Expanded(
                        child: FilledButton.tonalIcon(
                          style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(horizontal: 10)),
                          onPressed: _abriendo ? null : () => _abrirEnlace(() => lims.enlacePdf(r.fila.id)),
                          icon: const Icon(Icons.picture_as_pdf_rounded),
                          label: const Text('PDF', maxLines: 1),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: FilledButton.icon(
                          style: FilledButton.styleFrom(
                            backgroundColor: const Color(0xFF16A34A),
                            foregroundColor: Colors.white,
                            padding: const EdgeInsets.symmetric(horizontal: 10),
                          ),
                          onPressed: _abriendo ? null : () => _abrirEnlace(() => lims.enlaceWhatsapp(r.fila.id)),
                          icon: const Icon(Icons.chat_rounded),
                          label: const FittedBox(fit: BoxFit.scaleDown, child: Text('WhatsApp', maxLines: 1)),
                        ),
                      ),
                      if (r.puedeEditar) ...[
                        const SizedBox(width: 8),
                        Expanded(
                          child: FilledButton.icon(
                            style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(horizontal: 10)),
                            onPressed: _agregar,
                            icon: const Icon(Icons.add_rounded),
                            label: const FittedBox(fit: BoxFit.scaleDown, child: Text('Muestras', maxLines: 1)),
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
      ),
    );
  }

  Widget _contenido(Recepcion r) {
    final c = context.col;
    final f = r.fila;
    Widget dato(String etiqueta, String valor, {bool fuerte = false}) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 104,
            child: Text(etiqueta, style: TextStyle(color: c.suave, fontSize: 13.5)),
          ),
          Expanded(
            child: Text(
              valor.isEmpty ? '—' : valor,
              style: TextStyle(color: c.texto, fontSize: 13.5, fontWeight: fuerte ? FontWeight.w700 : FontWeight.w400),
            ),
          ),
        ],
      ),
    );
    return ListView(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 24),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
            child: Column(
              children: [
                dato('Cliente', f.cliente, fuerte: true),
                dato('Proyecto', [if (f.proyecto != null) f.proyecto!.codigo, f.cotizacion].join(' · ')),
                dato('Procedencia', f.procedencia),
                dato('Entregó', [f.responsableCliente, if (r.telefono.isNotEmpty) r.telefono].join(' · ')),
                dato('Recibida', '${fechaLarga(f.fecha)} · por ${r.responsableRecepcion}'),
                if (r.fechaMuestreo != null) dato('Muestreo', diaLargo(r.fechaMuestreo!)),
              ],
            ),
          ),
        ),
        const SizedBox(height: 10),
        Seccion(
          icono: Icons.science_rounded,
          titulo: 'Muestras',
          contador: r.muestras.length,
          child: Column(children: [for (final m in r.muestras) _FilaMuestra(m)]),
        ),
      ],
    );
  }
}

class _FilaMuestra extends StatelessWidget {
  const _FilaMuestra(this.m);
  final Muestra m;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final detalle = [
      '${m.cantidad}${m.unidad.isEmpty ? '' : ' ${m.unidad}'}',
      '${m.masa.replaceAll('.', ',')} kg',
      if (m.observaciones.isNotEmpty) m.observaciones,
    ].join(' · ');
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 30,
            height: 30,
            alignment: Alignment.center,
            decoration: BoxDecoration(color: c.superficie2, borderRadius: BorderRadius.circular(9)),
            child: Text(
              '${m.item}',
              style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: c.suave),
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SelectableText(
                  m.codigo,
                  style: TextStyle(fontFamily: 'monospace', fontWeight: FontWeight.w700, color: c.acento, fontSize: 13.5),
                ),
                Text(
                  [m.tipo, if (m.descripcion.isNotEmpty) m.descripcion].join(' · '),
                  style: TextStyle(color: c.texto, fontSize: 13.5),
                ),
                Text(detalle, style: TextStyle(color: c.suave, fontSize: 12)),
                const SizedBox(height: 4),
                Chip2(m.estadoVisible, color: colorEstadoMuestra(c, m.estado)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
