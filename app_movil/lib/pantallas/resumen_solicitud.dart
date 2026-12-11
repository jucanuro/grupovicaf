import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/cliente.dart';
import '../modelos/ensayos.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';

/// Resumen al guardar la solicitud (como escritorio, `proyectos/solicitudes.resumen_solicitud`): qué se asignó y
/// qué se hizo. Acciones: ver la solicitud, su PDF o volver al proyecto. Devuelve true si se pide «Ver solicitud».
class PantallaResumenSolicitud extends StatefulWidget {
  const PantallaResumenSolicitud({super.key, required this.resumen});
  final ResumenSolicitud resumen;

  @override
  State<PantallaResumenSolicitud> createState() => _PantallaResumenSolicitudState();
}

class _PantallaResumenSolicitudState extends State<PantallaResumenSolicitud> {
  bool _ocupado = false;

  Future<void> _pdf() async {
    setState(() => _ocupado = true);
    try {
      final url = await context.lims.enlacePdfSolicitud(widget.resumen.id);
      await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.resumen;
    final c = context.col;
    final tt = Theme.of(context).textTheme;
    final ensayos = r.ensayos;
    final incidencias = r.incidencias;
    return Scaffold(
      appBar: AppBar(leading: const CloseButton(), title: const Text('Solicitud guardada')),
      body: ListView(
        key: const Key('resumen-solicitud'),
        padding: const EdgeInsets.fromLTRB(14, 4, 14, 24),
        children: [
          // Cabecera: qué se guardó y de dónde viene.
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: c.ok.withValues(alpha: .10),
              borderRadius: BorderRadius.circular(18),
              border: Border.all(color: c.ok.withValues(alpha: .45)),
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.check_circle_rounded, color: c.ok, size: 30),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        r.codigo,
                        style: tt.titleLarge?.copyWith(fontWeight: FontWeight.w800, color: c.texto),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        [r.cotizacion, if (r.proyectoCodigo.isNotEmpty) r.proyectoCodigo].join(' · '),
                        style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w600, color: c.texto),
                      ),
                      if (r.cliente.isNotEmpty) Text(r.cliente, style: TextStyle(fontSize: 14.5, color: c.texto)),
                      if (r.fechaRecepcion != null)
                        Text('Recepción del ${fechaCorta(r.fechaRecepcion)}', style: TextStyle(fontSize: 14, color: c.texto)),
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          // Cifras.
          Row(
            children: [
              _Cifra(titulo: 'Líneas', valor: '${r.totalLineas}'),
              const SizedBox(width: 8),
              _Cifra(titulo: 'Ensayos', valor: '${ensayos.length}'),
              const SizedBox(width: 8),
              _Cifra(titulo: 'Entrega', valor: fechaCorta(r.fechaEntrega)),
            ],
          ),
          if (r.porAsignar > 0)
            Container(
              key: const Key('resumen-por-asignar'),
              margin: const EdgeInsets.only(top: 12),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: c.alerta.withValues(alpha: .10),
                borderRadius: BorderRadius.circular(14),
                border: Border.all(color: c.alerta.withValues(alpha: .5)),
              ),
              child: Text(
                'Faltan ${r.porAsignar} ensayo${r.porAsignar == 1 ? '' : 's'} de la cotización por asignar: lo guardado ya '
                'puede iniciarse y lo que falta se asigna otro día.',
                style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: c.texto),
              ),
            ),
          const SizedBox(height: 12),
          for (final e in ensayos)
            Card(
              margin: const EdgeInsets.only(bottom: 10),
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 14, 16, 8),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(e.nombre, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
                    const SizedBox(height: 2),
                    Text(
                      [if (e.norma.isNotEmpty) e.norma, '${e.lineas.length} línea${e.lineas.length == 1 ? '' : 's'}'].join(' · '),
                      style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600, color: c.texto.withValues(alpha: .75)),
                    ),
                    const SizedBox(height: 6),
                    for (final l in e.lineas)
                      Container(
                        width: double.infinity,
                        margin: const EdgeInsets.only(bottom: 6),
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: c.superficie2,
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(color: c.borde),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              l.muestra.isEmpty ? 'Sin muestra' : l.muestra,
                              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: c.acento),
                            ),
                            if (l.detalle.isNotEmpty) Text(l.detalle, style: TextStyle(fontSize: 14, color: c.texto)),
                            const SizedBox(height: 4),
                            Wrap(
                              spacing: 14,
                              runSpacing: 2,
                              children: [
                                _Dato(icono: Icons.person_rounded, texto: l.tecnico),
                                _Dato(icono: Icons.event_rounded, texto: fechaCorta(l.entrega)),
                              ],
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
            ),
          if (incidencias.isNotEmpty)
            Seccion(
              icono: Icons.report_gmailerrorred_rounded,
              titulo: 'Incidencias registradas (${incidencias.length})',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  for (final i in incidencias)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: Text(
                        '${i.fecha == null ? '' : '${fechaCorta(i.fecha)} · '}${i.detalle}'
                        '${i.responsable.isEmpty ? '' : ' (${i.responsable})'}',
                        style: TextStyle(fontSize: 14, color: c.texto),
                      ),
                    ),
                ],
              ),
            ),
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 6, 12, 10),
          child: Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  key: const Key('resumen-volver'),
                  onPressed: () => Navigator.pop(context, false),
                  icon: const Icon(Icons.arrow_back_rounded),
                  label: const Text('Volver'),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: OutlinedButton.icon(
                  key: const Key('resumen-pdf'),
                  onPressed: _ocupado ? null : _pdf,
                  icon: const Icon(Icons.picture_as_pdf_rounded),
                  label: const Text('PDF'),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: FilledButton.icon(
                  key: const Key('resumen-ver'),
                  onPressed: () => Navigator.pop(context, true),
                  icon: const Icon(Icons.visibility_rounded),
                  label: const Text('Ver'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Cifra extends StatelessWidget {
  const _Cifra({required this.titulo, required this.valor});
  final String titulo, valor;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Expanded(
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 10),
        decoration: BoxDecoration(
          color: c.superficie,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: c.borde),
        ),
        child: Column(
          children: [
            FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(
                valor,
                maxLines: 1,
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: c.texto),
              ),
            ),
            Text(
              titulo,
              style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: c.texto.withValues(alpha: .75)),
            ),
          ],
        ),
      ),
    );
  }
}

class _Dato extends StatelessWidget {
  const _Dato({required this.icono, required this.texto});
  final IconData icono;
  final String texto;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icono, size: 17, color: c.texto.withValues(alpha: .7)),
        const SizedBox(width: 4),
        Text(
          texto,
          style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: c.texto),
        ),
      ],
    );
  }
}
