import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/cliente.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';

/// «+ Cotización» desde un correo (HU-LIMS-50): muestra lo que se leyó del correo (verde = leído,
/// ámbar = falta o dudoso), se corrige aquí y «Continuar en el LIMS» abre «Nueva cotización» con
/// esos datos. Aquí no se guarda nada: el número de oferta se asigna al guardar en el LIMS.
class PantallaCotizacion extends StatefulWidget {
  const PantallaCotizacion({super.key, required this.hiloId, this.asunto = ''});
  final int hiloId;
  final String asunto;

  @override
  State<PantallaCotizacion> createState() => _PantallaCotizacionState();
}

class _PantallaCotizacionState extends State<PantallaCotizacion> {
  PropuestaCotizacion? _p;
  ApiError? _error;
  bool _abriendo = false;
  final _ctrl = <String, TextEditingController>{};

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_p == null && _error == null) _cargar();
  }

  @override
  void dispose() {
    for (final c in _ctrl.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final p = await context.correo.propuestaCotizacion(widget.hiloId);
      if (!mounted) return;
      for (final k in PropuestaCotizacion.nombres.keys) {
        _ctrl[k] = TextEditingController(text: p.campos[k]);
      }
      setState(() => _p = p);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _cliente() async {
    final p = _p!;
    final elegido = await showModalBottomSheet<ClienteCorto>(
      context: context,
      isScrollControlled: true,
      builder: (_) => _BuscarCliente(candidatos: p.candidatos),
    );
    if (elegido != null) setState(() => p.cliente = elegido);
  }

  Future<void> _continuar() async {
    final p = _p!;
    for (final e in _ctrl.entries) {
      p.campos[e.key] = e.value.text.trim();
    }
    if (p.items.where((i) => i.incluir).isEmpty &&
        !await confirmar(context, '¿Seguir sin ensayos?', texto: 'Los agregas en el LIMS.', si: 'Seguir')) {
      return;
    }
    if (!mounted) return;
    setState(() => _abriendo = true);
    try {
      final url = await context.correo.continuarCotizacion(widget.hiloId, p);
      await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
      if (mounted) Navigator.pop(context);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _abriendo = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Nueva cotización')),
      body: _error != null
          ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
          : _p == null
          ? const Center(child: CircularProgressIndicator())
          : _formulario(_p!),
      bottomNavigationBar: _p == null
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                child: BotonDegradado(
                  texto: 'Continuar en el LIMS',
                  icono: Icons.open_in_new_rounded,
                  cargando: _abriendo,
                  alPulsar: _continuar,
                ),
              ),
            ),
    );
  }

  Widget _formulario(PropuestaCotizacion p) {
    final c = context.col;
    Color marca(String clave) => p.porRevisar.contains(clave) || (p.campos[clave] ?? '').isEmpty ? c.alerta : c.ok;
    return ListView(
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
      children: [
        Container(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(color: c.acentoSuave, borderRadius: BorderRadius.circular(18)),
          child: Row(
            children: [
              Icon(Icons.auto_awesome_rounded, color: c.acento),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  'Leído del correo «${widget.asunto}». Verde = encontrado; ámbar = revisa.',
                  style: TextStyle(color: c.texto, fontSize: 13.5),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        Seccion(
          icono: Icons.business_rounded,
          titulo: 'Cliente',
          child: ListTile(
            contentPadding: EdgeInsets.zero,
            leading: Icon(Icons.circle, size: 12, color: p.cliente == null || p.porRevisar.contains('cliente') ? c.alerta : c.ok),
            title: Text(p.cliente?.razonSocial ?? 'Elegir cliente', style: const TextStyle(fontWeight: FontWeight.w700)),
            subtitle: p.clienteComo.isEmpty ? null : Text('Encontrado por: ${p.clienteComo}'),
            trailing: const Icon(Icons.search_rounded),
            onTap: _cliente,
          ),
        ),
        const SizedBox(height: 12),
        Seccion(
          icono: Icons.contact_mail_rounded,
          titulo: 'Datos del pedido',
          child: Column(
            children: [
              for (final e in PropuestaCotizacion.nombres.entries)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: TextField(
                    controller: _ctrl[e.key],
                    decoration: InputDecoration(
                      labelText: e.value,
                      prefixIcon: Icon(Icons.circle, size: 11, color: marca(e.key)),
                      prefixIconConstraints: const BoxConstraints(minWidth: 32),
                    ),
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        Seccion(
          icono: Icons.science_rounded,
          titulo: 'Ensayos',
          contador: p.items.where((i) => i.incluir).length,
          child: p.items.isEmpty
              ? Text('No se reconocieron ensayos: los agregas en el LIMS.', style: TextStyle(color: c.suave))
              : Column(
                  children: [
                    for (final i in p.items)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 6),
                        child: Row(
                          children: [
                            Checkbox(value: i.incluir, onChanged: (v) => setState(() => i.incluir = v ?? false)),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    i.nombre,
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(fontWeight: FontWeight.w600),
                                  ),
                                  Row(
                                    children: [
                                      if (i.codigo.isNotEmpty) Text(i.codigo, style: TextStyle(fontSize: 12, color: c.suave)),
                                      if (i.dudoso) ...[const SizedBox(width: 6), Chip2('Revisar', color: c.alerta)],
                                    ],
                                  ),
                                ],
                              ),
                            ),
                            IconButton(
                              tooltip: 'Menos',
                              visualDensity: VisualDensity.compact,
                              icon: const Icon(Icons.remove_circle_outline_rounded),
                              onPressed: i.cantidad > 1 ? () => setState(() => i.cantidad--) : null,
                            ),
                            Text('${i.cantidad}', style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
                            IconButton(
                              tooltip: 'Más',
                              visualDensity: VisualDensity.compact,
                              icon: const Icon(Icons.add_circle_outline_rounded),
                              onPressed: () => setState(() => i.cantidad++),
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
        ),
        const SizedBox(height: 10),
        Text(
          'Se abre en el navegador; el LIMS te pedirá entrar si no tienes la sesión abierta.',
          textAlign: TextAlign.center,
          style: TextStyle(fontSize: 12, color: c.suave),
        ),
      ],
    );
  }
}

class _BuscarCliente extends StatefulWidget {
  const _BuscarCliente({required this.candidatos});
  final List<ClienteCorto> candidatos;

  @override
  State<_BuscarCliente> createState() => _BuscarClienteState();
}

class _BuscarClienteState extends State<_BuscarCliente> {
  late List<ClienteCorto> _lista = widget.candidatos;
  Timer? _espera;

  @override
  void dispose() {
    _espera?.cancel();
    super.dispose();
  }

  void _buscar(String q) {
    _espera?.cancel();
    if (q.trim().length < 2) {
      setState(() => _lista = widget.candidatos);
      return;
    }
    _espera = Timer(const Duration(milliseconds: 250), () async {
      try {
        final l = await context.correo.clientes(q.trim());
        if (mounted) setState(() => _lista = l);
      } on ApiError catch (e) {
        if (mounted) avisar(context, e.mensaje, error: true);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
      child: SafeArea(
        child: SizedBox(
          height: MediaQuery.of(context).size.height * .7,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 10),
                child: Text('Cliente', style: Theme.of(context).textTheme.titleLarge),
              ),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: TextField(
                  autofocus: true,
                  onChanged: _buscar,
                  decoration: const InputDecoration(prefixIcon: Icon(Icons.search_rounded), hintText: 'Razón social o RUC'),
                ),
              ),
              Expanded(
                child: ListView(
                  padding: const EdgeInsets.all(8),
                  children: [
                    for (final k in _lista)
                      ListTile(
                        leading: const IconoTonal(Icons.business_rounded, tamano: 38),
                        title: Text(k.razonSocial, style: const TextStyle(fontWeight: FontWeight.w600)),
                        subtitle: k.ruc.isEmpty ? null : Text('RUC ${k.ruc}'),
                        onTap: () => Navigator.pop(context, k),
                      ),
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
