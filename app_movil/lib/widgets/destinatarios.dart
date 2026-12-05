import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../formatos.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';

/// Campo de destinatarios con chips y sugerencias de /correo/contactos/ (las mismas que la web).
class CampoDestinatarios extends StatefulWidget {
  const CampoDestinatarios({super.key, required this.etiqueta, required this.correos, this.error, this.alCambiar});
  final String etiqueta;
  final List<String> correos;
  final String? error;
  final VoidCallback? alCambiar;

  @override
  State<CampoDestinatarios> createState() => _CampoDestinatariosState();
}

class _CampoDestinatariosState extends State<CampoDestinatarios> {
  final _texto = TextEditingController();
  final _foco = FocusNode();
  List<Contacto> _sugerencias = [];
  Timer? _espera;
  String? _invalido;

  @override
  void initState() {
    super.initState();
    _foco.addListener(() {
      if (!_foco.hasFocus) _confirmar();
    });
  }

  @override
  void dispose() {
    _espera?.cancel();
    _texto.dispose();
    _foco.dispose();
    super.dispose();
  }

  void _agregar(String correo) {
    correo = correo.trim().toLowerCase();
    if (correo.isEmpty) return;
    if (!correoValido(correo)) {
      setState(() => _invalido = '«$correo» no es un correo válido.');
      return;
    }
    if (!widget.correos.contains(correo)) widget.correos.add(correo);
    _texto.clear();
    setState(() {
      _sugerencias = [];
      _invalido = null;
    });
    widget.alCambiar?.call();
  }

  /// Lo escrito sin confirmar se agrega al salir del campo (o al enviar).
  void _confirmar() {
    for (final c in correos(_texto.text)) {
      _agregar(c);
    }
  }

  void _escribiendo(String v) {
    if (RegExp(r'[,;\s]$').hasMatch(v)) {
      _confirmar();
      return;
    }
    _espera?.cancel();
    if (v.trim().length < 2) {
      setState(() => _sugerencias = []);
      return;
    }
    _espera = Timer(const Duration(milliseconds: 250), () async {
      try {
        final s = await context.correo.contactos(v.trim());
        if (mounted && _texto.text == v) {
          setState(() => _sugerencias = s.where((x) => !widget.correos.contains(x.correo)).take(5).toList());
        }
      } catch (_) {}
    });
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final error = _invalido ?? widget.error;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(
              width: 44,
              child: Padding(
                padding: const EdgeInsets.only(top: 14),
                child: Text(widget.etiqueta, style: TextStyle(color: c.suave)),
              ),
            ),
            Expanded(
              child: Wrap(
                spacing: 6,
                runSpacing: 0,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  for (final correo in widget.correos)
                    InputChip(
                      label: Text(correo, style: const TextStyle(fontSize: 13)),
                      visualDensity: VisualDensity.compact,
                      onDeleted: () {
                        setState(() => widget.correos.remove(correo));
                        widget.alCambiar?.call();
                      },
                    ),
                  ConstrainedBox(
                    constraints: const BoxConstraints(minWidth: 140),
                    child: IntrinsicWidth(
                      child: TextField(
                        controller: _texto,
                        focusNode: _foco,
                        keyboardType: TextInputType.emailAddress,
                        autocorrect: false,
                        onChanged: _escribiendo,
                        onSubmitted: (_) => _confirmar(),
                        decoration: const InputDecoration(
                          filled: false,
                          border: InputBorder.none,
                          enabledBorder: InputBorder.none,
                          focusedBorder: InputBorder.none,
                          isDense: true,
                          contentPadding: EdgeInsets.symmetric(vertical: 14),
                          hintText: 'correo@…',
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
        if (error != null)
          Padding(
            padding: const EdgeInsets.only(left: 44, bottom: 4),
            child: Text(error, style: TextStyle(color: c.error, fontSize: 12.5)),
          ),
        for (final s in _sugerencias)
          ListTile(
            dense: true,
            contentPadding: const EdgeInsets.only(left: 44),
            leading: const Icon(Icons.person_outline, size: 20),
            title: Text(s.nombre.isEmpty ? s.correo : s.nombre),
            subtitle: Text(
              [s.correo, if (s.detalle.isNotEmpty) s.detalle].join(' · '),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
            onTap: () => _agregar(s.correo),
          ),
      ],
    );
  }
}

/// Para que la pantalla confirme lo que quedó escrito sin pulsar Enter.
extension ConfirmarDestinatarios on GlobalKey<State<CampoDestinatarios>> {
  void confirmar() => (currentState as _CampoDestinatariosState?)?._confirmar();
}
