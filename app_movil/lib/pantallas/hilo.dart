import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/cliente.dart';
import '../formatos.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import '../widgets/cuerpo_html.dart';
import 'responder.dart';

/// Lectura de una conversación (HU-APP-03/04). Abrirla la marca leída en el servidor.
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
        // Abiertos: el último y los que no se habían leído.
        _abiertos
          ..clear()
          ..addAll(h.mensajes.where((m) => m.nuevo).map((m) => m.id));
        if (h.mensajes.isNotEmpty) _abiertos.add(h.mensajes.last.id);
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _accion(Future<void> Function() f, String ok) async {
    try {
      await f();
      if (mounted) avisar(context, ok);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    }
  }

  Future<void> _noLeido() => _accion(() async {
        await context.correo.marcarLeido(_hilo!.id, false);
        if (mounted) Navigator.pop(context);
      }, 'Marcado como no leído');

  Future<void> _asignar() async {
    final h = _hilo!;
    final elegido = await showModalBottomSheet<int>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: ListView(shrinkWrap: true, children: [
          const ListTile(title: Text('Asignar a', style: TextStyle(fontWeight: FontWeight.w700))),
          for (final u in h.asignables)
            ListTile(
              leading: const Icon(Icons.person_outline),
              title: Text(u.nombre),
              trailing: h.asignacion?.asignadoA.id == u.id ? const Icon(Icons.check) : null,
              onTap: () => Navigator.pop(ctx, u.id),
            ),
          if (h.asignacion != null)
            ListTile(
              leading: const Icon(Icons.person_off_outlined),
              title: const Text('Quitar asignación'),
              onTap: () => Navigator.pop(ctx, -1),
            ),
        ]),
      ),
    );
    if (elegido == null || !mounted) return;
    await _accion(() async {
      final a = await context.correo.asignar(h.id, elegido == -1 ? null : elegido);
      if (mounted) setState(() => _hilo = h.conAsignacion(a));
    }, elegido == -1 ? 'Asignación quitada' : 'Asignado');
  }

  Future<void> _atendido() async {
    final h = _hilo!;
    final atendido = !(h.asignacion?.atendido ?? false);
    await _accion(() async {
      final a = await context.correo.atendido(h.id, atendido);
      if (mounted) setState(() => _hilo = h.conAsignacion(a));
    }, atendido ? 'Marcado como atendido' : 'Vuelve a pendiente');
  }

  Future<void> _responder(String modo, Mensaje m) async {
    final enviado = await Navigator.push<bool>(
      context,
      MaterialPageRoute(builder: (_) => PantallaResponder(hilo: _hilo!, original: m, modo: modo)),
    );
    if (enviado == true && mounted) {
      avisar(context, 'Enviando… lo verás en el hilo en unos segundos.');
      _cargar();
    }
  }

  Future<void> _abrirAdjunto(Adjunto a) async {
    try {
      final url = await context.correo.enlaceAdjunto(a.id);
      await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final h = _hilo;
    return Scaffold(
      appBar: AppBar(
        actions: h == null || !h.puedeGestionar
            ? null
            : [
                IconButton(tooltip: 'Marcar como no leído', icon: const Icon(Icons.mark_email_unread_outlined), onPressed: _noLeido),
                PopupMenuButton<String>(
                  onSelected: (v) => v == 'asignar' ? _asignar() : _atendido(),
                  itemBuilder: (_) => [
                    const PopupMenuItem(value: 'asignar', child: Text('Asignar…')),
                    if (h.asignacion != null)
                      PopupMenuItem(
                        value: 'atendido',
                        child: Text(h.asignacion!.atendido ? 'Volver a pendiente' : 'Marcar como atendido'),
                      ),
                  ],
                ),
              ],
      ),
      body: _cuerpo(),
      bottomNavigationBar: h != null && h.puedeGestionar && h.mensajes.isNotEmpty ? _barra(h) : null,
    );
  }

  Widget _cuerpo() {
    if (_error != null) {
      return Vacio(icono: Icons.error_outline, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar);
    }
    final h = _hilo;
    if (h == null) return const Center(child: CircularProgressIndicator());
    final c = context.col;
    return RefreshIndicator(
      onRefresh: _cargar,
      child: ListView(padding: const EdgeInsets.only(bottom: 24), children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
          child: Text(h.asunto.isEmpty ? '(sin asunto)' : h.asunto,
              style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700, color: c.texto)),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
          child: Wrap(spacing: 6, runSpacing: 6, children: [
            Chip2(h.cuentaDireccion, color: c.suave, icono: Icons.alternate_email),
            if (h.asignacion != null)
              Chip2(
                '${h.asignacion!.asignadoA.nombre} · ${h.asignacion!.atendido ? 'atendido' : 'pendiente'}',
                color: h.asignacion!.atendido ? c.ok : c.alerta,
                icono: Icons.person_outline,
              ),
          ]),
        ),
        for (final m in h.mensajes) ...[
          Divider(height: 1, color: c.borde),
          _abiertos.contains(m.id)
              ? _MensajeAbierto(
                  m: m,
                  alPulsarCabecera: h.mensajes.length > 1 ? () => setState(() => _abiertos.remove(m.id)) : null,
                  alAbrirAdjunto: _abrirAdjunto,
                  alResponder: h.puedeGestionar ? (modo) => _responder(modo, m) : null,
                )
              : _MensajeCerrado(m: m, alPulsar: () => setState(() => _abiertos.add(m.id))),
        ],
      ]),
    );
  }

  Widget _barra(Hilo h) {
    final ultimo = h.mensajes.last;
    final varios = ultimo.para.length + ultimo.cc.length > 1;
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 6, 12, 8),
        child: Row(children: [
          Expanded(
            child: FilledButton.icon(
              onPressed: () => _responder('responder', ultimo),
              icon: const Icon(Icons.reply),
              label: const Text('Responder'),
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(46)),
            ),
          ),
          const SizedBox(width: 8),
          if (varios)
            IconButton.outlined(
              tooltip: 'Responder a todos',
              onPressed: () => _responder('responder_todos', ultimo),
              icon: const Icon(Icons.reply_all),
            ),
          IconButton.outlined(
            tooltip: 'Reenviar',
            onPressed: () => _responder('reenviar', ultimo),
            icon: const Icon(Icons.forward),
          ),
        ]),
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
    return InkWell(
      onTap: alPulsar,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
        child: Row(children: [
          Avatar(m.de, tamano: 32),
          const SizedBox(width: 10),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(m.de.visible, maxLines: 1, overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontWeight: FontWeight.w600, color: c.texto)),
              Text(m.cuerpoTexto.replaceAll(RegExp(r'\s+'), ' ').trim(),
                  maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: c.suave)),
            ]),
          ),
          const SizedBox(width: 8),
          Text(fechaCorta(m.fecha), style: TextStyle(fontSize: 12, color: c.suave)),
        ]),
      ),
    );
  }
}

class _MensajeAbierto extends StatefulWidget {
  const _MensajeAbierto({required this.m, required this.alAbrirAdjunto, this.alPulsarCabecera, this.alResponder});
  final Mensaje m;
  final VoidCallback? alPulsarCabecera;
  final void Function(Adjunto) alAbrirAdjunto;
  final void Function(String modo)? alResponder;

  @override
  State<_MensajeAbierto> createState() => _MensajeAbiertoState();
}

class _MensajeAbiertoState extends State<_MensajeAbierto> {
  bool _detalles = false;

  String _lista(List<Persona> ps) => ps.map((p) => p.nombre.isEmpty ? p.correo : '${p.nombre} <${p.correo}>').join(', ');

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final m = widget.m;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        InkWell(
          onTap: widget.alPulsarCabecera,
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Avatar(m.de, tamano: 36),
            const SizedBox(width: 10),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(m.de.visible, style: TextStyle(fontWeight: FontWeight.w700, color: c.texto)),
                GestureDetector(
                  onTap: () => setState(() => _detalles = !_detalles),
                  child: Row(children: [
                    Flexible(
                      child: Text('para ${m.para.map((p) => p.visible).join(', ')}',
                          maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12.5, color: c.suave)),
                    ),
                    Icon(_detalles ? Icons.expand_less : Icons.expand_more, size: 16, color: c.suave),
                  ]),
                ),
              ]),
            ),
            Text(fechaCorta(m.fecha), style: TextStyle(fontSize: 12, color: c.suave)),
            if (widget.alResponder != null)
              PopupMenuButton<String>(
                tooltip: 'Más acciones',
                padding: EdgeInsets.zero,
                icon: Icon(Icons.more_vert, size: 20, color: c.suave),
                onSelected: widget.alResponder,
                itemBuilder: (_) => const [
                  PopupMenuItem(value: 'responder', child: Text('Responder a este')),
                  PopupMenuItem(value: 'responder_todos', child: Text('Responder a todos')),
                  PopupMenuItem(value: 'reenviar', child: Text('Reenviar')),
                ],
              ),
          ]),
        ),
        if (_detalles)
          Container(
            margin: const EdgeInsets.only(top: 8),
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(border: Border.all(color: c.borde), borderRadius: BorderRadius.circular(8)),
            child: DefaultTextStyle(
              style: TextStyle(fontSize: 12.5, color: c.texto, height: 1.5),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('De: ${_lista([m.de])}'),
                Text('Para: ${_lista(m.para)}'),
                if (m.cc.isNotEmpty) Text('CC: ${_lista(m.cc)}'),
                Text('Fecha: ${fechaLarga(m.fecha)}'),
              ]),
            ),
          ),
        if (m.sinVerificar)
          _Aviso(
            color: c.alerta,
            icono: Icons.gpp_maybe_outlined,
            texto: 'Posible suplantación: el remitente no pudo verificarse. No abras enlaces ni adjuntos si no lo esperabas.',
          ),
        if (m.fallido)
          _Aviso(color: c.error, icono: Icons.error_outline, texto: 'Falló el envío: el servidor del destinatario lo rechazó.'),
        if (m.enCola) _Aviso(color: c.suave, icono: Icons.schedule, texto: 'En la bandeja de salida, enviándose…'),
        if (m.imagenesBloqueadas)
          _Aviso(color: c.suave, icono: Icons.image_not_supported_outlined, texto: 'Se ocultaron imágenes externas para proteger tu privacidad.'),
        const SizedBox(height: 12),
        CuerpoHtml(html: m.cuerpoHtml, texto: m.cuerpoTexto),
        if (m.adjuntos.isNotEmpty) ...[
          const SizedBox(height: 12),
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final a in m.adjuntos)
              ActionChip(
                avatar: Icon(_iconoAdjunto(a), size: 18),
                label: Text('${a.nombre} · ${tamano(a.tamano)}', overflow: TextOverflow.ellipsis),
                onPressed: () => widget.alAbrirAdjunto(a),
              ),
          ]),
        ],
      ]),
    );
  }

  IconData _iconoAdjunto(Adjunto a) {
    final t = a.tipoMime;
    if (t.contains('pdf')) return Icons.picture_as_pdf_outlined;
    if (t.startsWith('image/')) return Icons.image_outlined;
    if (t.contains('sheet') || t.contains('excel')) return Icons.table_chart_outlined;
    return Icons.insert_drive_file_outlined;
  }
}

class _Aviso extends StatelessWidget {
  const _Aviso({required this.color, required this.icono, required this.texto});
  final Color color;
  final IconData icono;
  final String texto;

  @override
  Widget build(BuildContext context) => Container(
        margin: const EdgeInsets.only(top: 10),
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(color: color.withValues(alpha: .1), borderRadius: BorderRadius.circular(8)),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(icono, size: 18, color: color),
          const SizedBox(width: 8),
          Expanded(child: Text(texto, style: TextStyle(fontSize: 13, color: color))),
        ]),
      );
}
