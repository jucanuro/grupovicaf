import 'package:material_ui/material_ui.dart';

import 'api/agenda_api.dart';
import 'api/capacitaciones_api.dart';
import 'api/correo_api.dart';
import 'api/lims_api.dart';
import 'api/sesion.dart';
import 'tema.dart';

/// Lo que comparten las pantallas: la sesión y la API del correo.
class Servicios extends InheritedWidget {
  const Servicios({super.key, required this.sesion, required this.correo, required this.tema, required super.child});
  final Sesion sesion;
  final CorreoApi correo;
  final ControlTema tema;

  static Servicios of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<Servicios>()!;

  @override
  bool updateShouldNotify(Servicios old) => sesion != old.sesion || correo != old.correo || tema != old.tema;
}

extension ServiciosDe on BuildContext {
  CorreoApi get correo => Servicios.of(this).correo;
  AgendaApi get agenda => AgendaApi(Servicios.of(this).correo.c);
  LimsApi get lims => LimsApi(Servicios.of(this).correo.c);
  CapacitacionesApi get capacitaciones => CapacitacionesApi(Servicios.of(this).correo.c);
  Sesion get sesion => Servicios.of(this).sesion;
  ControlTema get controlTema => Servicios.of(this).tema;
}
