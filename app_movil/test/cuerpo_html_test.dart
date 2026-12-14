import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vicaf/tema.dart';
import 'package:vicaf/widgets/cuerpo_html.dart';

/// El cuerpo del correo trae colores en línea para fondo blanco (p. ej. una firma azul marino):
/// en oscuro debe ir sobre una hoja blanca para que se lea.
void main() {
  const html = '<p>Buenos días.</p><p style="color:#1e3a8a">Raquel Riojas Ortiz</p>';

  Future<void> pintar(WidgetTester t, Brightness brillo) => t.pumpWidget(
        MaterialApp(
          theme: tema(brillo),
          home: const Scaffold(body: CuerpoHtml(html: html, texto: '')),
        ),
      );

  testWidgets('en oscuro el cuerpo va sobre una hoja blanca', (t) async {
    await pintar(t, Brightness.dark);
    await t.pumpAndSettle();
    final hoja = find.byKey(const Key('cuerpo-hoja-clara'));
    expect(hoja, findsOneWidget);
    expect(((t.widget<Container>(hoja)).decoration as BoxDecoration).color, Colors.white);
    expect(find.textContaining('Raquel Riojas Ortiz', findRichText: true), findsOneWidget);
  });

  testWidgets('en claro se pinta directo, sin hoja aparte', (t) async {
    await pintar(t, Brightness.light);
    await t.pumpAndSettle();
    expect(find.byKey(const Key('cuerpo-hoja-clara')), findsNothing);
    expect(find.textContaining('Raquel Riojas Ortiz', findRichText: true), findsOneWidget);
  });

  testWidgets('sin HTML el texto plano sigue el tema oscuro', (t) async {
    await t.pumpWidget(MaterialApp(
      theme: tema(Brightness.dark),
      home: const Scaffold(body: CuerpoHtml(html: '', texto: 'Hola')),
    ));
    expect(find.byKey(const Key('cuerpo-hoja-clara')), findsNothing);
    expect(find.text('Hola'), findsOneWidget);
  });
}
