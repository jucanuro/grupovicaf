import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/marca.dart';

class PantallaLogin extends StatefulWidget {
  const PantallaLogin({super.key});

  @override
  State<PantallaLogin> createState() => _PantallaLoginState();
}

class _PantallaLoginState extends State<PantallaLogin> {
  final _usuario = TextEditingController();
  final _clave = TextEditingController();
  bool _ocultar = true, _enviando = false;
  String? _error;

  Future<void> _entrar() async {
    if (_usuario.text.trim().isEmpty || _clave.text.isEmpty) {
      setState(() => _error = 'Escribe tu usuario y tu contraseña.');
      return;
    }
    setState(() {
      _enviando = true;
      _error = null;
    });
    try {
      await context.sesion.entrar(_usuario.text, _clave.text);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.mensaje);
    } finally {
      if (mounted) setState(() => _enviando = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final aviso = _error ?? context.sesion.aviso;
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 400),
              child: AutofillGroup(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Center(child: MarcaVicaf(tamano: 84)),
                    const SizedBox(height: 16),
                    Text(
                      'Grupo VICAF',
                      textAlign: TextAlign.center,
                      style: TextStyle(fontSize: 24, fontWeight: FontWeight.w700, color: c.texto),
                    ),
                    Text(
                      'Entra con tu usuario del LIMS',
                      textAlign: TextAlign.center,
                      style: TextStyle(color: c.suave),
                    ),
                    const SizedBox(height: 28),
                    TextField(
                      controller: _usuario,
                      autofillHints: const [AutofillHints.username],
                      textInputAction: TextInputAction.next,
                      keyboardType: TextInputType.emailAddress,
                      autocorrect: false,
                      decoration: const InputDecoration(labelText: 'Usuario o correo'),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: _clave,
                      obscureText: _ocultar,
                      autofillHints: const [AutofillHints.password],
                      onSubmitted: (_) => _entrar(),
                      decoration: InputDecoration(
                        labelText: 'Contraseña',
                        suffixIcon: IconButton(
                          tooltip: _ocultar ? 'Mostrar contraseña' : 'Ocultar contraseña',
                          icon: Icon(_ocultar ? Icons.visibility_outlined : Icons.visibility_off_outlined),
                          onPressed: () => setState(() => _ocultar = !_ocultar),
                        ),
                      ),
                    ),
                    if (aviso != null) ...[const SizedBox(height: 12), Text(aviso, style: TextStyle(color: c.error))],
                    const SizedBox(height: 20),
                    FilledButton(
                      onPressed: _enviando ? null : _entrar,
                      style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                      child: _enviando
                          ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                          : const Text('Entrar'),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Clave temporal: hay que cambiarla antes de usar la app (el servidor da 403 a todo lo demás).
class PantallaCambiarClave extends StatefulWidget {
  const PantallaCambiarClave({super.key, this.obligatoria = true});
  final bool obligatoria;

  @override
  State<PantallaCambiarClave> createState() => _PantallaCambiarClaveState();
}

class _PantallaCambiarClaveState extends State<PantallaCambiarClave> {
  final _actual = TextEditingController();
  final _nueva = TextEditingController();
  final _repite = TextEditingController();
  bool _enviando = false;
  String? _eActual, _eNueva, _error;

  Future<void> _guardar() async {
    setState(() {
      _eActual = _eNueva = _error = null;
    });
    if (_nueva.text != _repite.text) {
      setState(() => _eNueva = 'Las dos contraseñas nuevas no coinciden.');
      return;
    }
    setState(() => _enviando = true);
    try {
      await context.sesion.cambiarClave(_actual.text, _nueva.text);
      if (mounted && !widget.obligatoria) Navigator.pop(context);
    } on ApiError catch (e) {
      if (mounted) {
        setState(() {
          _eActual = e.campo('clave_actual');
          _eNueva = e.campo('clave_nueva');
          if (_eActual == null && _eNueva == null) _error = e.mensaje;
        });
      }
    } finally {
      if (mounted) setState(() => _enviando = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Cambiar contraseña'),
        actions: [if (widget.obligatoria) TextButton(onPressed: () => context.sesion.salir(), child: const Text('Salir'))],
      ),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          if (widget.obligatoria)
            Padding(
              padding: const EdgeInsets.only(bottom: 16),
              child: Text('Tu contraseña es temporal. Elige una nueva para continuar.', style: TextStyle(color: c.suave)),
            ),
          TextField(
            controller: _actual,
            obscureText: true,
            decoration: InputDecoration(labelText: 'Contraseña actual', errorText: _eActual),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _nueva,
            obscureText: true,
            decoration: InputDecoration(
              labelText: 'Contraseña nueva',
              helperText: '10 caracteres o más, no solo números.',
              errorText: _eNueva,
              errorMaxLines: 3,
            ),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _repite,
            obscureText: true,
            onSubmitted: (_) => _guardar(),
            decoration: const InputDecoration(labelText: 'Repite la contraseña nueva'),
          ),
          if (_error != null) ...[const SizedBox(height: 12), Text(_error!, style: TextStyle(color: c.error))],
          const SizedBox(height: 20),
          FilledButton(
            onPressed: _enviando ? null : _guardar,
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
            child: Text(_enviando ? 'Guardando…' : 'Guardar'),
          ),
        ],
      ),
    );
  }
}
