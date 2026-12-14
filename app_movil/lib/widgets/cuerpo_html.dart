import 'package:flutter_widget_from_html_core/flutter_widget_from_html_core.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../tema.dart';

/// Cuerpo del correo. El servidor ya lo limpió (nh3, sin scripts ni imágenes remotas).
/// Se pinta con widgets nativos, no con un WebView: no hay motor de JavaScript que abusar
/// y el alto se ajusta solo. Los enlaces se abren fuera, después de confirmarlos.
class CuerpoHtml extends StatelessWidget {
  const CuerpoHtml({super.key, required this.html, required this.texto});
  final String html;
  final String texto;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    if (html.trim().isEmpty) {
      return SelectableText(texto, style: TextStyle(color: c.texto, fontSize: 15, height: 1.45));
    }
    if (context.oscuro) {
      // Los correos traen colores en línea pensados para fondo blanco (firmas azul marino o gris,
      // logos con fondo blanco). Quitarlos no basta: el estilo en línea gana y los logos con
      // letras oscuras desaparecen. En oscuro el cuerpo va sobre una hoja blanca, como en el
      // correo de escritorio, y se ve tal como lo escribió el remitente.
      return Theme(
        data: tema(Brightness.light),
        child: Builder(
          builder: (context) => Container(
            key: const Key('cuerpo-hoja-clara'),
            width: double.infinity,
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(12)),
            child: _html(context),
          ),
        ),
      );
    }
    return _html(context);
  }

  Widget _html(BuildContext context) {
    final c = context.col;
    return SelectionArea(
      child: HtmlWidget(
        html,
        textStyle: TextStyle(color: c.texto, fontSize: 15, height: 1.45),
        onTapUrl: (url) => abrirEnlace(context, url),
        onErrorBuilder: (context, element, error) => Text(
          '[No se pudo mostrar una parte]',
          style: TextStyle(color: c.suave, fontStyle: FontStyle.italic),
        ),
      ),
    );
  }
}

/// Muestra el destino real antes de abrirlo: el texto de un enlace puede decir otra cosa.
Future<bool> abrirEnlace(BuildContext context, String url) async {
  final uri = Uri.tryParse(url);
  if (uri == null || !{'http', 'https', 'mailto', 'tel'}.contains(uri.scheme)) return true;
  final ok = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('¿Abrir enlace?'),
      content: Text(url, style: const TextStyle(fontSize: 13)),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancelar')),
        FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Abrir')),
      ],
    ),
  );
  if (ok == true) await launchUrl(uri, mode: LaunchMode.externalApplication);
  return true;
}
