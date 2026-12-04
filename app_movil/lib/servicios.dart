import 'package:material_ui/material_ui.dart';

import 'api/correo_api.dart';
import 'api/sesion.dart';

/// Lo que comparten las pantallas: la sesión y la API del correo.
class Servicios extends InheritedWidget {
  const Servicios({super.key, required this.sesion, required this.correo, required super.child});
  final Sesion sesion;
  final CorreoApi correo;

  static Servicios of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<Servicios>()!;

  @override
  bool updateShouldNotify(Servicios old) => sesion != old.sesion || correo != old.correo;
}

extension ServiciosDe on BuildContext {
  CorreoApi get correo => Servicios.of(this).correo;
  Sesion get sesion => Servicios.of(this).sesion;
}
