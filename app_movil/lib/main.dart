import 'package:material_ui/material_ui.dart';

import 'api/cliente.dart';
import 'api/correo_api.dart';
import 'api/sesion.dart';
import 'config.dart';
import 'pantallas/inicio.dart';
import 'pantallas/hilo.dart';
import 'pantallas/login.dart';
import 'push.dart';
import 'servicios.dart';
import 'tema.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await Avisos.iniciarFirebase();
  final cliente = ApiCliente(base: Config.apiUrl);
  final tema = ControlTema(cliente.almacen);
  await tema.cargar();
  runApp(AppVicaf(sesion: Sesion(cliente)..iniciar(), correo: CorreoApi(cliente), tema: tema));
}

class AppVicaf extends StatefulWidget {
  const AppVicaf({super.key, required this.sesion, required this.correo, this.tema});
  final Sesion sesion;
  final CorreoApi correo;
  final ControlTema? tema;

  @override
  State<AppVicaf> createState() => _AppVicafState();
}

class _AppVicafState extends State<AppVicaf> {
  final _nav = GlobalKey<NavigatorState>();
  final _mensajes = GlobalKey<ScaffoldMessengerState>();
  late final Avisos _avisos;
  late final ControlTema _tema = widget.tema ?? ControlTema();
  EstadoSesion? _anterior;

  @override
  void initState() {
    super.initState();
    _avisos = Avisos(widget.correo)
      ..alAbrir = _abrirHilo
      ..alLlegarAbierta = (id, titulo) => _mensajes.currentState?.showSnackBar(
        SnackBar(
          content: Text(titulo),
          behavior: SnackBarBehavior.floating,
          action: SnackBarAction(label: 'Ver', onPressed: () => _abrirHilo(id)),
        ),
      );
    widget.sesion.antesDeSalir = _avisos.desactivar;
    widget.sesion.addListener(_alCambiarSesion);
  }

  void _alCambiarSesion() {
    final e = widget.sesion.estado;
    if (e == EstadoSesion.dentro && _anterior != EstadoSesion.dentro) {
      _avisos.activar().catchError((_) {});
    }
    // Al cerrar o perder la sesión no queda ninguna pantalla con datos abierta.
    if (e == EstadoSesion.fuera) _nav.currentState?.popUntil((r) => r.isFirst);
    _anterior = e;
  }

  void _abrirHilo(int id, {String? titulo}) {
    if (widget.sesion.estado != EstadoSesion.dentro) return;
    _nav.currentState?.push(MaterialPageRoute(builder: (_) => PantallaHilo(hiloId: id)));
  }

  @override
  Widget build(BuildContext context) {
    return Servicios(
      sesion: widget.sesion,
      correo: widget.correo,
      tema: _tema,
      child: ListenableBuilder(
        listenable: _tema,
        builder: (_, _) => MaterialApp(
          title: 'VICAF',
          debugShowCheckedModeBanner: false,
          // Todo el sistema en español de Perú: selectores de fecha y hora, botones «Aceptar/Cancelar», etc.
          locale: const Locale('es', 'PE'),
          supportedLocales: const [Locale('es', 'PE'), Locale('es')],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          navigatorKey: _nav,
          scaffoldMessengerKey: _mensajes,
          theme: tema(Brightness.light),
          darkTheme: tema(Brightness.dark),
          themeMode: _tema.modo,
          home: ListenableBuilder(
            listenable: widget.sesion,
            builder: (_, _) => switch (widget.sesion.estado) {
              EstadoSesion.cargando => const Scaffold(body: Center(child: CircularProgressIndicator())),
              EstadoSesion.fuera => const PantallaLogin(),
              EstadoSesion.debeCambiarClave => const PantallaCambiarClave(),
              EstadoSesion.dentro => const PantallaInicio(),
            },
          ),
        ),
      ),
    );
  }
}
