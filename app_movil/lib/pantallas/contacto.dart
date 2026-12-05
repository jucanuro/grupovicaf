import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../formatos.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import '../widgets/cuerpo_html.dart';
import 'hilo.dart';

/// Ficha de un contacto (como «Historial» en la web): su cliente del LIMS, sus últimas
/// cotizaciones y los correos con él o con toda su empresa.
class PantallaContacto extends StatefulWidget {
  const PantallaContacto({super.key, required this.correo, this.nombre = ''});
  final String correo;
  final String nombre;

  @override
  State<PantallaContacto> createState() => _PantallaContactoState();
}

class _PantallaContactoState extends State<PantallaContacto> {
  FichaContacto? _ficha;
  ApiError? _error;
  bool _empresa = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_ficha == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final f = await context.correo.contacto(widget.correo, empresa: _empresa);
      if (mounted) setState(() => _ficha = f);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final f = _ficha;
    final persona = Persona(nombre: f?.nombre.isNotEmpty == true ? f!.nombre : widget.nombre, correo: widget.correo);
    final dominio = widget.correo.contains('@') ? widget.correo.split('@').last : '';
    return Scaffold(
      appBar: AppBar(title: const Text('Contacto')),
      body: _error != null
          ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
          : ListView(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 32),
              children: [
                Center(child: Avatar(persona, tamano: 76)),
                const SizedBox(height: 12),
                Center(
                  child: Text(persona.visible, style: Theme.of(context).textTheme.titleLarge, textAlign: TextAlign.center),
                ),
                Center(
                  child: Text(widget.correo, style: TextStyle(color: c.suave)),
                ),
                if (f?.cliente != null) ...[
                  const SizedBox(height: 10),
                  Center(
                    child: Chip2(f!.cliente!, color: c.acento, icono: Icons.business_rounded),
                  ),
                ],
                const SizedBox(height: 16),
                Row(
                  children: [
                    Expanded(
                      child: OutlinedButton.icon(
                        onPressed: () => abrirEnlace(context, 'mailto:${widget.correo}'),
                        icon: const Icon(Icons.mail_outline_rounded),
                        label: const Text('Escribir'),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: SegmentedButton<bool>(
                        showSelectedIcon: false,
                        segments: [
                          const ButtonSegment(value: false, label: Text('Persona')),
                          ButtonSegment(
                            value: true,
                            label: Text(dominio.isEmpty ? 'Empresa' : '@$dominio', overflow: TextOverflow.ellipsis),
                          ),
                        ],
                        selected: {_empresa},
                        onSelectionChanged: (s) {
                          setState(() {
                            _empresa = s.first;
                            _ficha = null;
                          });
                          _cargar();
                        },
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 16),
                if (f == null)
                  const Center(
                    child: Padding(padding: EdgeInsets.all(24), child: CircularProgressIndicator()),
                  )
                else ...[
                  if (f.cotizaciones.isNotEmpty) ...[
                    Seccion(
                      icono: Icons.request_quote_rounded,
                      titulo: 'Cotizaciones',
                      contador: f.cotizaciones.length,
                      child: Column(
                        children: [
                          for (final q in f.cotizaciones)
                            ListTile(
                              contentPadding: EdgeInsets.zero,
                              title: Text(q.numero, style: const TextStyle(fontWeight: FontWeight.w700)),
                              trailing: Chip2(q.estado, color: c.suave),
                              onTap: q.url.isEmpty ? null : () => abrirEnlace(context, q.url),
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 12),
                  ],
                  Seccion(
                    icono: Icons.forum_rounded,
                    titulo: 'Correos',
                    contador: f.total,
                    child: f.historial.isEmpty
                        ? Text('Sin correos en tus cuentas.', style: TextStyle(color: c.suave))
                        : Column(
                            children: [
                              for (final m in f.historial)
                                ListTile(
                                  contentPadding: EdgeInsets.zero,
                                  leading: Avatar(m.de, tamano: 34),
                                  title: Text(
                                    m.asunto.isEmpty ? '(sin asunto)' : m.asunto,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(fontWeight: FontWeight.w600),
                                  ),
                                  subtitle: Text('${m.de.visible} · ${m.cuenta}', maxLines: 1, overflow: TextOverflow.ellipsis),
                                  trailing: Text(fechaCorta(m.fecha), style: TextStyle(fontSize: 12, color: c.suave)),
                                  onTap: () =>
                                      Navigator.push(context, MaterialPageRoute(builder: (_) => PantallaHilo(hiloId: m.hiloId))),
                                ),
                            ],
                          ),
                  ),
                ],
              ],
            ),
    );
  }
}
