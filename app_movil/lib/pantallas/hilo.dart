import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/cliente.dart';
import '../formatos.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import '../widgets/cuerpo_html.dart';
import 'contacto.dart';
import 'cotizacion.dart';
import 'redactar.dart';

/// Conversación con tres pestañas, como el panel del correo web:
/// Conversación (mensajes, adjuntos, respuestas rápidas), Seguimiento (responsable, estado,
/// prioridad, plazo, etiquetas, tareas, notas, vínculos y «+ Cotización») y Actividad (bitácora).
/// Abrirla la marca leída. Devuelve true al salir si algo cambió (la bandeja se refresca).
class PantallaHilo extends StatefulWidget {
  const PantallaHilo({super.key, required this.hiloId, this.carpetaId});
  final int hiloId;
  final int? carpetaId;

  @override
  State<PantallaHilo> createState() => _PantallaHiloState();
}

class _PantallaHiloState extends State<PantallaHilo> {
  Hilo? _hilo;
  ApiError? _error;
  final _abiertos = <int>{};
  bool _cambio = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_hilo == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final h = await context.correo.hilo(widget.hiloId, carpeta: widget.carpetaId);
      if (!mounted) return;
      setState(() {
        _hilo = h;
        _abiertos
          ..clear()
          ..addAll(h.mensajes.where((m) => m.nuevo).map((m) => m.id));
        if (h.mensajes.isNotEmpty) _abiertos.add(h.mensajes.last.id);
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  void _salir() => Navigator.pop(context, _cambio);

  /// Corre `f`, avisa y marca que hubo cambios. Los errores se muestran tal cual los da el servidor.
  Future<bool> _hacer(Future<void> Function() f, [String? ok]) async {
    try {
      await f();
      _cambio = true;
      if (mounted && ok != null) avisar(context, ok);
      return true;
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
      return false;
    }
  }

  // ------------------------------------------------------------ acciones de la barra

  Future<void> _accion(String accion, {int? destino, bool sale = true}) async {
    final h = _hilo!;
    String texto = '';
    final ok = await _hacer(() async {
      texto = await context.correo.accion(accion, hilos: [h.id], origen: widget.carpetaId, destino: destino);
    });
    if (!ok || !mounted) return;
    avisar(context, texto);
    if (sale) {
      _salir();
    } else if (accion == 'fijar' || accion == 'desfijar') {
      setState(() => _hilo = h.copia(fijado: accion == 'fijar'));
    }
  }

  Future<void> _mas() async {
    final h = _hilo!;
    final c = context.col;
    final v = await elegirOpcion<String>(
      context,
      titulo: 'Conversación',
      opciones: [
        const Opcion('no_leido', 'Marcar como no leído', Icons.mark_email_unread_rounded),
        h.fijado
            ? const Opcion('desfijar', 'Quitar de fijadas', Icons.push_pin_outlined)
            : const Opcion('fijar', 'Fijar arriba', Icons.push_pin_rounded),
        const Opcion('mover', 'Mover a…', Icons.drive_file_move_rounded),
        Opcion('spam', 'Marcar como no deseado', Icons.report_rounded, color: c.alerta),
        const Opcion('no_spam', 'No es correo no deseado', Icons.mark_email_read_rounded),
      ],
    );
    if (v == null || !mounted) return;
    switch (v) {
      case 'no_leido':
        await _accion('no_leido');
      case 'fijar' || 'desfijar':
        await _accion(v, sale: false);
      case 'mover':
        final destino = await elegirOpcion<int>(
          context,
          titulo: 'Mover a',
          opciones: [
            for (final k in h.carpetas.where((k) => !['salida', 'borradores'].contains(k.tipo) && k.id != widget.carpetaId))
              Opcion(k.id, k.nombre, _iconoCarpeta(k.tipo)),
          ],
        );
        if (destino != null) await _accion('mover', destino: destino);
      default:
        await _accion(v);
    }
  }

  // ------------------------------------------------------------ responder

  Future<void> _responder(String modo, Mensaje m, {int? plantilla}) async {
    final enviado = await Navigator.push<bool>(
      context,
      MaterialPageRoute(
        builder: (_) => PantallaRedactar(responderA: m.id, modo: modo, plantilla: plantilla),
      ),
    );
    if (!mounted) return;
    _cambio = true;
    if (enviado == true) avisar(context, 'Enviando… lo verás en la conversación en unos segundos.');
    _cargar();
  }

  Future<void> _abrirAdjunto(Adjunto a, {bool ver = false}) async {
    try {
      final url = await context.correo.enlaceAdjunto(a.id, ver: ver);
      await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    }
  }

  Future<void> _reintentar(Mensaje m) async {
    if (await _hacer(() => context.correo.reintentar(m.id), 'Se volverá a enviar.')) _cargar();
  }

  void _verContacto(Persona p) => Navigator.push(
    context,
    MaterialPageRoute(
      builder: (_) => PantallaContacto(correo: p.correo, nombre: p.nombre),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final h = _hilo;
    final gestiona = h?.puedeGestionar ?? false;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (hecho, _) {
        if (!hecho) _salir();
      },
      child: DefaultTabController(
        length: 3,
        child: Scaffold(
          appBar: AppBar(
            leading: IconButton(tooltip: 'Volver', icon: const Icon(Icons.arrow_back_rounded), onPressed: _salir),
            actions: !gestiona
                ? null
                : [
                    IconButton(
                      tooltip: 'Archivar',
                      icon: const Icon(Icons.archive_outlined),
                      onPressed: () => _accion('archivar'),
                    ),
                    IconButton(
                      tooltip: 'Eliminar',
                      icon: const Icon(Icons.delete_outline_rounded),
                      onPressed: () => _accion('eliminar'),
                    ),
                    IconButton(tooltip: 'Más acciones', icon: const Icon(Icons.more_vert_rounded), onPressed: _mas),
                  ],
            bottom: h == null ? null : _cabecera(h),
          ),
          body: _cuerpo(),
          bottomNavigationBar: h != null && gestiona && h.mensajes.isNotEmpty
              ? _BarraResponder(hilo: h, alResponder: _responder)
              : null,
        ),
      ),
    );
  }

  PreferredSizeWidget _cabecera(Hilo h) {
    final c = context.col;
    final a = h.asignacion;
    final chips = <Widget>[
      if (h.fijado) Chip2('Fijada', color: c.acento, icono: Icons.push_pin_rounded),
      if (a != null && a.estado.isNotEmpty) Chip2(a.estadoVisible, color: colorEstado(c, a.estado), icono: Icons.flag_rounded),
      if (a?.asignadoA != null) Chip2(a!.asignadoA!.nombre, color: c.acento, icono: Icons.person_rounded),
      if (a != null && a.prioridad == 'alta') Chip2('Alta', color: c.error, icono: Icons.keyboard_double_arrow_up_rounded),
      if (a?.venceEn != null) Chip2(textoPlazo(a!.venceEn!), color: a.vencido ? c.error : c.suave, icono: Icons.alarm_rounded),
      for (final e in h.etiquetas) PastillaEtiqueta(e),
    ];
    return PreferredSize(
      preferredSize: Size.fromHeight(chips.isEmpty ? 104 : 136),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 0, 20, 8),
            child: Text(
              h.asunto.isEmpty ? '(sin asunto)' : h.asunto,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.titleLarge,
            ),
          ),
          if (chips.isNotEmpty)
            SizedBox(
              height: 26,
              child: ListView.separated(
                scrollDirection: Axis.horizontal,
                padding: const EdgeInsets.symmetric(horizontal: 20),
                itemCount: chips.length,
                separatorBuilder: (_, _) => const SizedBox(width: 6),
                itemBuilder: (_, i) => chips[i],
              ),
            ),
          if (chips.isNotEmpty) const SizedBox(height: 6),
          TabBar(
            isScrollable: true,
            tabAlignment: TabAlignment.start,
            padding: const EdgeInsets.symmetric(horizontal: 8),
            dividerColor: c.borde,
            indicatorSize: TabBarIndicatorSize.label,
            labelStyle: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14),
            tabs: [
              Tab(text: 'Conversación (${h.mensajes.length})'),
              Tab(
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Text('Seguimiento'),
                    if (h.tareasPendientes > 0) ...[const SizedBox(width: 6), Badge(label: Text('${h.tareasPendientes}'))],
                  ],
                ),
              ),
              const Tab(text: 'Actividad'),
            ],
          ),
        ],
      ),
    );
  }

  Widget _cuerpo() {
    if (_error != null) {
      return Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar);
    }
    final h = _hilo;
    if (h == null) return const Center(child: CircularProgressIndicator());
    return TabBarView(
      children: [
        _conversacion(h),
        _PestanaSeguimiento(hilo: h, hacer: _hacer, alCambiar: (nuevo) => setState(() => _hilo = nuevo), alRecargar: _cargar),
        _actividad(h),
      ],
    );
  }

  Widget _conversacion(Hilo h) {
    return RefreshIndicator(
      onRefresh: _cargar,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(12, 12, 12, 24),
        children: [
          for (final m in h.mensajes) ...[
            _abiertos.contains(m.id)
                ? _MensajeAbierto(
                    m: m,
                    alPulsarCabecera: h.mensajes.length > 1 ? () => setState(() => _abiertos.remove(m.id)) : null,
                    alAbrirAdjunto: _abrirAdjunto,
                    alResponder: h.puedeGestionar ? (modo) => _responder(modo, m) : null,
                    alReintentar: h.puedeGestionar && m.fallido ? () => _reintentar(m) : null,
                    alVerContacto: _verContacto,
                  )
                : _MensajeCerrado(m: m, alPulsar: () => setState(() => _abiertos.add(m.id))),
            const SizedBox(height: 10),
          ],
        ],
      ),
    );
  }

  Widget _actividad(Hilo h) {
    final c = context.col;
    if (h.eventos.isEmpty) {
      return const Vacio(icono: Icons.history_rounded, titulo: 'Sin actividad registrada');
    }
    final eventos = h.eventos.reversed.toList();
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
      itemCount: eventos.length,
      itemBuilder: (_, i) {
        final e = eventos[i];
        return IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SizedBox(
                width: 36,
                child: Column(
                  children: [
                    IconoTonal(_iconoEvento(e.tipo), tamano: 32),
                    if (i < eventos.length - 1)
                      Expanded(
                        child: Container(width: 2, margin: const EdgeInsets.symmetric(vertical: 4), color: c.borde),
                      ),
                  ],
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.only(bottom: 18, top: 4),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text.rich(
                        TextSpan(
                          children: [
                            TextSpan(
                              text: e.quien.isEmpty ? 'Sistema' : e.quien,
                              style: const TextStyle(fontWeight: FontWeight.w700),
                            ),
                            TextSpan(text: ' ${e.que}'),
                          ],
                        ),
                        style: TextStyle(color: c.texto, fontSize: 14),
                      ),
                      if (e.detalle.isNotEmpty)
                        Padding(
                          padding: const EdgeInsets.only(top: 2),
                          child: Text(e.detalle, style: TextStyle(color: c.suave, fontSize: 13)),
                        ),
                      const SizedBox(height: 2),
                      Text(fechaLarga(e.cuando), style: TextStyle(color: c.suave, fontSize: 12)),
                    ],
                  ),
                ),
              ),
            ],
          ),
        );
      },
    );
  }

  IconData _iconoEvento(String tipo) => switch (tipo) {
    'recibido' => Icons.call_received_rounded,
    'enviado' || 'en_cola' => Icons.send_rounded,
    'rebote' || 'fallido' => Icons.error_outline_rounded,
    'leido' => Icons.drafts_rounded,
    'asignado' || 'asignacion' => Icons.person_add_alt_1_rounded,
    'nota' => Icons.sticky_note_2_rounded,
    'tarea' => Icons.checklist_rounded,
    'etiqueta' => Icons.sell_rounded,
    'movido' || 'archivado' => Icons.drive_file_move_rounded,
    'vinculo' => Icons.link_rounded,
    _ => Icons.bolt_rounded,
  };
}

IconData _iconoCarpeta(String tipo) => switch (tipo) {
  'entrada' => Icons.inbox_rounded,
  'enviados' => Icons.send_rounded,
  'archivados' => Icons.archive_rounded,
  'spam' => Icons.report_rounded,
  'papelera' => Icons.delete_rounded,
  _ => Icons.folder_rounded,
};

/// Respuestas rápidas (plantillas del hilo) y los botones Responder · Todos · Reenviar.
class _BarraResponder extends StatelessWidget {
  const _BarraResponder({required this.hilo, required this.alResponder});
  final Hilo hilo;
  final Future<void> Function(String modo, Mensaje m, {int? plantilla}) alResponder;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final ultimo = hilo.mensajes.lastWhere((m) => !m.enviado, orElse: () => hilo.mensajes.last);
    final varios = ultimo.para.length + ultimo.cc.length > 1;
    return Container(
      decoration: BoxDecoration(
        color: c.superficie,
        border: Border(top: BorderSide(color: c.borde)),
      ),
      child: SafeArea(
        top: false,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (hilo.plantillasRapidas.isNotEmpty)
              SizedBox(
                height: 44,
                child: ListView(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
                  children: [
                    for (final p in hilo.plantillasRapidas)
                      Padding(
                        padding: const EdgeInsets.only(right: 8),
                        child: ActionChip(
                          avatar: Icon(Icons.bolt_rounded, size: 16, color: c.acento),
                          label: Text(p.texto),
                          onPressed: () => alResponder('responder', ultimo, plantilla: p.id),
                        ),
                      ),
                  ],
                ),
              ),
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
              child: Row(
                children: [
                  Expanded(
                    child: BotonDegradado(
                      texto: 'Responder',
                      icono: Icons.reply_rounded,
                      compacto: true,
                      alPulsar: () => alResponder('responder', ultimo),
                    ),
                  ),
                  const SizedBox(width: 8),
                  if (varios)
                    IconButton.filledTonal(
                      tooltip: 'Responder a todos',
                      onPressed: () => alResponder('responder_todos', ultimo),
                      icon: const Icon(Icons.reply_all_rounded),
                    ),
                  IconButton.filledTonal(
                    tooltip: 'Reenviar',
                    onPressed: () => alResponder('reenviar', ultimo),
                    icon: const Icon(Icons.forward_rounded),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _MensajeCerrado extends StatelessWidget {
  const _MensajeCerrado({required this.m, required this.alPulsar});
  final Mensaje m;
  final VoidCallback alPulsar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: alPulsar,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
          child: Row(
            children: [
              Avatar(m.de, tamano: 34),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      m.de.visible,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontWeight: FontWeight.w600, color: c.texto),
                    ),
                    Text(
                      m.cuerpoTexto.replaceAll(RegExp(r'\s+'), ' ').trim(),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 13, color: c.suave),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              if (m.adjuntos.isNotEmpty) Icon(Icons.attach_file_rounded, size: 16, color: c.suave),
              Text(fechaCorta(m.fecha), style: TextStyle(fontSize: 12, color: c.suave)),
            ],
          ),
        ),
      ),
    );
  }
}

class _MensajeAbierto extends StatefulWidget {
  const _MensajeAbierto({
    required this.m,
    required this.alAbrirAdjunto,
    required this.alVerContacto,
    this.alPulsarCabecera,
    this.alResponder,
    this.alReintentar,
  });
  final Mensaje m;
  final VoidCallback? alPulsarCabecera;
  final Future<void> Function(Adjunto, {bool ver}) alAbrirAdjunto;
  final void Function(String modo)? alResponder;
  final VoidCallback? alReintentar;
  final void Function(Persona) alVerContacto;

  @override
  State<_MensajeAbierto> createState() => _MensajeAbiertoState();
}

class _MensajeAbiertoState extends State<_MensajeAbierto> {
  bool _detalles = false;

  String _lista(List<Persona> ps) => ps.map((p) => p.nombre.isEmpty ? p.correo : '${p.nombre} <${p.correo}>').join(', ');

  Future<void> _menu() async {
    final v = await elegirOpcion<String>(
      context,
      titulo: 'Este mensaje',
      opciones: [
        if (widget.alResponder != null) ...const [
          Opcion('responder', 'Responder', Icons.reply_rounded),
          Opcion('responder_todos', 'Responder a todos', Icons.reply_all_rounded),
          Opcion('reenviar', 'Reenviar', Icons.forward_rounded),
        ],
        Opcion('contacto', 'Historial con ${widget.m.de.visible}', Icons.contact_page_rounded),
      ],
    );
    if (v == null) return;
    if (v == 'contacto') {
      widget.alVerContacto(widget.m.de);
    } else {
      widget.alResponder?.call(v);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final m = widget.m;
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 14, 8, 16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            InkWell(
              borderRadius: BorderRadius.circular(12),
              onTap: widget.alPulsarCabecera,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  GestureDetector(onTap: () => widget.alVerContacto(m.de), child: Avatar(m.de, tamano: 40)),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Flexible(
                              child: Text(
                                m.de.visible,
                                overflow: TextOverflow.ellipsis,
                                style: TextStyle(fontWeight: FontWeight.w700, color: c.texto, fontSize: 15),
                              ),
                            ),
                            if (m.enviado) ...[const SizedBox(width: 6), Chip2('Enviado', color: c.acento)],
                          ],
                        ),
                        GestureDetector(
                          onTap: () => setState(() => _detalles = !_detalles),
                          child: Row(
                            children: [
                              Flexible(
                                child: Text(
                                  'para ${m.para.map((p) => p.visible).join(', ')} · ${fechaCorta(m.fecha)}',
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 12.5, color: c.suave),
                                ),
                              ),
                              Icon(_detalles ? Icons.expand_less_rounded : Icons.expand_more_rounded, size: 18, color: c.suave),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    tooltip: 'Opciones del mensaje',
                    visualDensity: VisualDensity.compact,
                    icon: Icon(Icons.more_horiz_rounded, color: c.suave),
                    onPressed: _menu,
                  ),
                ],
              ),
            ),
            if (_detalles)
              Container(
                margin: const EdgeInsets.only(top: 10, right: 8),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(color: c.superficie2, borderRadius: BorderRadius.circular(14)),
                child: DefaultTextStyle(
                  style: TextStyle(fontSize: 12.5, color: c.texto, height: 1.5),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      SelectableText('De: ${_lista([m.de])}'),
                      SelectableText('Para: ${_lista(m.para)}'),
                      if (m.cc.isNotEmpty) SelectableText('CC: ${_lista(m.cc)}'),
                      Text('Fecha: ${fechaLarga(m.fecha)}'),
                    ],
                  ),
                ),
              ),
            if (m.sinVerificar)
              _Aviso(
                color: c.alerta,
                icono: Icons.gpp_maybe_rounded,
                texto: 'Posible suplantación: el remitente no pudo verificarse. No abras enlaces ni adjuntos si no lo esperabas.',
              ),
            if (m.fallido)
              _Aviso(
                color: c.error,
                icono: Icons.error_outline_rounded,
                texto: 'Falló el envío: el servidor del destinatario lo rechazó.',
                accion: widget.alReintentar == null
                    ? null
                    : TextButton(onPressed: widget.alReintentar, child: const Text('Reintentar')),
              ),
            if (m.enCola) _Aviso(color: c.suave, icono: Icons.schedule_rounded, texto: 'En la bandeja de salida, enviándose…'),
            if (m.imagenesBloqueadas)
              _Aviso(
                color: c.suave,
                icono: Icons.image_not_supported_rounded,
                texto: 'Se ocultaron imágenes externas para proteger tu privacidad.',
              ),
            Padding(
              padding: const EdgeInsets.only(top: 12, right: 8),
              child: CuerpoHtml(html: m.cuerpoHtml, texto: m.cuerpoTexto),
            ),
            if (m.adjuntos.isNotEmpty) ...[
              const SizedBox(height: 14),
              for (final a in m.adjuntos) _FilaAdjunto(adjunto: a, alAbrir: widget.alAbrirAdjunto),
            ],
          ],
        ),
      ),
    );
  }
}

class _FilaAdjunto extends StatelessWidget {
  const _FilaAdjunto({required this.adjunto, required this.alAbrir});
  final Adjunto adjunto;
  final Future<void> Function(Adjunto, {bool ver}) alAbrir;

  IconData get _icono {
    final t = adjunto.tipoMime;
    if (t.contains('pdf')) return Icons.picture_as_pdf_rounded;
    if (t.startsWith('image/')) return Icons.image_rounded;
    if (t.contains('sheet') || t.contains('excel')) return Icons.table_chart_rounded;
    if (t.contains('word')) return Icons.description_rounded;
    return Icons.insert_drive_file_rounded;
  }

  Color _color(Colores c) {
    final t = adjunto.tipoMime;
    if (t.contains('pdf')) return c.error;
    if (t.contains('sheet') || t.contains('excel')) return c.ok;
    if (t.startsWith('image/')) return const Color(0xFF8B5CF6);
    return c.acento;
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Container(
      margin: const EdgeInsets.only(bottom: 8, right: 8),
      padding: const EdgeInsets.fromLTRB(10, 8, 4, 8),
      decoration: BoxDecoration(
        border: Border.all(color: c.borde),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Row(
        children: [
          IconoTonal(_icono, color: _color(c), tamano: 38),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  adjunto.nombre,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
                Text(tamano(adjunto.tamano), style: TextStyle(fontSize: 12, color: c.suave)),
              ],
            ),
          ),
          IconButton(tooltip: 'Ver', icon: const Icon(Icons.visibility_rounded), onPressed: () => alAbrir(adjunto, ver: true)),
          IconButton(tooltip: 'Descargar', icon: const Icon(Icons.download_rounded), onPressed: () => alAbrir(adjunto)),
        ],
      ),
    );
  }
}

class _Aviso extends StatelessWidget {
  const _Aviso({required this.color, required this.icono, required this.texto, this.accion});
  final Color color;
  final IconData icono;
  final String texto;
  final Widget? accion;

  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.only(top: 10, right: 8),
    padding: const EdgeInsets.fromLTRB(12, 10, 6, 10),
    decoration: BoxDecoration(color: color.withValues(alpha: .1), borderRadius: BorderRadius.circular(14)),
    child: Row(
      children: [
        Icon(icono, size: 18, color: color),
        const SizedBox(width: 8),
        Expanded(
          child: Text(texto, style: TextStyle(fontSize: 13, color: color)),
        ),
        ?accion,
      ],
    ),
  );
}

// ===================================================================== Seguimiento

class _PestanaSeguimiento extends StatelessWidget {
  const _PestanaSeguimiento({required this.hilo, required this.hacer, required this.alCambiar, required this.alRecargar});
  final Hilo hilo;
  final Future<bool> Function(Future<void> Function() f, [String? ok]) hacer;
  final void Function(Hilo) alCambiar;
  final Future<void> Function() alRecargar;

  bool get _g => hilo.puedeGestionar;

  // ---------------------------------------------- responsable, estado, prioridad, plazo

  Future<void> _seguimiento(
    BuildContext context, {
    int? usuario,
    String? estado,
    String? prioridad,
    DateTime? vence,
    bool quitarPlazo = false,
    bool plazoCuenta = false,
  }) async {
    final correo = context.correo;
    await hacer(() async {
      final a = await correo.seguimiento(
        hilo.id,
        usuario: usuario,
        estado: estado,
        prioridad: prioridad,
        vence: vence,
        quitarPlazo: quitarPlazo,
        plazoCuenta: plazoCuenta,
      );
      alCambiar(hilo.conAsignacion(a));
    }, 'Seguimiento actualizado');
  }

  Future<void> _responsable(BuildContext context) async {
    final c = context.col;
    final actual = hilo.asignacion?.asignadoA?.id;
    final v = await elegirOpcion<int>(
      context,
      titulo: 'Responsable',
      actual: actual,
      opciones: [
        for (final u in hilo.asignables) Opcion(u.id, u.nombre, Icons.person_rounded),
        if (actual != null) Opcion(-1, 'Sin responsable', Icons.person_off_rounded, color: c.suave),
      ],
    );
    if (v != null && context.mounted) await _seguimiento(context, usuario: v);
  }

  Future<void> _estado(BuildContext context) async {
    final c = context.col;
    final v = await elegirOpcion<String>(
      context,
      titulo: 'Estado',
      actual: hilo.asignacion?.estado,
      opciones: [
        for (final e in Asignacion.estados.entries) Opcion(e.key, e.value, Icons.flag_rounded, color: colorEstado(c, e.key)),
      ],
    );
    if (v != null && context.mounted) await _seguimiento(context, estado: v);
  }

  Future<void> _prioridad(BuildContext context) async {
    final c = context.col;
    final v = await elegirOpcion<String>(
      context,
      titulo: 'Prioridad',
      actual: hilo.asignacion?.prioridad ?? 'normal',
      opciones: [
        Opcion('alta', 'Alta', Icons.keyboard_double_arrow_up_rounded, color: c.error),
        Opcion('normal', 'Normal', Icons.drag_handle_rounded, color: c.acento),
        Opcion('baja', 'Baja', Icons.keyboard_double_arrow_down_rounded, color: c.suave),
      ],
    );
    if (v != null && context.mounted) await _seguimiento(context, prioridad: v);
  }

  Future<void> _plazo(BuildContext context) async {
    final c = context.col;
    final v = await elegirOpcion<String>(
      context,
      titulo: 'Plazo de respuesta',
      opciones: [
        Opcion('cuenta', 'Plazo de la cuenta', Icons.timer_rounded, detalle: '${hilo.plazoCuentaHoras} h desde que llegó'),
        const Opcion('fecha', 'Elegir fecha y hora', Icons.event_rounded),
        if (hilo.asignacion?.venceEn != null) Opcion('quitar', 'Quitar el plazo', Icons.alarm_off_rounded, color: c.suave),
      ],
    );
    if (v == null || !context.mounted) return;
    switch (v) {
      case 'cuenta':
        await _seguimiento(context, plazoCuenta: true);
      case 'quitar':
        await _seguimiento(context, quitarPlazo: true);
      default:
        final f = await elegirFechaHora(context, inicial: hilo.asignacion?.venceEn);
        if (f != null && context.mounted) await _seguimiento(context, vence: f);
    }
  }

  // ---------------------------------------------- etiquetas

  Future<void> _etiquetas(BuildContext context) async {
    final correo = context.correo;
    List<Etiqueta> todas;
    try {
      todas = await correo.etiquetas();
    } on ApiError catch (e) {
      if (context.mounted) avisar(context, e.mensaje, error: true);
      return;
    }
    if (!context.mounted) return;
    final elegidas = hilo.etiquetas.map((e) => e.id).toSet();
    final nueva = TextEditingController();
    final ok = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => Padding(
          padding: EdgeInsets.only(bottom: MediaQuery.of(ctx).viewInsets.bottom),
          child: SafeArea(
            child: ConstrainedBox(
              constraints: BoxConstraints(maxHeight: MediaQuery.of(ctx).size.height * .8),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Padding(
                    padding: const EdgeInsets.fromLTRB(20, 0, 20, 8),
                    child: Text('Etiquetas', style: Theme.of(ctx).textTheme.titleLarge),
                  ),
                  Flexible(
                    child: SingleChildScrollView(
                      padding: const EdgeInsets.symmetric(horizontal: 16),
                      child: Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          for (final e in todas)
                            FilterChip(
                              avatar: CircleAvatar(backgroundColor: Color(e.argb), radius: 6),
                              label: Text(e.nombre),
                              selected: elegidas.contains(e.id),
                              onSelected: (s) => set(() => s ? elegidas.add(e.id) : elegidas.remove(e.id)),
                            ),
                        ],
                      ),
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
                    child: TextField(
                      controller: nueva,
                      decoration: const InputDecoration(
                        prefixIcon: Icon(Icons.add_rounded),
                        hintText: 'Nueva etiqueta (opcional)',
                      ),
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.all(16),
                    child: SizedBox(
                      width: double.infinity,
                      child: FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Guardar')),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
    if (ok != true || !context.mounted) return;
    await hacer(() async {
      final l = await correo.ponerEtiquetas(hilo.id, elegidas.toList(), nueva: nueva.text.trim());
      alCambiar(hilo.copia(etiquetas: l));
    }, 'Etiquetas guardadas');
  }

  // ---------------------------------------------- tareas

  Future<void> _nuevaTarea(BuildContext context) async {
    final correo = context.correo;
    final titulo = TextEditingController();
    DateTime? vence;
    int? responsable;
    var prioridad = 'normal';
    final ok = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) {
          final c = ctx.col;
          return Padding(
            padding: EdgeInsets.only(bottom: MediaQuery.of(ctx).viewInsets.bottom),
            child: SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Nueva tarea', style: Theme.of(ctx).textTheme.titleLarge),
                    const SizedBox(height: 12),
                    TextField(
                      controller: titulo,
                      autofocus: true,
                      textCapitalization: TextCapitalization.sentences,
                      decoration: InputDecoration(hintText: 'Qué hay que hacer (vacío = «${hilo.asunto}»)'),
                    ),
                    const SizedBox(height: 12),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        ActionChip(
                          avatar: const Icon(Icons.event_rounded, size: 18),
                          label: Text(vence == null ? 'Fecha y hora' : fechaLarga(vence!)),
                          onPressed: () async {
                            final f = await elegirFechaHora(ctx, inicial: vence);
                            if (f != null) set(() => vence = f);
                          },
                        ),
                        ActionChip(
                          avatar: const Icon(Icons.person_rounded, size: 18),
                          label: Text(
                            responsable == null
                                ? 'Responsable: yo'
                                : hilo.asignables.firstWhere((u) => u.id == responsable).nombre,
                          ),
                          onPressed: () async {
                            final v = await elegirOpcion<int>(
                              ctx,
                              titulo: 'Responsable',
                              actual: responsable,
                              opciones: [for (final u in hilo.asignables) Opcion(u.id, u.nombre, Icons.person_rounded)],
                            );
                            if (v != null) set(() => responsable = v);
                          },
                        ),
                        ChoiceChip(
                          label: const Text('Prioridad alta'),
                          avatar: Icon(Icons.keyboard_double_arrow_up_rounded, size: 18, color: c.error),
                          showCheckmark: false,
                          selected: prioridad == 'alta',
                          onSelected: (s) => set(() => prioridad = s ? 'alta' : 'normal'),
                        ),
                      ],
                    ),
                    const SizedBox(height: 16),
                    SizedBox(
                      width: double.infinity,
                      child: FilledButton.icon(
                        onPressed: () => Navigator.pop(ctx, true),
                        icon: const Icon(Icons.add_task_rounded),
                        label: const Text('Crear tarea'),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
    if (ok != true || !context.mounted) return;
    await hacer(() async {
      final t = await correo.crearTarea(
        hilo.id,
        titulo: titulo.text.trim(),
        responsable: responsable,
        vence: vence,
        prioridad: prioridad,
      );
      alCambiar(hilo.copia(tareas: [...hilo.tareas, t]));
    }, 'Tarea creada');
  }

  Future<void> _marcarTarea(BuildContext context, Tarea t, bool hecha) async {
    final correo = context.correo;
    await hacer(() async {
      final n = await correo.marcarTarea(hilo.id, t.id, hecha);
      alCambiar(hilo.copia(tareas: [for (final x in hilo.tareas) x.id == t.id ? n : x]));
    });
  }

  // ---------------------------------------------- notas

  Future<void> _nuevaNota(BuildContext context) async {
    final correo = context.correo;
    final texto = await pedirTexto(context, 'Nota interna', ayuda: 'Solo la ve el equipo, nunca el cliente', lineas: 3);
    if (texto == null || !context.mounted) return;
    await hacer(() async {
      final n = await correo.crearNota(hilo.id, texto);
      alCambiar(hilo.copia(notas: [...hilo.notas, n]));
    }, 'Nota guardada');
  }

  Future<void> _borrarNota(BuildContext context, Nota n) async {
    final correo = context.correo;
    if (!await confirmar(context, '¿Borrar la nota?', si: 'Borrar', peligro: true)) return;
    await hacer(() async {
      await correo.borrarNota(hilo.id, n.id);
      alCambiar(hilo.copia(notas: hilo.notas.where((x) => x.id != n.id).toList()));
    }, 'Nota borrada');
  }

  // ---------------------------------------------- vínculos y cotización

  Future<void> _vincular(BuildContext context) async {
    final correo = context.correo;
    final tipo = await elegirOpcion<String>(
      context,
      titulo: 'Vincular con',
      opciones: [for (final e in Vinculo.tipos.entries) Opcion(e.key, e.value, _iconoVinculo(e.key))],
    );
    if (tipo == null || !context.mounted) return;
    final codigo = await pedirTexto(
      context,
      'Código de ${Vinculo.tipos[tipo]!.toLowerCase()}',
      ayuda: 'Ej.: COT-2026-0123',
      si: 'Vincular',
    );
    if (codigo == null || !context.mounted) return;
    await hacer(() async {
      final v = await correo.vincular(hilo.id, tipo, codigo);
      alCambiar(hilo.copia(vinculos: [...hilo.vinculos, v]));
    }, 'Vinculado');
  }

  Future<void> _quitarVinculo(BuildContext context, Vinculo v) async {
    final correo = context.correo;
    if (!await confirmar(context, '¿Quitar el vínculo con ${v.codigo}?', si: 'Quitar', peligro: true)) return;
    await hacer(() async {
      await correo.quitarVinculo(hilo.id, v.id);
      alCambiar(hilo.copia(vinculos: hilo.vinculos.where((x) => x.id != v.id).toList()));
    });
  }

  Future<void> _cotizar(BuildContext context) async {
    await Navigator.push(
      context,
      MaterialPageRoute(
        builder: (_) => PantallaCotizacion(hiloId: hilo.id, asunto: hilo.asunto),
      ),
    );
    await alRecargar();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final a = hilo.asignacion;
    Widget fila(IconData icono, String titulo, String valor, {Color? color, VoidCallback? alPulsar}) => ListTile(
      contentPadding: EdgeInsets.zero,
      dense: true,
      leading: Icon(icono, color: color ?? c.suave),
      title: Text(titulo, style: TextStyle(color: c.suave, fontSize: 13)),
      subtitle: Text(
        valor,
        style: TextStyle(color: color ?? c.texto, fontWeight: FontWeight.w600, fontSize: 15),
      ),
      trailing: _g ? Icon(Icons.chevron_right_rounded, color: c.suave) : null,
      onTap: _g ? alPulsar : null,
    );
    Widget mas(String texto, VoidCallback f) =>
        _g ? TextButton.icon(onPressed: f, icon: const Icon(Icons.add_rounded, size: 18), label: Text(texto)) : const SizedBox();

    return RefreshIndicator(
      onRefresh: alRecargar,
      child: ListView(
        key: const Key('seguimiento'),
        padding: const EdgeInsets.fromLTRB(12, 12, 12, 32),
        children: [
          if (hilo.puedeCotizar && _g) ...[
            BotonDegradado(
              texto: 'Crear cotización desde este correo',
              icono: Icons.request_quote_rounded,
              alPulsar: () => _cotizar(context),
            ),
            const SizedBox(height: 12),
          ],
          Seccion(
            icono: Icons.assignment_ind_rounded,
            titulo: 'Seguimiento',
            child: Column(
              children: [
                fila(
                  Icons.person_rounded,
                  'Responsable',
                  a?.asignadoA?.nombre ?? 'Sin responsable',
                  alPulsar: () => _responsable(context),
                ),
                fila(
                  Icons.flag_rounded,
                  'Estado',
                  a == null || a.estado.isEmpty ? 'Sin seguimiento' : a.estadoVisible,
                  color: a == null ? null : colorEstado(c, a.estado),
                  alPulsar: () => _estado(context),
                ),
                fila(
                  Icons.low_priority_rounded,
                  'Prioridad',
                  switch (a?.prioridad ?? 'normal') {
                    'alta' => 'Alta',
                    'baja' => 'Baja',
                    _ => 'Normal',
                  },
                  color: colorPrioridad(c, a?.prioridad ?? 'normal'),
                  alPulsar: () => _prioridad(context),
                ),
                fila(
                  Icons.alarm_rounded,
                  'Plazo',
                  a?.venceEn == null ? 'Sin plazo' : textoPlazo(a!.venceEn!),
                  color: (a?.vencido ?? false) ? c.error : null,
                  alPulsar: () => _plazo(context),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Seccion(
            icono: Icons.sell_rounded,
            titulo: 'Etiquetas',
            accion: _g
                ? IconButton(
                    tooltip: 'Editar etiquetas',
                    icon: const Icon(Icons.edit_rounded),
                    onPressed: () => _etiquetas(context),
                  )
                : null,
            child: hilo.etiquetas.isEmpty
                ? Text('Sin etiquetas', style: TextStyle(color: c.suave))
                : Wrap(spacing: 6, runSpacing: 6, children: [for (final e in hilo.etiquetas) PastillaEtiqueta(e)]),
          ),
          const SizedBox(height: 12),
          Seccion(
            icono: Icons.checklist_rounded,
            titulo: 'Tareas',
            contador: hilo.tareasPendientes,
            accion: mas('Tarea', () => _nuevaTarea(context)),
            child: hilo.tareas.isEmpty
                ? Text('Sin tareas', style: TextStyle(color: c.suave))
                : Column(
                    children: [
                      for (final t in hilo.tareas)
                        CheckboxListTile(
                          contentPadding: EdgeInsets.zero,
                          controlAffinity: ListTileControlAffinity.leading,
                          value: t.hecha,
                          onChanged: _g ? (v) => _marcarTarea(context, t, v ?? false) : null,
                          title: Text(
                            t.titulo,
                            style: TextStyle(
                              decoration: t.hecha ? TextDecoration.lineThrough : null,
                              color: t.hecha ? c.suave : c.texto,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          subtitle: Text(
                            [
                              t.responsable?.nombre ?? 'Sin responsable',
                              if (t.venceEn != null) textoPlazo(t.venceEn!),
                              if (t.prioridad == 'alta') 'Alta',
                            ].join(' · '),
                            style: TextStyle(color: t.vencida && !t.hecha ? c.error : c.suave, fontSize: 12.5),
                          ),
                        ),
                    ],
                  ),
          ),
          const SizedBox(height: 12),
          Seccion(
            icono: Icons.sticky_note_2_rounded,
            titulo: 'Notas internas',
            contador: hilo.notas.length,
            accion: mas('Nota', () => _nuevaNota(context)),
            child: hilo.notas.isEmpty
                ? Text('Las notas solo las ve el equipo.', style: TextStyle(color: c.suave))
                : Column(
                    children: [
                      for (final n in hilo.notas)
                        Container(
                          width: double.infinity,
                          margin: const EdgeInsets.only(bottom: 8),
                          padding: const EdgeInsets.fromLTRB(12, 10, 4, 10),
                          decoration: BoxDecoration(
                            color: c.alerta.withValues(alpha: context.oscuro ? .14 : .08),
                            borderRadius: BorderRadius.circular(14),
                          ),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(n.texto, style: TextStyle(color: c.texto)),
                                    const SizedBox(height: 4),
                                    Text(
                                      '${n.autor} · ${fechaLarga(n.creadaEn)}',
                                      style: TextStyle(fontSize: 12, color: c.suave),
                                    ),
                                  ],
                                ),
                              ),
                              if (n.puedeBorrar)
                                IconButton(
                                  tooltip: 'Borrar nota',
                                  visualDensity: VisualDensity.compact,
                                  icon: Icon(Icons.close_rounded, size: 18, color: c.suave),
                                  onPressed: () => _borrarNota(context, n),
                                ),
                            ],
                          ),
                        ),
                    ],
                  ),
          ),
          const SizedBox(height: 12),
          Seccion(
            icono: Icons.link_rounded,
            titulo: 'Vínculos con el LIMS',
            accion: mas('Vincular', () => _vincular(context)),
            child: hilo.vinculos.isEmpty && hilo.requerimientos.isEmpty
                ? Text('Sin cotización, proyecto ni informe vinculados.', style: TextStyle(color: c.suave))
                : Column(
                    children: [
                      for (final v in hilo.vinculos)
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: IconoTonal(_iconoVinculo(v.tipo), tamano: 36),
                          title: Text(v.codigo, style: const TextStyle(fontWeight: FontWeight.w700)),
                          subtitle: Text(v.tipoNombre.isEmpty ? (Vinculo.tipos[v.tipo] ?? v.tipo) : v.tipoNombre),
                          trailing: _g
                              ? IconButton(
                                  tooltip: 'Quitar vínculo',
                                  icon: Icon(Icons.link_off_rounded, color: c.suave),
                                  onPressed: () => _quitarVinculo(context, v),
                                )
                              : null,
                          onTap: v.url.isEmpty ? null : () => abrirEnlace(context, v.url),
                        ),
                      for (final r in hilo.requerimientos)
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: const IconoTonal(Icons.science_rounded, tamano: 36),
                          title: Text(r.codigo, style: const TextStyle(fontWeight: FontWeight.w700)),
                          subtitle: Text([r.tipoEnsayo, r.proyecto, r.estado].where((x) => x.isNotEmpty).join(' · ')),
                        ),
                    ],
                  ),
          ),
        ],
      ),
    );
  }
}

IconData _iconoVinculo(String tipo) => switch (tipo) {
  'cotizacion' => Icons.request_quote_rounded,
  'proyecto' => Icons.business_center_rounded,
  'solicitud' => Icons.science_rounded,
  'informe' => Icons.description_rounded,
  _ => Icons.link_rounded,
};
